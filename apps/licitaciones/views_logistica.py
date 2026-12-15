from decimal import Decimal
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_POST
from apps.almacen.models import UbicacionAlmacen
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import AdquisicionLicitacion, ExpedienteLicitacion, LogisticaLicitacion, RecepcionLicitacion
from .services.permisos import exigir_permiso
from .services.logistica import ACTIVOS, filas, resumen, registrar_evento
from .services.equipos import campos_equipos, preparar_series, guardar_equipos  # LIC-UX-LIC-30


def consulta():
    return LogisticaLicitacion.objects.select_related('adquisicion__fallo__expediente__empresa').prefetch_related('recepciones__ubicacion__almacen','recepciones__recibido_por','recepciones__solicitado_por','recepciones__entregado_por','recepciones__series_equipos','recepciones__fotos_equipos').filter(adquisicion__estado__in=ACTIVOS)

def preavisos():
    return [{'log':l,'estado':resumen(l),'filas':filas(l)} for l in consulta().order_by('-activada_en')]

def ubis(log):
    # Empresa física existente; no se permite recibir material en otra empresa.
    codigo=log.adquisicion.fallo.expediente.empresa.nombre_comercial.strip().upper()
    return UbicacionAlmacen.objects.filter(activo=True,almacen__activo=True,almacen__empresa=codigo).select_related('almacen').order_by('almacen__nombre','nombre')

class FormBase(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    def estilo(self):
        for k,f in self.fields.items():
            if k!='version' and not isinstance(f.widget,(forms.CheckboxInput,forms.CheckboxSelectMultiple)):
                f.widget.attrs['class']='form-select' if isinstance(f.widget,forms.Select) else 'form-control'

class EnvioForm(FormBase):
    estado_envio=forms.ChoiceField(choices=[('ESPERADO','Envío esperado'),('EN_TRANSITO','En tránsito (despacho confirmado por proveedor)')],label='Situación del envío')
    transportista=forms.CharField(max_length=180,required=False,label='Transportista')
    guia=forms.CharField(max_length=500,required=False,label='Guía o guías de rastreo')
    entrega_estimada=forms.DateField(required=False,label='Fecha estimada de llegada',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    notas=forms.CharField(max_length=3000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones')
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.estilo()

class NoFisicaForm(FormBase):
    partida=forms.ChoiceField(label='Partida sin recepción física')
    motivo=forms.CharField(max_length=500,widget=forms.Textarea(attrs={'rows':2}),label='Motivo (servicio, licencia digital, etc.)')
    def __init__(self,*args,log,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['partida'].choices=[(r['clave'],f"{r['numero']} · {r['descripcion']}") for r in filas(log) if not r['no_fisica'] and r['recibida']==0]
        self.estilo()

class RecepcionForm(FormBase):  # LIC-UX-LIC-19
    observaciones=forms.CharField(max_length=3000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones, faltantes o incidencias')
    confirma=forms.BooleanField(label='Confirmo que Almacén recibió físicamente las cantidades indicadas para esta licitación.')
    def __init__(self,*args,log,**kwargs):
        super().__init__(*args,**kwargs)
        for r in filas(log):
            if r['pendiente']>0:
                self.fields['cant_'+r['clave']]=forms.DecimalField(min_value=0,max_value=r['pendiente'],max_digits=14,decimal_places=3,required=False,initial=None,label=f"{r['numero']} · {r['descripcion']} ({r['unidad']})",widget=forms.NumberInput(attrs={'step':'0.001','placeholder':'0'}))
        campos_equipos(self,[r for r in filas(log) if r['pendiente']>0])
        self.estilo()

class EquiposForm(FormBase):
    def __init__(self,*args,log,recepcion,**kwargs):
        super().__init__(*args,**kwargs)
        campos_equipos(self,[r for r in filas(log) if r['clave'] in recepcion.cantidades])
        self.estilo()

class EntregaForm(FormBase):
    recibido_nombre=forms.CharField(max_length=180,label='Persona que recibió el material')
    notas_entrega=forms.CharField(max_length=3000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones de entrega')
    confirma=forms.BooleanField(label='Confirmo la entrega física de todo el material de esta recepción.')
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.estilo()


def contexto(a, usuario, area):
    l=consulta().filter(adquisicion=a).first()
    if not l:return {'log':None}
    datos=filas(l); registros=[]
    for r in l.recepciones.all():
        items=[dict(x,cantidad=r.cantidades[x['clave']],series=[s for s in r.series_equipos.all() if s.partida==x['clave']]) for x in datos if x['clave'] in r.cantidades]
        nombre=(r.solicitado_por.get_full_name() or r.solicitado_por.get_username()) if r.solicitado_por_id else ''
        puede_equipos=(a.fallo.expediente.estado=='EN_CUMPLIMIENTO' and area=='ALMACEN' and usuario_tiene_permiso(usuario,'ALMACEN','preparar_material'))
        registros.append({'r':r,'items':items,'equipos_form':EquiposForm(log=l,recepcion=r,auto_id=f'equipos_{r.pk}_%s',initial={'version':l.version}) if puede_equipos else None,'entrega_form':EntregaForm(initial={'version':l.version,'recibido_nombre':nombre})})
    activo=a.fallo.expediente.estado=='EN_CUMPLIMIENTO'
    editar=activo and area=='LICITACIONES' and usuario_tiene_permiso(usuario,'LICITACIONES','ver') and usuario_tiene_permiso(usuario,'LICITACIONES','editar')  # LIC-UX-LIC-13
    recibir=activo and area=='ALMACEN' and usuario_tiene_permiso(usuario,'ALMACEN','preparar_material')
    entregar=activo and area=='ALMACEN' and usuario_tiene_permiso(usuario,'ALMACEN','entregar_material')
    solicitar=activo and area=='LICITACIONES' and usuario_tiene_permiso(usuario,'LICITACIONES','enviar')
    return dict(log=l,log_filas=datos,log_estado=resumen(l),log_registros=registros,log_area=area,log_editar=editar,log_clasificar=editar,log_recibir=recibir and any(r['pendiente']>0 for r in datos),log_entregar=entregar,log_solicitar=solicitar,log_no_fisica=editar and any(not r['no_fisica'] and r['recibida']==0 for r in datos),log_envio_form=EnvioForm(initial={k:getattr(l,k) for k in ('version','estado_envio','transportista','guia','entrega_estimada','notas')}),log_nofisica_form=NoFisicaForm(log=l,initial={'version':l.version}),log_recepcion_form=RecepcionForm(log=l,initial={'version':l.version}))


def bloqueo(pk):
    a0=get_object_or_404(AdquisicionLicitacion,pk=pk)
    e=ExpedienteLicitacion.objects.select_for_update().get(pk=a0.fallo.expediente_id)
    a=AdquisicionLicitacion.objects.select_for_update().get(pk=pk)
    l=get_object_or_404(LogisticaLicitacion.objects.select_for_update(),adquisicion=a)
    if e.estado!='EN_CUMPLIMIENTO' or a.estado not in ACTIVOS:raise ValidationError('La adquisición no está disponible para operaciones logísticas.')
    return l


def procesar(request,pk,area):
    accion=request.POST.get('log_accion')
    permisos={('LICITACIONES','envio'):'editar',('LICITACIONES','no_fisica'):'editar',('LICITACIONES','restaurar_fisica'):'editar',('ALMACEN','recibir'):'preparar_material',('ALMACEN','equipos'):'preparar_material',('ALMACEN','entregar'):'entregar_material',('LICITACIONES','solicitar'):'enviar'}
    permiso=permisos.get((area,accion))
    if not permiso:raise PermissionDenied
    actor=exigir_permiso(request.user,permiso,area)
    archivos_guardados=[]; f=None; r=None
    try:
        with transaction.atomic():
            l=bloqueo(pk)
            if str(l.version)!=request.POST.get('version'):raise ValidationError('El registro cambió. Recarga y vuelve a confirmar.')
            if accion=='envio':
                f=EnvioForm(request.POST)
                if not f.is_valid():raise ValidationError('Revisa los datos del envío.')
                d=f.cleaned_data
                campos=('estado_envio','transportista','guia','entrega_estimada','notas')
                cambio=any(getattr(l,k)!=d[k] for k in campos[:-1])
                for k in campos:setattr(l,k,d[k])
                registrar_evento(l,actor,'ENVIO',{k:str(d[k] or '') for k in campos})
                if cambio:
                    from .services.avisos_flujo import aviso_despacho
                    aviso_despacho(l)
            elif accion=='no_fisica':
                f=NoFisicaForm(request.POST,log=l)
                if not f.is_valid():raise ValidationError('Selecciona una partida sin recepciones y registra el motivo.')
                l.no_fisicas={**l.no_fisicas,f.cleaned_data['partida']:f.cleaned_data['motivo']}
                registrar_evento(l,actor,'SIN_RECEPCION_FISICA',{'partida':f.cleaned_data['partida'],'motivo':f.cleaned_data['motivo']})
                from .services.avisos_flujo import aviso_despacho
                aviso_despacho(l)
            elif accion=='restaurar_fisica':
                clave=request.POST.get('partida')
                if clave not in l.no_fisicas:raise ValidationError('La partida no está marcada como no física.')
                l.no_fisicas={k:v for k,v in l.no_fisicas.items() if k!=clave}
                registrar_evento(l,actor,'RESTAURAR_RECEPCION',{'partida':clave})
                from .services.avisos_flujo import aviso_despacho
                aviso_despacho(l)
            elif accion=='recibir':
                f=RecepcionForm(request.POST,request.FILES,log=l)
                if not f.is_valid():raise ValidationError([f'{f.fields[k].label}: {error}' for k,errs in f.errors.items() if k in f.fields for error in errs] or ['Revisa los datos de recepción.'])
                d=f.cleaned_data
                cantidades={k[5:]:str(v) for k,v in d.items() if k.startswith('cant_') and v and v>0}
                if not cantidades:raise ValidationError('Indica al menos una cantidad físicamente recibida.')
                series=preparar_series(f,cantidades,l.adquisicion.fallo.expediente)
                r=RecepcionLicitacion.objects.create(logistica=l,ubicacion=None,cantidades=cantidades,observaciones=d['observaciones'],recibido_por=actor)
                guardar_equipos(r,series,d['fotos'],actor,archivos_guardados)
                registrar_evento(l,actor,'RECEPCION',{'recepcion':r.pk})
                from .services.avisos_flujo import evento_logistico
                evento_logistico(l.adquisicion,'recibir',r)
                from .services.avisos_flujo import aviso_llegada
                aviso_llegada(l.adquisicion)
            elif accion=='equipos':
                r=get_object_or_404(RecepcionLicitacion.objects.select_for_update(),pk=request.POST.get('recepcion'),logistica=l)
                f=EquiposForm(request.POST,request.FILES,log=l,recepcion=r,auto_id=f'equipos_{r.pk}_%s')
                if not f.is_valid():raise ValidationError([str(err) for errs in f.errors.values() for err in errs])
                series=preparar_series(f,r.cantidades,l.adquisicion.fallo.expediente,r)
                if not series and not f.cleaned_data['fotos']:raise ValidationError('Agrega al menos una serie o fotografía nueva.')
                guardar_equipos(r,series,f.cleaned_data['fotos'],actor,archivos_guardados)
                registrar_evento(l,actor,'EQUIPOS_RECEPCION',{'recepcion':r.pk,'series':len(series),'fotos':len(f.cleaned_data['fotos'])})
            else:
                r=get_object_or_404(RecepcionLicitacion.objects.select_for_update(),pk=request.POST.get('recepcion'),logistica=l)
                if r.entregado_en:raise ValidationError('Este resguardo ya fue entregado.')
                if accion=='solicitar':
                    if r.solicitado_en:raise ValidationError('La entrega ya fue solicitada.')
                    r.solicitado_por=actor;r.solicitado_en=timezone.now()
                    r.save(update_fields=['solicitado_por','solicitado_en'])
                else:
                    if not r.solicitado_en:raise ValidationError('Licitaciones debe solicitar la entrega previamente.')
                    f=EntregaForm(request.POST)
                    if not f.is_valid():raise ValidationError('Confirma la entrega y la persona que recibe.')
                    r.entregado_por=actor;r.entregado_en=timezone.now();r.recibido_nombre=f.cleaned_data['recibido_nombre'];r.notas_entrega=f.cleaned_data['notas_entrega']
                    r.save(update_fields=['entregado_por','entregado_en','recibido_nombre','notas_entrega'])
                registrar_evento(l,actor,accion.upper(),{'recepcion':r.pk})
                from .services.avisos_flujo import evento_logistico
                evento_logistico(l.adquisicion,accion,r)
    except Exception as exc:
        for storage,nombre in archivos_guardados:
            storage.delete(nombre)
        if not isinstance(exc,ValidationError):raise
        if accion in ('recibir','equipos') and f is not None:
            if not f.errors:f.add_error(None,exc)
            return (accion,f,r.pk if accion=='equipos' and r else None)
        messages.error(request,' '.join(exc.messages))
    else:messages.success(request,'Seguimiento actualizado.')

@login_required
@require_http_methods(['GET','POST'])
def almacen_detalle(request,pk):
    exigir_permiso(request.user,'ver','ALMACEN')
    l=get_object_or_404(consulta(),adquisicion_id=pk)
    if request.method=='POST':
        error=procesar(request,pk,'ALMACEN')
        if error:
            accion,f,rpk=error
            ctx=contexto(l.adquisicion,request.user,'ALMACEN')
            if accion=='recibir':ctx['log_recepcion_form']=f;ctx['log_error_modal']='licRecepcionModal'
            else:
                for item in ctx['log_registros']:
                    if item['r'].pk==rpk:item['equipos_form']=f
                ctx['log_error_modal']=f'licEquipos{rpk}'
            return render(request,'almacen/paqueteria/licitacion_detalle.html',dict(a=l.adquisicion,e=l.adquisicion.fallo.expediente,**ctx))
        return redirect('almacen:paqueteria_licitacion',pk=pk)
    return render(request,'almacen/paqueteria/licitacion_detalle.html',dict(a=l.adquisicion,e=l.adquisicion.fallo.expediente,**contexto(l.adquisicion,request.user,'ALMACEN')))

@login_required
@require_POST
def solicitar_entrega(request,uuid,pk):
    exigir_permiso(request.user,'enviar')
    a=get_object_or_404(AdquisicionLicitacion,pk=pk,fallo__expediente__uuid=uuid)
    procesar(request,pk,'LICITACIONES')
    return redirect('licitaciones:adquisicion_detalle',uuid=uuid,pk=pk)
