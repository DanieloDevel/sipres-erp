from .views_logistica import contexto, procesar  # LIC-UX-LIC-13
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction, IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.http import FileResponse, Http404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion, FalloLicitacion, AdquisicionLicitacion, VersionDocumentoLicitacion
from .models.mercado import CotizacionMercadoLicitacion
from .services.permisos import exigir_permiso, exigir_direccion
from .services.avisos_adquisiciones import notificar_solicitud
from .models import RequisitoDocumentalLicitacion
from .views_documentos import validar_documento, guardar_version
# LIC-UX-LIC-26: simplificación de adquisiciones sin alterar autorizaciones previas.

D=Decimal
CENT=D('0.01')

def money(n):
    return n.quantize(CENT, rounding=ROUND_HALF_UP)

def importe(filas, envio, otros):
    with localcontext() as ctx:
        ctx.prec=60
        total=sum((money(D(r['cantidad'])*D(r['precio'])) for r in filas),D(0))+envio+otros
        if total>=D('1e18'): raise ValidationError('El importe supera la capacidad del registro.')
        return total

@transaction.atomic
def generar(actor, expediente_id):
    e=ExpedienteLicitacion.objects.select_for_update().get(pk=expediente_id)
    if e.estado!='EN_CUMPLIMIENTO': raise PermissionDenied('La adquisición requiere una adjudicación vigente.')
    fallo=FalloLicitacion.objects.select_related('presentacion__revision__economia').get(expediente=e)
    if fallo.resultado not in ('ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL'): raise PermissionDenied
    if fallo.adquisiciones.exists(): return 0
    autorizadas={r['id']:r for r in fallo.presentacion.revision.economia.snapshot['filas']}
    grupos=defaultdict(list)
    for adjudicada in fallo.partidas:
        if adjudicada['resultado'] not in ('ADJUDICADA','PARCIAL'): continue
        r=autorizadas.get(adjudicada['id'])
        q=D(adjudicada['cantidad_adjudicada'])
        if not r or not r.get('cotizacion') or not D(0)<q<=D(r['cantidad']):
            raise ValidationError('La partida adjudicada no coincide con la propuesta autorizada.')
        grupos[r['cotizacion']].append((r,adjudicada))
    if not grupos: raise ValidationError('No hay partidas adjudicadas.')
    for cot_id, pares in grupos.items():
        cot=CotizacionMercadoLicitacion.objects.filter(pk=cot_id,expediente=e).first()
        if not cot: raise ValidationError('No está disponible una cotización de origen.')
        primero=pares[0][0]
        filas=[dict(id=r['id'],numero=r['numero'],descripcion=r['descripcion'],unidad=r['unidad'],cantidad=a['cantidad_adjudicada'],precio=str(r['precio']),precio_origen=str(r['precio']),lote=a.get('lote',''),subtotal_adjudicado=a['subtotal'],total_adjudicado=a['total']) for r,a in pares]
        envio=D(primero['envio']); otros=D(primero['otros'])
        AdquisicionLicitacion.objects.create(fallo=fallo,cotizacion=cot,proveedor_nombre=primero['proveedor'],moneda=primero['moneda'],origen={'filas':filas,'envio':str(envio),'otros':str(otros),'referencia':primero['referencia'],'vigencia':primero['vigencia'],'cotizacion':cot_id},partidas=filas,envio=envio,otros_costos=otros,subtotal=importe(filas,envio,otros),referencia=primero['referencia'],fecha_cotizacion=cot.fecha,entrega=primero['entrega'],condiciones=primero['condiciones'],evidencia_id=primero.get('evidencia'),creado_por=actor,actualizado_por=actor)
    return len(grupos)

class AdquisicionForm(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    referencia=forms.CharField(max_length=120,required=False,label='Referencia externa del proveedor (opcional)')
    fecha_cotizacion=forms.DateField(label='Fecha de cotización',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    envio=forms.DecimalField(min_value=0,max_digits=20,decimal_places=2,label='Envío sin IVA')
    otros_costos=forms.DecimalField(min_value=0,max_digits=20,decimal_places=2,label='Otros gastos sin IVA')
    tasa_iva=forms.ChoiceField(required=False,label='IVA de compra',choices=[('', 'Selecciona el IVA aplicable'),('16','16 % sobre subtotal'),('0','0 / Sin IVA'),('manual','Importe exacto de la cotización')])
    impuesto=forms.DecimalField(min_value=0,max_digits=20,decimal_places=2,required=False,label='Importe de IVA de compra',widget=forms.NumberInput(attrs={'step':'0.01'}))
    entrega=forms.CharField(max_length=180,required=False,label='Plazo y condiciones de entrega')
    condiciones=forms.CharField(required=False,max_length=5000,widget=forms.Textarea(attrs={'rows':2}),label='Condiciones de pago')
    notas=forms.CharField(required=False,max_length=5000,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones')
    evidencia=forms.ModelChoiceField(queryset=VersionDocumentoLicitacion.objects.none(),required=False,label='Evidencia del expediente')
    archivo_actualizado=forms.FileField(required=False,label='Adjuntar cotización actualizada (opcional)',validators=[validar_documento],widget=forms.FileInput(attrs={'accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))
    confirma=forms.BooleanField(required=False,label='Confirmo cantidades, vigencia, disponibilidad, gastos e IVA con el proveedor; solicito autorización de pago.')
    def __init__(self,*args,adquisicion,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['evidencia'].queryset=VersionDocumentoLicitacion.objects.filter(requisito__expediente=adquisicion.fallo.expediente).select_related('requisito').order_by('requisito__nombre','-version')
        self.fields['evidencia'].label_from_instance=lambda v:f'{v.requisito.nombre} · v{v.version} · {v.nombre_original}'
        self.fields['evidencia'].empty_label='Seleccionar documento del expediente'
        self.adquisicion=adquisicion
        if not self.is_bound:
            # Nunca sustituir una evidencia ya guardada; sólo sugerir la de origen si falta.
            if not self.initial.get('evidencia'):
                origen=adquisicion.cotizacion
                if origen.expediente_id==adquisicion.fallo.expediente_id and self.fields['evidencia'].queryset.filter(pk=origen.evidencia_id).exists():
                    self.initial['evidencia']=origen.evidencia_id
            iva=adquisicion.impuesto
            self.initial['tasa_iva']='manual' if iva is not None else ''
        for k,f in self.fields.items():
            if k not in ('version','confirma'): f.widget.attrs['class']='form-select' if isinstance(f.widget,forms.Select) else 'form-control'
        for r in adquisicion.partidas:
            self.fields[f"precio_{r['id']}"]=forms.DecimalField(min_value=0,max_digits=16,decimal_places=4,initial=r['precio'],widget=forms.NumberInput(attrs={'class':'form-control lic-precio','step':'0.0001'}),label='Precio unitario sin IVA')
    def clean(self):
        d=super().clean()
        solicitar=self.data.get('accion')=='solicitar'
        tasa=d.get('tasa_iva')
        precios=[f"precio_{r['id']}" for r in self.adquisicion.partidas]
        if tasa in ('16','0') and all(k in d for k in precios+['envio','otros_costos']):
            try:
                filas=[dict(r,precio=str(d[k])) for r,k in zip(self.adquisicion.partidas,precios)]
                d['impuesto']=money(importe(filas,d['envio'],d['otros_costos'])*D(tasa)/D(100))
            except ValidationError as exc:
                self.add_error(None,exc)
        elif tasa=='manual' and d.get('impuesto') is None and not self.has_error('impuesto'):
            self.add_error('impuesto','Indica el importe exacto de IVA de la cotización (puede ser 0).')
        elif not tasa:
            d['impuesto']=None
            if solicitar and not self.has_error('tasa_iva'):
                self.add_error('tasa_iva','Selecciona el IVA aplicable; usa 0 si no corresponde.')
        if solicitar:
            if not d.get('evidencia') and not d.get('archivo_actualizado') and not self.has_error('evidencia') and not self.has_error('archivo_actualizado'):
                self.add_error('evidencia','Vincula la cotización del proveedor o adjunta el archivo actualizado.')
            if not d.get('confirma'):
                self.add_error('confirma','Confirma que verificaste las condiciones actuales con el proveedor.')
        return d

    def clean_fecha_cotizacion(self):
        fecha=self.cleaned_data['fecha_cotizacion']
        if fecha>timezone.localdate(): raise ValidationError('La cotización no puede tener una fecha futura.')
        return fecha

@login_required
@require_http_methods(['GET','POST'])
def adquisiciones(request,uuid):
    actor=exigir_permiso(request.user,'ver')
    e=get_object_or_404(ExpedienteLicitacion,uuid=uuid)
    fallo=FalloLicitacion.objects.filter(expediente=e).first()
    puede=bool(fallo and fallo.resultado in ('ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL') and e.estado=='EN_CUMPLIMIENTO' and usuario_tiene_permiso(actor,'LICITACIONES','editar'))
    if request.method=='POST':
        exigir_permiso(actor,'editar')
        if not puede: raise PermissionDenied
        try: n=generar(actor,e.pk)
        except ValidationError as exc: messages.error(request,' '.join(exc.messages))
        else: messages.success(request,f'{n} borradores generados.' if n else 'Los borradores ya existen.')
        return redirect('licitaciones:expediente_adquisiciones',uuid=e.uuid)
    registros=list(fallo.adquisiciones.all()) if fallo else []
    return render(request,'licitaciones/adquisiciones.html',dict(e=e,fallo=fallo,registros=registros,puede=puede))

@login_required
@require_http_methods(['GET','POST'])
def detalle(request,uuid,pk):
    actor=exigir_permiso(request.user,'ver')
    a=get_object_or_404(AdquisicionLicitacion.objects.select_related('fallo__expediente','cotizacion'),pk=pk,fallo__expediente__uuid=uuid)
    e=a.fallo.expediente
    if request.method=='POST' and request.POST.get('log_accion') in ('envio','no_fisica','restaurar_fisica'):  # LIC-UX-LIC-13
        procesar(request,pk,'LICITACIONES')
        return redirect('licitaciones:adquisicion_detalle',uuid=uuid,pk=pk)
    editable=a.estado=='BORRADOR' and e.estado=='EN_CUMPLIMIENTO' and usuario_tiene_permiso(actor,'LICITACIONES','editar')
    enviar=editable and usuario_tiene_permiso(actor,'LICITACIONES','enviar')
    inicial={k:getattr(a,k) for k in ('version','referencia','fecha_cotizacion','envio','otros_costos','impuesto','entrega','condiciones','notas')}
    inicial['evidencia']=a.evidencia_id
    form=AdquisicionForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None,adquisicion=a,initial=inicial)
    if request.method=='POST':
        exigir_permiso(actor,'editar')
        accion=request.POST.get('accion')
        if not editable or accion not in ('guardar','solicitar'): raise PermissionDenied
        if accion=='solicitar': exigir_permiso(actor,'enviar')
        if form.is_valid():
            d=form.cleaned_data
            version_nueva=None
            try:
                with transaction.atomic():
                    exp=ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk)
                    obj=AdquisicionLicitacion.objects.select_for_update().get(pk=a.pk,fallo__expediente=exp)
                    if exp.estado!='EN_CUMPLIMIENTO' or obj.estado!='BORRADOR' or obj.version!=d['version']: raise ValidationError('El borrador cambió. Recarga la página.')
                    filas=[dict(r,precio=str(d[f"precio_{r['id']}"])) for r in obj.partidas]
                    sub=importe(filas,d['envio'],d['otros_costos']); total=sub+d['impuesto'] if d['impuesto'] is not None else None
                    if total is not None and total>=D('1e18'): raise ValidationError('El total supera la capacidad del registro.')
                    if d.get('archivo_actualizado'):
                        req,_=RequisitoDocumentalLicitacion.objects.get_or_create(expediente=exp,categoria=RequisitoDocumentalLicitacion.Categoria.ECONOMICA,nombre=f'Cotización actualizada · Adquisición {obj.pk}',defaults={'obligatorio':False,'creado_por':actor})
                        version_nueva=guardar_version(req,d['archivo_actualizado'],actor,nota='Actualización de cotización para adquisición')
                        d['evidencia']=version_nueva
                    if accion=='solicitar' and (d['impuesto'] is None or not d['confirma'] or not d['evidencia']):
                        raise ValidationError('No se ha completado la confirmación de la compra.')
                    for k in ('referencia','fecha_cotizacion','envio','otros_costos','impuesto','entrega','condiciones','notas','evidencia'): setattr(obj,k,d[k])
                    obj.partidas=filas; obj.subtotal=sub; obj.total=total; obj.version+=1; obj.actualizado_por=actor
                    if accion=='solicitar': obj.estado='PENDIENTE_PAGO'; obj.solicitado_por=actor; obj.solicitado_en=timezone.now()
                    obj.save()
                    if accion=='solicitar': notificar_solicitud(obj)
            except Exception as exc:
                if version_nueva is not None:
                    version_nueva.archivo.storage.delete(version_nueva.archivo.name)
                if isinstance(exc,ValidationError): form.add_error(None,exc)
                elif isinstance(exc,(OSError,IntegrityError)): form.add_error(None,'No se pudo guardar la adquisición o el archivo. No se envió la solicitud; vuelve a seleccionar el documento si corresponde.')
                else: raise
            else:
                messages.success(request,'Solicitud de pago enviada a Dirección.' if accion=='solicitar' else 'Borrador guardado.')
                return redirect('licitaciones:adquisicion_detalle',uuid=e.uuid,pk=a.pk)
    filas=[(r,form[f"precio_{r['id']}"]) for r in a.partidas]
    return render(request,'licitaciones/adquisicion_detalle.html',dict(e=e,a=a,form=form,filas=filas,editable=editable,enviar=enviar,historial=a.movimientos_pago.select_related("registrado_por"),**contexto(a,request.user,'LICITACIONES')))

@login_required
@require_safe
def bandeja(request):
    exigir_direccion(request.user)
    registros=AdquisicionLicitacion.objects.filter(estado='PENDIENTE_PAGO').select_related('fallo__expediente__empresa','solicitado_por').order_by('-solicitado_en')
    return render(request,'direccion/autorizaciones/licitaciones/adquisiciones_index.html',dict(registros=registros))

@login_required
@require_safe
def direccion_detalle(request,pk):
    exigir_direccion(request.user)
    a=get_object_or_404(AdquisicionLicitacion.objects.select_related('fallo__expediente','solicitado_por','evidencia'),pk=pk,estado='PENDIENTE_PAGO')
    return render(request,'direccion/autorizaciones/licitaciones/adquisicion_detail.html',dict(a=a,e=a.fallo.expediente))

@login_required
@require_safe
def evidencia_direccion(request,pk):
    exigir_direccion(request.user)
    a=get_object_or_404(AdquisicionLicitacion.objects.select_related('evidencia__requisito','fallo'),pk=pk,estado='PENDIENTE_PAGO')
    v=a.evidencia
    if not v or v.requisito.expediente_id!=a.fallo.expediente_id: raise Http404
    try: f=v.archivo.open('rb')
    except (OSError,ValueError): raise Http404('Archivo no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=v.nombre_original,content_type='application/octet-stream')
    resp['Cache-Control']='private, no-store'; resp['X-Content-Type-Options']='nosniff'
    return resp

# LIC-RC4-C: conservar las rutas existentes de Dirección.
from .views_pagos import bandeja, detalle as direccion_detalle, evidencia_direccion
