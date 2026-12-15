from decimal import Decimal, ROUND_HALF_UP, localcontext
from hashlib import sha256
from pathlib import Path
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.files import File
from .models import VersionDocumentoLicitacion
# LIC-UX-LIC-27: reutilizar evidencia del expediente.
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion, PresentacionLicitacion, FalloLicitacion
from .services.permisos import exigir_permiso
from .views_documentos import validar_documento

D = Decimal
CENT = D('0.01')
RESULTADOS = [('ADJUDICADA','Adjudicada'),('PARCIAL','Adjudicación parcial'),('NO_ADJUDICADA','No adjudicada'),('DESIERTA','Desierta'),('CANCELADA','Cancelada')]


def fecha_campo(label):
    return forms.DateTimeField(label=label, input_formats=['%Y-%m-%dT%H:%M'], widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type':'datetime-local','class':'form-control'}))


def archivo_campo(label):
    return forms.FileField(label=label+' (archivo nuevo, opcional)', required=False, validators=[validar_documento], widget=forms.ClearableFileInput(attrs={'class':'form-control','accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))


class EvidenciaSeguimientoForm(forms.Form):
    documento = forms.ModelChoiceField(queryset=VersionDocumentoLicitacion.objects.none(),required=False,label='Reutilizar documento del expediente',widget=forms.Select(attrs={'class':'form-select'}))
    def __init__(self,*args,expediente,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['documento'].queryset=VersionDocumentoLicitacion.objects.filter(requisito__expediente=expediente).select_related('requisito').order_by('requisito__nombre','-version')
        self.fields['documento'].label_from_instance=lambda v:f'{v.requisito.nombre} · v{v.version} · {v.nombre_original}'
    def clean(self):
        d=super().clean()
        if not self.has_error('archivo') and not self.has_error('documento') and bool(d.get('documento'))==bool(d.get('archivo')):
            self.add_error('documento','Selecciona un documento existente o adjunta uno nuevo, no ambos.')
        return d

class PresentacionForm(EvidenciaSeguimientoForm):
    version = forms.IntegerField(widget=forms.HiddenInput, min_value=1)
    fecha = fecha_campo('Fecha y hora real de presentación')
    modalidad = forms.ChoiceField(choices=[('Presencial','Presencial'),('Electrónica','Electrónica'),('Mixta','Mixta'),('OTRA','Otra')],widget=forms.Select(attrs={'class':'form-select'}))
    otra = forms.CharField(required=False,max_length=100,label='Otra modalidad (especificar)',widget=forms.TextInput(attrs={'class':'form-control'}))
    referencia = forms.CharField(required=False,max_length=255,label='Referencia o folio del acuse',widget=forms.TextInput(attrs={'class':'form-control'}))
    archivo = archivo_campo('Acuse de recepción')
    notas = forms.CharField(required=False,max_length=4000,label='Observaciones',widget=forms.Textarea(attrs={'class':'form-control','rows':2}))
    confirma = forms.BooleanField(label='Confirmo que la propuesta autorizada fue presentada oficialmente.')
    def __init__(self,*args,minimo=None,**kwargs):
        super().__init__(*args,**kwargs); self.minimo=minimo
        w=self.fields['fecha'].widget
        if minimo: w.attrs['min']=timezone.localtime(minimo).strftime('%Y-%m-%dT%H:%M')
        w.attrs['max']=timezone.localtime(timezone.now()).strftime('%Y-%m-%dT%H:%M')
    def clean(self):
        d=super().clean()
        if d.get('modalidad')=='OTRA' and not d.get('otra'): self.add_error('otra','Especifica la modalidad.')
        if d.get('fecha') and d['fecha']>timezone.now(): self.add_error('fecha','La presentación debe haber ocurrido.')
        elif d.get('fecha') and self.minimo and d['fecha']<self.minimo: self.add_error('fecha','La presentación no puede preceder a la autorización interna.')
        return d


class FalloForm(EvidenciaSeguimientoForm):
    version = forms.IntegerField(widget=forms.HiddenInput,min_value=1)
    fecha = fecha_campo('Fecha y hora real del fallo')
    alcance = forms.ChoiceField(choices=FalloLicitacion._meta.get_field('alcance').choices,widget=forms.Select(attrs={'class':'form-select'}))
    archivo = archivo_campo('Acta o documento oficial del fallo')
    notas = forms.CharField(required=False,max_length=4000,label='Observaciones generales',widget=forms.Textarea(attrs={'class':'form-control','rows':2}))
    confirma = forms.BooleanField(label='Confirmo que las cantidades y los importes coinciden con el fallo oficial.')
    def __init__(self,*args,minimo=None,**kwargs):
        super().__init__(*args,**kwargs); self.minimo=minimo
        w=self.fields['fecha'].widget
        if minimo: w.attrs['min']=timezone.localtime(minimo).strftime('%Y-%m-%dT%H:%M')
        w.attrs['max']=timezone.localtime(timezone.now()).strftime('%Y-%m-%dT%H:%M')
    def clean_fecha(self):
        f=self.cleaned_data['fecha']
        if self.minimo and f<self.minimo: raise ValidationError('El fallo no puede preceder a la presentación.')
        if f>timezone.now(): raise ValidationError('El fallo debe haber ocurrido.')
        return f


class PartidaForm(forms.Form):
    resultado = forms.ChoiceField(choices=[('', 'Selecciona resultado')]+RESULTADOS,widget=forms.Select(attrs={'class':'form-select lic-resultado'}))
    cantidad = forms.DecimalField(label='Cantidad adjudicada',required=False,min_value=0,max_digits=20,decimal_places=3,widget=forms.NumberInput(attrs={'class':'form-control lic-cantidad','step':'0.001'}))
    subtotal = forms.DecimalField(required=False,min_value=0,max_digits=20,decimal_places=2,label='Importe adjudicado sin IVA',widget=forms.NumberInput(attrs={'class':'form-control lic-subtotal','step':'0.01'}))
    impuesto = forms.DecimalField(required=False,min_value=0,max_digits=20,decimal_places=2,label='IVA adjudicado',widget=forms.NumberInput(attrs={'class':'form-control lic-impuesto','step':'0.01'}))
    lote = forms.CharField(required=False,max_length=100,widget=forms.TextInput(attrs={'class':'form-control lic-lote'}))
    motivo = forms.CharField(required=False,max_length=1000,widget=forms.TextInput(attrs={'class':'form-control lic-motivo'}))


def preparar_filas(r):
    datos=r.economia.snapshot
    filas=datos.get('filas',[])
    if not filas or datos.get('moneda') not in {'MXN','USD','EUR'}: raise ValidationError('No hay una propuesta económica autorizada utilizable.')
    return filas, datos['moneda']


def resultado_general(filas):
    estados={x['resultado'] for x in filas}
    if estados=={'ADJUDICADA'}: return 'ADJUDICADA_TOTAL'
    if estados & {'ADJUDICADA','PARCIAL'}: return 'ADJUDICADA_PARCIAL'
    if estados=={'DESIERTA'}: return 'DESIERTA'
    if estados=={'CANCELADA'}: return 'CANCELADA'
    return 'NO_ADJUDICADA'


def construir_resultado(filas_forms, alcance):
    filas=[]; errores=False
    with localcontext() as ctx:
        ctx.prec=60
        for original,f in filas_forms:
            if not f.is_valid(): errores=True; continue
            d=f.cleaned_data; estado=d['resultado']; q=d['cantidad'] or D(0); sub=d['subtotal'] or D(0); iva=d['impuesto'] or D(0); ofertada=D(original['cantidad'])
            if estado=='ADJUDICADA' and q!=ofertada: f.add_error('cantidad','Debe coincidir con la cantidad ofertada; usa parcial si es menor.')
            if estado=='PARCIAL' and not D(0)<q<ofertada: f.add_error('cantidad','Debe ser mayor a cero y menor que la cantidad ofertada.')
            if estado in ('ADJUDICADA','PARCIAL'):
                if d['subtotal'] is None or d['impuesto'] is None: f.add_error('subtotal','Confirma los importes oficiales, incluido IVA (0 si no aplica).')
            elif q or sub or iva: f.add_error('cantidad','Una partida no adjudicada no puede tener cantidad ni importes adjudicados.')
            if (estado!='ADJUDICADA' or sub!=D(original['subtotal']) or iva!=D(original['impuesto'])) and not d['motivo']:
                f.add_error('motivo','Indica el motivo o referencia de la diferencia según el acta.')
            if alcance=='LOTE' and not d['lote']: f.add_error('lote','Identifica el lote de esta partida.')
            if f.errors: errores=True; continue
            filas.append({'id':original['id'],'numero':original['numero'],'descripcion':original['descripcion'],'unidad':original['unidad'],'cantidad_ofertada':str(ofertada),'subtotal_ofertado':str(original['subtotal']),'impuesto_ofertado':str(original['impuesto']),'cantidad_adjudicada':str(q),'subtotal':str(sub),'impuesto':str(iva),'total':str(sub+iva),'resultado':estado,'lote':d['lote'] if alcance=='LOTE' else '', 'motivo':d['motivo']})
        if errores: return None
        return filas


def guardar_evidencia_seleccionada(obj,d):
    v=d.get('documento')
    if not v:
        return guardar_evidencia(obj,d['archivo'])
    # Copia interna inmutable: el rollback de seguimiento nunca elimina el original.
    if v.requisito.expediente_id!=obj.expediente_id:
        raise ValidationError('La evidencia no pertenece a este expediente.')
    try:
        with v.archivo.open('rb') as origen:
            f=File(origen,name=v.nombre_original)
            validar_documento(f)
            guardar_evidencia(obj,f)
            if obj.sha256!=v.sha256:
                raise ValidationError('El documento no coincide con su huella registrada.')
    except (OSError,ValueError) as exc:
        raise ValidationError('No se pudo recuperar el documento seleccionado.') from exc

def guardar_evidencia(obj,archivo):
    h=sha256()
    for trozo in archivo.chunks(): h.update(trozo)
    archivo.seek(0)
    obj.nombre_original=Path(archivo.name).name[:255]; obj.sha256=h.hexdigest()
    obj.archivo.save(archivo.name,archivo,save=False)
    obj.save(force_insert=True)


def actualizar(e, actor, estado):
    e.estado=estado; e.version+=1; e.actualizado_por=actor
    e.save(update_fields=['estado','version','actualizado_por','actualizado_en'])


@login_required
@require_http_methods(['GET','POST'])
def seguimiento(request,uuid):
    actor=exigir_permiso(request.user,'ver')
    e=get_object_or_404(ExpedienteLicitacion.objects.select_related('empresa','dependencia'),uuid=uuid)
    p=PresentacionLicitacion.objects.filter(expediente=e).select_related('revision__economia','registrado_por').first()
    fallo=FalloLicitacion.objects.filter(expediente=e).select_related('registrado_por').first()
    r=p.revision if p else e.revisiones_finales.select_related('economia').first()
    autorizada=bool(r and r.estado=='AUTORIZADA')
    puede=usuario_tiene_permiso(actor,'LICITACIONES','editar')
    puede_presentar=puede and autorizada and e.estado=='LISTA_PARA_PRESENTAR' and not p
    puede_fallo=puede and bool(p) and not fallo and e.estado=='EN_ESPERA_FALLO'
    inicial={'version':e.version,'fecha':timezone.localtime(timezone.now()).replace(second=0,microsecond=0)}
    minimo_p=r.resuelto_en.replace(second=0,microsecond=0) if autorizada and r.resuelto_en else None
    minimo_f=p.fecha if p else None
    pf=PresentacionForm(initial=inicial,prefix='p',minimo=minimo_p,expediente=e); ff=FalloForm(initial=inicial,prefix='f',minimo=minimo_f,expediente=e); pares=[]; originales=[]; moneda=''; error=''
    if autorizada:
        try: originales,moneda=preparar_filas(r)
        except ValidationError as exc: error=' '.join(exc.messages)
    accion=request.POST.get('accion') if request.method=='POST' else ''
    if accion=='fallo' or puede_fallo:
        pares=[(o,PartidaForm(request.POST if accion=='fallo' else None,prefix=f"part-{o['id']}")) for o in originales]
    if request.method=='POST':
        actor=exigir_permiso(actor,'editar')
        if accion not in ('presentar','fallo'): raise Http404
        if accion=='presentar':
            if not puede_presentar or error: raise PermissionDenied
            pf=PresentacionForm(request.POST,request.FILES,prefix='p',minimo=minimo_p,expediente=e)
            if pf.is_valid():
                d=pf.cleaned_data; obj=None
                try:
                    with transaction.atomic():
                        bloqueado=ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk)
                        ultima=bloqueado.revisiones_finales.first()
                        if bloqueado.estado!='LISTA_PARA_PRESENTAR' or bloqueado.version!=d['version'] or not ultima or ultima.pk!=r.pk or ultima.estado!='AUTORIZADA' or PresentacionLicitacion.objects.filter(expediente=bloqueado).exists(): raise ValidationError('El expediente cambió. Recarga la página.')
                        if d['fecha']<ultima.resuelto_en.replace(second=0,microsecond=0): raise ValidationError('La presentación no puede preceder a la autorización interna.')
                        if bloqueado.fecha_limite and d['fecha']>bloqueado.fecha_limite and not d['notas']: raise ValidationError('La fecha supera el plazo registrado. Indica la circunstancia en observaciones.')
                        obj=PresentacionLicitacion(expediente=bloqueado,revision=ultima,fecha=d['fecha'],modalidad=d['otra'] if d['modalidad']=='OTRA' else d['modalidad'],referencia=d['referencia'],notas=d['notas'],registrado_por=actor)
                        guardar_evidencia_seleccionada(obj,d); actualizar(bloqueado,actor,'EN_ESPERA_FALLO')
                except Exception as exc:
                    if obj and obj.archivo and obj.archivo._committed: obj.archivo.storage.delete(obj.archivo.name)
                    if isinstance(exc,ValidationError): pf.add_error(None,exc)
                    else: raise
                else:
                    messages.success(request,'Presentación oficial registrada.'); return redirect('licitaciones:expediente_seguimiento',uuid=e.uuid)
        else:
            if not puede_fallo or error: raise PermissionDenied
            ff=FalloForm(request.POST,request.FILES,prefix='f',minimo=minimo_f,expediente=e)
            if ff.is_valid():
                d=ff.cleaned_data; filas=construir_resultado(pares,d['alcance'])
                if filas is not None:
                    obj=None
                    try:
                        with transaction.atomic():
                            bloqueado=ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk)
                            if bloqueado.estado!='EN_ESPERA_FALLO' or bloqueado.version!=d['version'] or FalloLicitacion.objects.filter(expediente=bloqueado).exists(): raise ValidationError('El expediente cambió. Recarga la página.')
                            if d['fecha']<p.fecha: raise ValidationError('El fallo no puede preceder a la presentación.')
                            resultado=resultado_general(filas)
                            if d['alcance']=='TOTAL' and len({x['resultado'] for x in filas})>1: raise ValidationError('Para resultados diferentes utiliza fallo por partida o lote.')
                            with localcontext() as ctx:
                                ctx.prec=60; sub=sum((D(x['subtotal']) for x in filas),D(0)); iva=sum((D(x['impuesto']) for x in filas),D(0)); total=sub+iva
                                if total>=D('1e18'): raise ValidationError('El total excede la capacidad del registro.')
                            obj=FalloLicitacion(expediente=bloqueado,presentacion=p,fecha=d['fecha'],alcance=d['alcance'],resultado=resultado,partidas=filas,moneda=moneda,subtotal=sub,impuesto=iva,total=total,notas=d['notas'],registrado_por=actor)
                            guardar_evidencia_seleccionada(obj,d); actualizar(bloqueado,actor,'EN_CUMPLIMIENTO' if resultado.startswith('ADJUDICADA') else 'CANCELADA' if resultado=='CANCELADA' else 'CERRADA')
                    except Exception as exc:
                        if obj and obj.archivo and obj.archivo._committed: obj.archivo.storage.delete(obj.archivo.name)
                        if isinstance(exc,ValidationError): ff.add_error(None,exc)
                        else: raise
                    else:
                        messages.success(request,'Fallo oficial registrado.'); return redirect('licitaciones:expediente_seguimiento',uuid=e.uuid)
    return render(request,'licitaciones/seguimiento.html',dict(e=e,p=p,fallo=fallo,r=r,autorizada=autorizada,puede_presentar=puede_presentar,puede_fallo=puede_fallo,pf=pf,ff=ff,pares=pares,moneda=moneda,error=error,originales=originales))


@login_required
@require_safe
def descargar(request,uuid,tipo):
    exigir_permiso(request.user,'ver')
    modelo={'presentacion':PresentacionLicitacion,'fallo':FalloLicitacion}.get(tipo)
    if modelo is None: raise Http404
    obj=get_object_or_404(modelo,expediente__uuid=uuid)
    try: f=obj.archivo.open('rb')
    except (OSError,ValueError): raise Http404('Archivo no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=obj.nombre_original,content_type='application/octet-stream')
    resp['Cache-Control']='private, no-store'; resp['X-Content-Type-Options']='nosniff'; return resp
