from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion, FalloLicitacion, ContratoLicitacion, EntregaContractualLicitacion, ObligacionContractualLicitacion, VersionDocumentoLicitacion, LogisticaLicitacion
from .services.permisos import exigir_permiso
from .services.logistica import filas as filas_logistica, ACTIVOS
from .views_documentos import validar_documento
from .services.equipos import series_disponibles, vincular_entrega  # LIC-UX-LIC-30
from .views_equipos import relacion_equipos
from django.utils.text import slugify  # LIC-UX-LIC-29

D=Decimal

def fecha(label, **kwargs):
    return forms.DateField(label=label,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),**kwargs)

class Base(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    def estilo(self):
        for k,f in self.fields.items():
            if not isinstance(f.widget,(forms.HiddenInput,forms.CheckboxInput)):
                f.widget.attrs['class']='form-select' if isinstance(f.widget,forms.Select) else 'form-control'

class EvidenciaForm(Base):
    documento=forms.ModelChoiceField(queryset=VersionDocumentoLicitacion.objects.none(),required=False,label='Reutilizar documento del expediente')
    archivo=forms.FileField(required=False,validators=[validar_documento],label='O cargar evidencia nueva',widget=forms.ClearableFileInput(attrs={'accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))
    def __init__(self,*args,expediente,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['documento'].queryset=VersionDocumentoLicitacion.objects.filter(requisito__expediente=expediente).select_related('requisito').order_by('requisito__nombre','-version')
        self.fields['documento'].label_from_instance=lambda v:f'{v.requisito.nombre} · v{v.version} · {v.nombre_original}'
        self.estilo()
    def clean(self):
        d=super().clean()
        if bool(d.get('documento'))==bool(d.get('archivo')):raise ValidationError('Selecciona un documento existente o carga uno nuevo, no ambos.')
        return d

# Las entregas ya tienen su propio seguimiento y vencimiento. No duplicarlas.
OBLIGACIONES_SUGERIDAS=(
    ('garantia_cumplimiento','Garantía de cumplimiento'),
    ('garantia_anticipo','Garantía de anticipo'),
    ('acta','Acta de entrega-recepción (si es obligación adicional)'),
    ('garantia_funcionamiento','Garantía de funcionamiento'),
    ('instalacion','Instalación y pruebas (si es obligación adicional)'),
    ('capacitacion','Capacitación (si es obligación adicional)'),
)

class RevisionObligacionesMixin:
    def __init__(self,*args,contrato=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.contrato_revision=contrato
        self.existentes=list(contrato.obligaciones.all()) if contrato else []
        nombres={slugify(o.nombre) for o in self.existentes}
        self.claves_ob=[]
        for clave,nombre in OBLIGACIONES_SUGERIDAS:
            if slugify(nombre) in nombres: continue
            self.claves_ob.append((clave,nombre))
            self.fields['ob_'+clave]=forms.BooleanField(required=False,label=nombre)
            self.fields['ob_fecha_'+clave]=fecha('Fecha límite contractual',required=False)
            self.fields['ob_nota_'+clave]=forms.CharField(max_length=4000,required=False,label='Condiciones o alcance (opcional)',widget=forms.Textarea(attrs={'rows':2}))
        self.fields['ob_revision']=forms.ChoiceField(label='Estado de la revisión',choices=[('pendiente','Guardar y revisar después'),('completa','Confirmo que todas las obligaciones adicionales aplicables están identificadas (o que no existen).')],initial='pendiente')
        self.estilo()

    @property
    def campos_contrato(self):
        return [self[k] for k in self.fields if k!='version' and not k.startswith('ob_')]

    @property
    def filas_ob(self):
        return [(self['ob_'+k],self['ob_fecha_'+k],self['ob_nota_'+k]) for k,_ in self.claves_ob]

    def clean(self):
        d=super().clean(); nuevas=[]
        for k,nombre in self.claves_ob:
            if not d.get('ob_'+k): continue
            limite=d.get('ob_fecha_'+k)
            if not limite:
                self.add_error('ob_fecha_'+k,'Indica la fecha límite que establece el contrato.')
            else:
                nuevas.append(dict(nombre=nombre,fecha_limite=limite,notas=d.get('ob_nota_'+k,'')))
        d['nuevas_obligaciones']=nuevas
        return d

class RevisionObligacionesForm(RevisionObligacionesMixin,Base):
    pass


def guardar_revision(contrato,d,actor):
    # El expediente ya está bloqueado dentro de la misma transacción.
    existentes={slugify(o.nombre) for o in contrato.obligaciones.all()}
    for datos in d['nuevas_obligaciones']:
        if slugify(datos['nombre']) in existentes:
            raise ValidationError('La obligación ya existe. Recarga el expediente.')
        ObligacionContractualLicitacion.objects.create(contrato=contrato,registrado_por=actor,**datos)
        existentes.add(slugify(datos['nombre']))
    completa=d['ob_revision']=='completa'
    contrato.obligaciones_revisadas_en=timezone.now() if completa else None
    contrato.obligaciones_revisadas_por=actor if completa else None
    contrato.save(update_fields=['obligaciones_revisadas_en','obligaciones_revisadas_por'])


class ContratoForm(RevisionObligacionesMixin,EvidenciaForm):
    numero=forms.CharField(max_length=180,label='Número de contrato o pedido oficial')
    firma=fecha('Fecha de firma')
    fecha_limite=fecha('Fecha límite contractual de entrega')
    lugar=forms.CharField(max_length=255,required=False,label='Lugar de entrega')
    notas=forms.CharField(max_length=4000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Condiciones y observaciones')
    confirma=forms.BooleanField(label='Confirmo que los datos corresponden al contrato firmado.')
    def clean(self):
        d=super().clean()
        if d.get('firma') and d['firma']>timezone.localdate():self.add_error('firma','La firma debe haber ocurrido.')
        if d.get('firma') and d.get('fecha_limite') and d['fecha_limite']<d['firma']:self.add_error('fecha_limite','No puede ser anterior a la firma.')
        return d

class EntregaForm(EvidenciaForm):
    fecha=fecha('Fecha real de entrega')
    referencia=forms.CharField(max_length=180,required=False,label='Folio de acta o acuse')
    recibido_por=forms.CharField(max_length=180,label='Persona que recibió en la dependencia')
    notas=forms.CharField(max_length=4000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones')
    confirma=forms.BooleanField(label='Confirmo que estas cantidades fueron entregadas y aceptadas por la dependencia.')
    def __init__(self,*args,filas,**kwargs):
        expediente=kwargs["expediente"]
        super().__init__(*args,**kwargs)
        for r in filas:
            if r['disponible']>0:
                self.fields['cant_'+r['clave']]=forms.DecimalField(required=False,min_value=0,max_value=r['disponible'],max_digits=20,decimal_places=3,label=f"{r['numero']} · {r['descripcion']} ({r['unidad']})",widget=forms.NumberInput(attrs={'class':'form-control','step':'0.001','placeholder':str(r['disponible'])}))
                disponibles=series_disponibles(expediente,r['clave'])
                if disponibles.exists():
                    campo=forms.ModelMultipleChoiceField(queryset=disponibles,required=False,label=f"Series entregadas · {r['numero']} · {r['descripcion']} (opcional)",widget=forms.SelectMultiple(attrs={'class':'form-select','size':4}),help_text='Selecciona únicamente las series realmente entregadas. Ctrl permite seleccionar varias.')
                    campo.label_from_instance=lambda s:f'{s.serie} · recepción #{s.recepcion_id}'
                    self.fields['equipos_'+r['clave']]=campo
    def clean(self):
        d=super().clean()
        for k,v in list(d.items()):
            if k.startswith('equipos_') and len(v)>Decimal(d.get('cant_'+k[8:]) or 0):self.add_error(k,'Las series seleccionadas superan la cantidad entregada.')
        return d
    def clean_fecha(self):
        v=self.cleaned_data['fecha']
        if v>timezone.localdate():raise ValidationError('La entrega debe haber ocurrido.')
        return v

class ObligacionForm(Base):
    nombre=forms.CharField(max_length=220,label='Obligación o garantía')
    fecha_limite=fecha('Fecha límite')
    notas=forms.CharField(max_length=4000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Condiciones')
    def __init__(self,*args,**kwargs):super().__init__(*args,**kwargs);self.estilo()

class CumplirForm(EvidenciaForm):
    fecha=fecha('Fecha real de cumplimiento')
    confirma=forms.BooleanField(label='Confirmo el cumplimiento de esta obligación según la evidencia.')
    def clean_fecha(self):
        v=self.cleaned_data['fecha']
        if v>timezone.localdate():raise ValidationError('El cumplimiento debe haber ocurrido.')
        return v


def partidas(fallo,contrato):
    liberadas=defaultdict(Decimal); cumplidas=defaultdict(Decimal)
    if contrato:
        for entrega in contrato.entregas.all():
            for k,v in entrega.cantidades.items():cumplidas[str(k)]+=D(v)
    if fallo:
        for log in LogisticaLicitacion.objects.filter(adquisicion__fallo=fallo,adquisicion__estado__in=ACTIVOS).select_related('adquisicion').prefetch_related('recepciones'):
            for r in filas_logistica(log):
                liberadas[r['clave']]+=r['esperada'] if r['no_fisica'] else r['entregada']
    resultado=[]
    for r in fallo.partidas if fallo else []:
        q=D(r['cantidad_adjudicada'])
        if q<=0:continue
        k=str(r['id']); entregada=cumplidas[k]; liberada=min(q,liberadas[k])
        resultado.append(dict(r,clave=k,adjudicada=q,liberada=liberada,entregada=entregada,pendiente=q-entregada,disponible=max(D(0),liberada-entregada)))
    return resultado


def evidencia(obj,d,guardados):
    if d.get('documento'):
        v=d['documento'];obj.documento=v;obj.nombre_original=v.nombre_original;obj.sha256=v.sha256
    else:
        archivo=d['archivo'];h=sha256()
        for trozo in archivo.chunks():h.update(trozo)
        archivo.seek(0);obj.nombre_original=Path(archivo.name).name[:255];obj.sha256=h.hexdigest()
        obj.archivo.save(archivo.name,archivo,save=False);guardados.append((obj.archivo.storage,obj.archivo.name))
    obj.save()

@login_required
@require_http_methods(['GET','POST'])
def cumplimiento(request,uuid):
    actor=exigir_permiso(request.user,'ver')
    e=get_object_or_404(ExpedienteLicitacion.objects.select_related('empresa','dependencia'),uuid=uuid)
    formulario_error=None; accion_error=None
    if request.method=='POST':
        exigir_permiso(actor,'editar');guardados=[]; f=None; accion=None
        try:
            with transaction.atomic():
                exp=ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk)
                if exp.estado!='EN_CUMPLIMIENTO' or str(exp.version)!=request.POST.get('version'):raise ValidationError('El expediente cambió o no está en cumplimiento. Recarga la página.')
                fallo=get_object_or_404(FalloLicitacion,expediente=exp,resultado__in=['ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL'])
                contrato=ContratoLicitacion.objects.filter(expediente=exp).first()
                accion=request.POST.get('accion');datos=partidas(fallo,contrato)
                if accion=='contrato' and not contrato:f=ContratoForm(request.POST,request.FILES,expediente=exp,auto_id='contrato_%s')
                elif accion=='revisar_obligaciones' and contrato:f=RevisionObligacionesForm(request.POST,contrato=contrato,auto_id='revision_ob_%s')
                elif accion=='entrega' and contrato:f=EntregaForm(request.POST,request.FILES,expediente=exp,filas=datos)
                elif accion=='obligacion' and contrato:f=ObligacionForm(request.POST)
                elif accion=='cumplir' and contrato:f=CumplirForm(request.POST,request.FILES,expediente=exp)
                else:raise ValidationError('Operación no disponible.')
                if not f.is_valid():raise ValidationError([str(err) for errores in f.errors.values() for err in errores])
                d=f.cleaned_data
                if accion=='contrato':
                    if d['firma']<timezone.localtime(fallo.fecha).date():raise ValidationError('La firma no puede ser anterior al fallo.')
                    obj=ContratoLicitacion(expediente=exp,registrado_por=actor,**{k:d[k] for k in ('numero','firma','fecha_limite','lugar','notas')});evidencia(obj,d,guardados)
                    guardar_revision(obj,d,actor)
                elif accion=='revisar_obligaciones':
                    guardar_revision(contrato,d,actor)
                elif accion=='entrega':
                    if d['fecha']<contrato.firma:raise ValidationError('La entrega no puede ser anterior a la firma.')
                    cantidades={k[5:]:str(v) for k,v in d.items() if k.startswith('cant_') and v and v>0}
                    if not cantidades:raise ValidationError('Indica al menos una cantidad entregada.')
                    obj=EntregaContractualLicitacion(contrato=contrato,registrado_por=actor,cantidades=cantidades,**{k:d[k] for k in ('fecha','referencia','recibido_por','notas')});evidencia(obj,d,guardados)
                    vincular_entrega(f,obj,cantidades)
                elif accion=='obligacion':
                    ObligacionContractualLicitacion.objects.create(contrato=contrato,registrado_por=actor,**{k:d[k] for k in ('nombre','fecha_limite','notas')})
                    contrato.obligaciones_revisadas_en=None; contrato.obligaciones_revisadas_por=None
                    contrato.save(update_fields=['obligaciones_revisadas_en','obligaciones_revisadas_por'])
                else:
                    obj=get_object_or_404(ObligacionContractualLicitacion,pk=request.POST.get('obligacion'),contrato=contrato,cumplida_en__isnull=True)
                    obj.cumplida_en=d['fecha'];obj.cumplida_por=actor;evidencia(obj,d,guardados)
                exp.version+=1;exp.actualizado_por=actor;exp.save(update_fields=['version','actualizado_por','actualizado_en'])
        except Exception as exc:
            for storage,nombre in guardados:storage.delete(nombre)
            if isinstance(exc,ValidationError):
                if accion in ('contrato','revisar_obligaciones','entrega') and f is not None:
                    if f.is_valid(): f.add_error(None,exc)
                    formulario_error=f; accion_error=accion
                else: messages.error(request,' '.join(exc.messages))
            else:raise
        else:
            messages.success(request,'Cumplimiento contractual actualizado.')
            return redirect('licitaciones:expediente_cumplimiento',uuid=uuid)
        if formulario_error is None:
            return redirect('licitaciones:expediente_cumplimiento',uuid=uuid)
    fallo=FalloLicitacion.objects.filter(expediente=e,resultado__in=['ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL']).first()
    contrato=ContratoLicitacion.objects.filter(expediente=e).first();datos=partidas(fallo,contrato);hoy=timezone.localdate()
    editable=bool(fallo and e.estado=='EN_CUMPLIMIENTO' and usuario_tiene_permiso(actor,'LICITACIONES','editar'))
    obligaciones=list(contrato.obligaciones.order_by('fecha_limite','pk')) if contrato else []
    entregas=[]
    if contrato:
        for ent in contrato.entregas.order_by('-pk'):
            entregas.append(dict(ent=ent,items=[dict(r,cantidad=ent.cantidades[r['clave']]) for r in datos if r['clave'] in ent.cantidades]))
    completos=sum(r['pendiente']==0 for r in datos); porcentaje=round(100*completos/len(datos)) if datos else 0
    inicial={'version':e.version,'fecha':hoy}
    firma_evento=e.eventos.filter(tipo='FIRMA',estado='REALIZADO').order_by('-fecha').first()
    return render(request,'licitaciones/cumplimiento.html',dict(e=e,fallo=fallo,c=contrato,filas=datos,equipos_recepcion=relacion_equipos(e),editable=editable,completos=completos,porcentaje=porcentaje,hoy=hoy,obligaciones=obligaciones,entregas=entregas,completo=bool(contrato and datos and completos==len(datos) and (contrato.obligaciones_revisadas_en or e.estado=='CERRADA') and all(o.cumplida_en for o in obligaciones)),accion_error=accion_error,rf=(formulario_error if accion_error=='revisar_obligaciones' else RevisionObligacionesForm(contrato=contrato,auto_id='revision_ob_%s',initial={'version':e.version})),cf=(formulario_error if accion_error=='contrato' else ContratoForm(expediente=e,auto_id='contrato_%s',initial=dict(inicial,firma=timezone.localtime(firma_evento.fecha).date() if firma_evento else hoy))),ef=(formulario_error if accion_error=='entrega' else EntregaForm(expediente=e,filas=datos,auto_id='entrega_%s',initial=inicial)),of=ObligacionForm(initial=inicial,auto_id='obligacion_%s'),uf=CumplirForm(expediente=e,initial=inicial,auto_id='cumplir_%s'),puede_entregar=any(r['disponible']>0 for r in datos)))

@login_required
@require_safe
def descargar(request,uuid,tipo,pk):
    exigir_permiso(request.user,'ver')
    if tipo=='contrato':obj=get_object_or_404(ContratoLicitacion,expediente__uuid=uuid,pk=pk)
    elif tipo=='entrega':obj=get_object_or_404(EntregaContractualLicitacion,contrato__expediente__uuid=uuid,pk=pk)
    elif tipo=='obligacion':obj=get_object_or_404(ObligacionContractualLicitacion,contrato__expediente__uuid=uuid,pk=pk,cumplida_en__isnull=False)
    else:raise Http404
    archivo=obj.documento.archivo if obj.documento_id else obj.archivo
    if not archivo:raise Http404
    try:f=archivo.open('rb')
    except (OSError,ValueError):raise Http404('Archivo no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=obj.nombre_original,content_type='application/octet-stream');resp['Cache-Control']='private, no-store';resp['X-Content-Type-Options']='nosniff';return resp
