from decimal import Decimal
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction, IntegrityError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.finanzas.models import Prefactura
from apps.finanzas.services.permisos_prefacturas import puede_crear_prefactura, puede_editar_prefactura
from apps.finanzas.services.prefacturas import prefacturas_visibles_para
from .models import ExpedienteLicitacion, SolicitudFacturacionLicitacion as Solicitud, FacturaExternaLicitacion as Factura, CobroLicitacion as Cobro, ComplementoCobroLicitacion as Complemento
from .services.permisos import exigir_permiso
from .services.facturacion import preparar_partidas, resumen, saldo, leer_xml, acceso_finanzas_licitacion, leer_complemento
from .views_cumplimiento import Base, EvidenciaForm, fecha, evidencia


class SolicitudForm(Base):
    rfc_receptor=forms.RegexField(regex=r'^[A-Za-zÑñ&]{3,4}[0-9]{6}[A-Za-z0-9]{3}$',max_length=13,label='RFC del receptor indicado en el contrato')
    fecha_limite=fecha('Fecha límite de cobro (según el contrato)')
    notas=forms.CharField(max_length=4000,required=False,label='Condiciones de facturación y pago',widget=forms.Textarea(attrs={'rows':3}))
    confirma=forms.BooleanField(label='Confirmo que el contrato autoriza facturar el total entregado y que el RFC y el plazo son correctos.')
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.estilo()
    def clean_rfc_receptor(self):return self.cleaned_data['rfc_receptor'].upper()


class FacturaForm(forms.Form):
    version_contenido=forms.IntegerField(widget=forms.HiddenInput)
    archivo=forms.FileField(label='XML original del CFDI emitido',widget=forms.ClearableFileInput(attrs={'class':'form-control','accept':'.xml'}))
    confirma=forms.BooleanField(label='Confirmo que verifiqué la vigencia del CFDI y su autenticidad por los medios fiscales correspondientes.',widget=forms.CheckboxInput(attrs={'class':'form-check-input'}))


class ComplementoForm(FacturaForm):
    cobro=forms.ModelChoiceField(queryset=Cobro.objects.none(),label='Cobro pendiente de complemento',widget=forms.Select(attrs={'class':'form-select'}))
    def __init__(self,*args,factura,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['cobro'].queryset=factura.cobros.filter(complemento__isnull=True).order_by('fecha','pk') if factura else Cobro.objects.none()
        self.fields['cobro'].label_from_instance=lambda c:f'{c.fecha:%d/%m/%Y} · ${c.importe} · {c.referencia}'
        self.fields['archivo'].label='XML original del complemento de pago 2.0'


class CobroForm(EvidenciaForm):
    fecha=fecha('Fecha real del cobro')
    importe=forms.DecimalField(min_value=Decimal("0.01"),max_digits=18,decimal_places=2,label='Importe aplicado a la factura')
    forma=forms.ChoiceField(choices=Cobro._meta.get_field('forma').choices,label='Forma de pago recibida')
    referencia=forms.CharField(max_length=180,label='Referencia única de la operación')
    notas=forms.CharField(required=False,max_length=4000,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones')
    confirma=forms.BooleanField(label='Confirmo que el importe fue recibido y corresponde a esta factura.')


def _context(e,s):
    fallo=getattr(e,'fallo_oficial',None); contrato=getattr(e,'contrato_licitacion',None)
    error=''; filas=[]
    if s:filas=s.partidas
    elif fallo and contrato:
        try:filas=preparar_partidas(fallo,contrato)
        except ValidationError as exc:error=' '.join(exc.messages)
    else:error='Registra primero el fallo adjudicado y el contrato firmado.'
    data=resumen(s)
    kpis=[('Importe adjudicado',fallo.total if fallo else 0),('Importe facturado',data['facturado']),('Importe cobrado',data['cobrado']),('Saldo de CFDI pendiente',data['saldo'])]
    return dict(e=e,s=s,fallo=fallo,c=contrato,filas=filas,error=error,hoy=timezone.localdate(),kpis=kpis,cobros=data['factura'].cobros.order_by('-fecha','-pk') if data['factura'] else [],**data)


@login_required
@require_http_methods(['GET','POST'])
def facturacion(request,uuid):
    actor=exigir_permiso(request.user,'ver')
    if not acceso_finanzas_licitacion(actor):raise PermissionDenied('Facturación exclusiva de Licitaciones.')
    e=get_object_or_404(ExpedienteLicitacion.objects.select_related('empresa','dependencia'),uuid=uuid)
    if request.method=='POST':
        # LIC-UX-LIC-20: la capacidad fiscal del rol habilita iniciar su propia factura.
        if not acceso_finanzas_licitacion(actor) or not puede_crear_prefactura(actor):
            raise PermissionDenied('No tiene facultad de facturación.')
        f=SolicitudForm(request.POST)
        try:
            with transaction.atomic():
                exp=ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk)
                if exp.estado!='EN_CUMPLIMIENTO' or str(exp.version)!=request.POST.get('version'):raise ValidationError('El expediente cambió o no está en cumplimiento. Recarga la página.')
                if Solicitud.objects.filter(expediente=exp).exists():raise ValidationError('Ya existe una solicitud de facturación.')
                if not f.is_valid():raise ValidationError([str(x) for errores in f.errors.values() for x in errores])
                fallo=getattr(exp,'fallo_oficial',None); contrato=getattr(exp,'contrato_licitacion',None)
                if not fallo or fallo.resultado not in ('ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL'):raise ValidationError('Se requiere fallo adjudicado.')
                filas=preparar_partidas(fallo,contrato); d=f.cleaned_data
                rfc=(exp.dependencia.rfc or '').strip().upper()
                if rfc and rfc!=d['rfc_receptor']:raise ValidationError('El RFC no coincide con el catálogo de dependencias. Corrige el catálogo con evidencia antes de continuar.')
                if d['fecha_limite']<contrato.firma:raise ValidationError('El vencimiento no puede preceder a la firma del contrato.')
                Solicitud.objects.create(expediente=exp,contrato=contrato,partidas=filas,subtotal=fallo.subtotal,impuesto=fallo.impuesto,total=fallo.total,rfc_receptor=d['rfc_receptor'],fecha_limite=d['fecha_limite'],notas=d['notas'],registrado_por=actor)
                exp.version+=1;exp.actualizado_por=actor;exp.save(update_fields=['version','actualizado_por','actualizado_en'])
        except ValidationError as exc:messages.error(request,' '.join(exc.messages))
        except IntegrityError:messages.error(request,'La solicitud ya existe o entró en conflicto. Recarga la página.')
        else:
            messages.success(request,'Datos confirmados. Completa los datos fiscales de la factura.')
            return redirect('finanzas:licitacion_preparar',pk=Solicitud.objects.get(expediente=e).pk)
        return redirect('licitaciones:expediente_facturacion',uuid=uuid)
    s=Solicitud.objects.filter(expediente=e).first(); data=_context(e,s)
    data.update(puede_solicitar=bool(not s and not data['error'] and e.estado=='EN_CUMPLIMIENTO' and acceso_finanzas_licitacion(actor) and puede_crear_prefactura(actor)),sf=SolicitudForm(initial={'version':e.version,'rfc_receptor':e.dependencia.rfc}),puede_finanzas=bool(s and acceso_finanzas_licitacion(actor) and ((not s.prefactura_id and puede_crear_prefactura(actor)) or (s.prefactura_id and prefacturas_visibles_para(actor).filter(pk=s.prefactura_id).exists()))))
    return render(request,'licitaciones/facturacion.html',data)


def _finanzas_actor(request):
    actor=exigir_permiso(request.user,'ver','FINANZAS')
    if not acceso_finanzas_licitacion(actor):raise PermissionDenied('Facturación exclusiva de Licitaciones.')  # LIC-UX-LIC-21
    return actor


def _solicitudes_visibles(actor):
    from django.db.models import Q
    q=Q(prefactura_id__in=prefacturas_visibles_para(actor).values('pk'))
    if puede_crear_prefactura(actor):q|=Q(prefactura__isnull=True,expediente__estado='EN_CUMPLIMIENTO')
    return Solicitud.objects.filter(q).select_related('expediente__empresa','expediente__dependencia','prefactura','contrato')


@login_required
@require_safe
def bandeja(request):
    actor=_finanzas_actor(request)
    filas=[dict(s=s,**resumen(s)) for s in _solicitudes_visibles(actor).order_by('-pk')]
    nuevas=[]
    if puede_crear_prefactura(actor) and usuario_tiene_permiso(actor,'LICITACIONES','ver'):
        expedientes=ExpedienteLicitacion.objects.filter(estado='EN_CUMPLIMIENTO', solicitud_facturacion__isnull=True).select_related('empresa','dependencia','fallo_oficial','contrato_licitacion').order_by('-pk')
        for e in expedientes:
            fallo=getattr(e,'fallo_oficial',None); contrato=getattr(e,'contrato_licitacion',None)
            if not fallo or fallo.resultado not in ('ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL'):continue
            try: preparar_partidas(fallo,contrato)
            except ValidationError as exc: nuevas.append(dict(e=e,total=fallo.total,bloqueo=' '.join(exc.messages)))
            else: nuevas.append(dict(e=e,total=fallo.total,bloqueo=''))
    for r in filas:
        s=r['s']
        r['editar_borrador']=bool(s.prefactura_id and s.prefactura.responsable_id==actor.pk and puede_editar_prefactura(actor) and not s.prefactura.lista_revision and not r['factura'] and s.expediente.estado=='EN_CUMPLIMIENTO')
    return render(request,'finanzas/licitaciones_bandeja.html',dict(filas=filas,nuevas=nuevas))


@login_required
@require_http_methods(['GET','POST'])
def preparar(request,pk):
    actor=_finanzas_actor(request)
    s=get_object_or_404(_solicitudes_visibles(actor),pk=pk)
    if s.prefactura_id:return redirect('finanzas:licitacion_cobros',pk=s.pk)
    if not puede_crear_prefactura(actor):raise PermissionDenied
    from apps.finanzas.views import _procesar_prefactura
    return _procesar_prefactura(request,solicitud_licitacion=s)


def _puede_operar(actor,s):
    return bool(s.prefactura_id and s.prefactura.responsable_id==actor.pk and puede_editar_prefactura(actor) and s.expediente.estado=='EN_CUMPLIMIENTO')


@login_required
@require_http_methods(['GET','POST'])
def cobros(request,pk):
    actor=_finanzas_actor(request)
    s=get_object_or_404(_solicitudes_visibles(actor),pk=pk)
    if not s.prefactura_id:return redirect('finanzas:licitacion_preparar',pk=pk)
    if request.method=='POST':
        if not _puede_operar(actor,s):raise PermissionDenied
        guardados=[]
        try:
            with transaction.atomic():
                # Orden de bloqueos: prefactura antes de consultar factura y pagos.
                pf=Prefactura.objects.select_for_update().get(pk=s.prefactura_id)
                exp=ExpedienteLicitacion.objects.select_for_update().get(pk=s.expediente_id)
                sol=Solicitud.objects.select_for_update().get(pk=s.pk)
                if pf.responsable_id!=actor.pk or exp.estado!='EN_CUMPLIMIENTO':raise PermissionDenied
                factura=Factura.objects.filter(solicitud=sol).first()
                accion=request.POST.get('accion')
                if accion=='factura' and not factura:
                    f=FacturaForm(request.POST,request.FILES)
                    if not f.is_valid():raise ValidationError([str(x) for errores in f.errors.values() for x in errores])
                    if not pf.lista_revision or pf.version_contenido!=f.cleaned_data['version_contenido']:raise ValidationError('Completa la prefactura vigente para revisión y recarga la página.')
                    if pf.total!=sol.total or pf.expediente.origen!='LICITACION':raise ValidationError('El documento fiscal no concilia con la solicitud.')
                    archivo=f.cleaned_data['archivo']; uid,folio,dia=leer_xml(archivo,pf)
                    if dia<sol.contrato.firma or dia>timezone.localdate():raise ValidationError('La fecha de emisión debe estar entre la firma y hoy.')
                    if Factura.objects.filter(uuid_cfdi=uid).exists() or Complemento.objects.filter(uuid_cfdi=uid).exists():raise ValidationError('Este UUID fiscal ya fue registrado como factura o complemento de Licitaciones.')
                    obj=Factura(solicitud=sol,uuid_cfdi=uid,folio=folio,fecha=dia,total=pf.total,version_prefactura=pf.version_contenido,registrado_por=actor)
                    evidencia(obj,{'archivo':archivo},guardados)
                elif accion=='cobro' and factura:
                    if str(exp.version)!=request.POST.get('version'):raise ValidationError('El expediente cambió. Recarga antes de registrar el cobro.')
                    f=CobroForm(request.POST,request.FILES,expediente=exp)
                    if not f.is_valid():raise ValidationError([str(x) for errores in f.errors.values() for x in errores])
                    d=f.cleaned_data
                    if not factura.fecha<=d['fecha']<=timezone.localdate():raise ValidationError('El cobro debe ser posterior o igual a la emisión y no puede estar en el futuro.')
                    if d['importe']>saldo(factura):raise ValidationError('El importe supera el saldo pendiente.')
                    if factura.cobros.filter(referencia__iexact=d['referencia']).exists():raise ValidationError('Ya existe un cobro con esa referencia.')
                    if pf.condiciones_pago.get('metodo_pago')=='PPD' and factura.cobros.filter(fecha__gt=d['fecha']).exists():raise ValidationError('Registra las parcialidades PPD en orden cronológico para conciliar sus saldos.')
                    if pf.condiciones_pago.get('metodo_pago')=='PUE' and d['importe']!=factura.total:raise ValidationError('Para este CFDI PUE registra el pago íntegro; los pagos parciales requieren revisión fiscal.')
                    obj=Cobro(factura=factura,registrado_por=actor,**{k:d[k] for k in ('fecha','importe','forma','referencia','notas')})
                    evidencia(obj,d,guardados)
                elif accion=='complemento' and factura and pf.condiciones_pago.get('metodo_pago')=='PPD':
                    f=ComplementoForm(request.POST,request.FILES,factura=factura)
                    if not f.is_valid():raise ValidationError([str(x) for errores in f.errors.values() for x in errores])
                    d=f.cleaned_data
                    if pf.version_contenido!=d['version_contenido']:raise ValidationError('La versión cambió. Recarga la página.')
                    uid,numero,dia=leer_complemento(d['archivo'],factura,d['cobro'],pf)
                    if Factura.objects.filter(uuid_cfdi=uid).exists():raise ValidationError('Este UUID ya está registrado como CFDI de ingreso y no puede ser un complemento de pago.')
                    obj=Complemento(cobro=d['cobro'],factura=factura,uuid_cfdi=uid,parcialidad=numero,fecha=dia,registrado_por=actor)
                    evidencia(obj,{'archivo':d['archivo']},guardados)
                else:raise ValidationError('Operación no disponible.')
                exp.version+=1;exp.actualizado_por=actor;exp.save(update_fields=['version','actualizado_por','actualizado_en'])
        except Exception as exc:
            for storage,nombre in guardados:storage.delete(nombre)
            if isinstance(exc,ValidationError):messages.error(request,' '.join(exc.messages))
            elif isinstance(exc,IntegrityError):messages.error(request,'Registro duplicado o conflicto concurrente. Recarga la página.')
            else:raise
        else:messages.success(request,'Registro financiero actualizado.')
        return redirect('finanzas:licitacion_cobros',pk=pk)
    data=_context(s.expediente,s); data.update(puede_operar=_puede_operar(actor,s),ff=FacturaForm(initial={'version_contenido':s.prefactura.version_contenido}),cf=CobroForm(expediente=s.expediente,initial={'version':s.expediente.version,'fecha':timezone.localdate()}),rf=ComplementoForm(factura=data['factura'],initial={'version_contenido':s.prefactura.version_contenido}),finanzas=True)
    return render(request,'finanzas/licitacion_cobros.html',data)


@login_required
@require_safe
def archivo(request,pk,tipo,registro):
    actor=_finanzas_actor(request)
    s=get_object_or_404(_solicitudes_visibles(actor),pk=pk)
    if tipo=='factura':obj=get_object_or_404(Factura,solicitud=s,pk=registro)
    elif tipo=='cobro':obj=get_object_or_404(Cobro,factura__solicitud=s,pk=registro)
    elif tipo=='complemento':obj=get_object_or_404(Complemento,factura__solicitud=s,pk=registro)
    else:raise Http404
    return _descargar(obj)


@login_required
@require_safe
def archivo_licitacion(request,uuid,tipo,registro):
    actor=exigir_permiso(request.user,'ver')
    if not acceso_finanzas_licitacion(actor):raise PermissionDenied('Facturación exclusiva de Licitaciones.')
    if tipo=='factura':obj=get_object_or_404(Factura,solicitud__expediente__uuid=uuid,pk=registro)
    elif tipo=='cobro':obj=get_object_or_404(Cobro,factura__solicitud__expediente__uuid=uuid,pk=registro)
    elif tipo=='complemento':obj=get_object_or_404(Complemento,factura__solicitud__expediente__uuid=uuid,pk=registro)
    else:raise Http404
    return _descargar(obj)


def _descargar(obj):
    archivo=obj.documento.archivo if obj.documento_id else obj.archivo
    if not archivo:raise Http404
    try:f=archivo.open('rb')
    except (OSError,ValueError):raise Http404('Archivo no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=obj.nombre_original,content_type='application/octet-stream');resp['Cache-Control']='private, no-store';resp['X-Content-Type-Options']='nosniff';return resp
