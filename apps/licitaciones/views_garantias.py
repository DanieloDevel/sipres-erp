"""Centro histórico: no deduce vigencia de la fecha límite de una obligación."""
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import FileResponse,Http404
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_safe,require_http_methods
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill
from .models import ExpedienteLicitacion,ContratoLicitacion,FalloLicitacion,AdquisicionLicitacion,VersionDocumentoLicitacion,ObligacionContractualLicitacion
from .models.garantias import GarantiaLicitacion,TIPOS
from .models.logistica import SerieRecepcionLicitacion
from .services.permisos import exigir_permiso
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .views_cumplimiento import evidencia
from .views_documentos import validar_documento
from .views_equipos import texto

ESTADOS=('Vigente','Por vencer','Vencida','No iniciada','Sin vigencia confirmada')

def partes(fallo):
    return {str(p['id']):p for p in fallo.partidas if Decimal(str(p['cantidad_adjudicada']))>0}

def fecha(label):
    return forms.DateField(required=False,label=label,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),input_formats=['%Y-%m-%d'])

class GarantiaForm(forms.Form):
    nombre=forms.CharField(max_length=220,label='Nombre de la garantía')
    tipo=forms.ChoiceField(choices=TIPOS,label='Tipo')
    partida=forms.ChoiceField(required=False,label='Partida cubierta',help_text='Sin partida: alcance general del contrato. Describe las exclusiones en observaciones.')
    series=forms.ModelMultipleChoiceField(queryset=SerieRecepcionLicitacion.objects.none(),required=False,label='Equipos cubiertos (opcional)',widget=forms.CheckboxSelectMultiple,help_text='Selecciona únicamente equipos realmente cubiertos. Se muestran series vinculadas a entregas oficiales.')
    emisor=forms.CharField(required=False,max_length=180,label='Emisor de la garantía (fabricante, proveedor o afianzadora)')
    inicio=fecha('Inicio de vigencia')
    fin=fecha('Fin de vigencia')
    obligacion=forms.ModelChoiceField(queryset=ObligacionContractualLicitacion.objects.none(),required=False,label='Obligación contractual relacionada')
    fuente=forms.ChoiceField(choices=GarantiaLicitacion._meta.get_field('fuente').choices,label='Evidencia de la garantía')
    documento=forms.ModelChoiceField(queryset=VersionDocumentoLicitacion.objects.none(),required=False,label='Reutilizar versión documental')
    archivo=forms.FileField(required=False,validators=[validar_documento],label='Adjuntar archivo nuevo',widget=forms.ClearableFileInput(attrs={'accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))
    notas=forms.CharField(required=False,max_length=10000,label='Cobertura, exclusiones y procedimiento de atención',widget=forms.Textarea(attrs={'rows':3}))
    confirmar=forms.BooleanField(label='Confirmo que los datos corresponden al documento oficial de garantía. Las fechas en blanco no se consideran vigencia confirmada.')
    def __init__(self,*args,contrato,fallo,anterior=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.contrato=contrato; self.anterior=anterior
        self.fields['partida'].choices=[('','Contrato / alcance general')]+[(k,f"{p.get('numero',k)} · {p.get('descripcion','')}") for k,p in partes(fallo).items()]
        self.fields['series'].queryset=SerieRecepcionLicitacion.objects.filter(entrega_contractual__contrato=contrato,recepcion__logistica__adquisicion__fallo__expediente=contrato.expediente).select_related('recepcion__logistica__adquisicion')
        self.fields['series'].label_from_instance=lambda s:f'{s.serie} · {s.recepcion.logistica.adquisicion.proveedor_nombre} · Partida {partes(fallo).get(s.partida,{}).get("numero",s.partida)}'
        self.fields['obligacion'].queryset=contrato.obligaciones.all()
        self.fields['obligacion'].label_from_instance=lambda o:o.nombre
        self.fields['documento'].queryset=VersionDocumentoLicitacion.objects.filter(requisito__expediente=contrato.expediente).select_related('requisito').order_by('requisito__nombre','-version')
        self.fields['documento'].label_from_instance=lambda v:f'{v.requisito.nombre} · v{v.version} · {v.nombre_original}'
        if anterior:
            self.fields['fuente'].choices=list(self.fields['fuente'].choices)+[('ANTERIOR','Conservar evidencia de la versión anterior')]
        for field in self.fields.values():
            if isinstance(field.widget,forms.Select): field.widget.attrs['class']='form-select'
            elif not isinstance(field.widget,(forms.CheckboxInput,forms.CheckboxSelectMultiple)):field.widget.attrs['class']='form-control'
    def clean(self):
        d=super().clean(); p=d.get('partida'); series=d.get('series'); fuente=d.get('fuente'); o=d.get('obligacion')
        if d.get('inicio') and d.get('fin') and d['fin']<d['inicio']:self.add_error('fin','El fin no puede ser anterior al inicio.')
        if p and series is not None and any(s.partida!=p for s in series):self.add_error('series','Todas las series deben corresponder a la partida seleccionada.')
        if fuente=='ARCHIVO' and not d.get('archivo'):self.add_error('archivo','Adjunta el archivo de garantía.')
        if fuente=='DOCUMENTO' and not d.get('documento'):self.add_error('documento','Selecciona el documento que acredita la garantía.')
        if fuente=='OBLIGACION' and (not o or not o.cumplida_en or not (o.archivo or o.documento_id)):self.add_error('obligacion','Selecciona una obligación cumplida con evidencia disponible.')
        if fuente=='CONTRATO' and not (self.contrato.archivo or self.contrato.documento_id):self.add_error('fuente','El contrato no tiene evidencia disponible.')
        if fuente=='ANTERIOR' and not self.anterior: self.add_error('fuente','No existe una versión anterior.')
        if fuente=='ANTERIOR' and self.anterior and self.anterior.fuente=='OBLIGACION' and o!=self.anterior.obligacion:self.add_error('obligacion','Para cambiar la obligación que acredita la garantía, selecciona una nueva evidencia.')
        if fuente!='ARCHIVO' and d.get('archivo'):self.add_error('archivo','Retira el archivo o selecciona Archivo nuevo.')
        if fuente!='DOCUMENTO' and d.get('documento'):self.add_error('documento','Retira el documento o selecciona Documento del expediente.')
        return d


def estado(g,hoy):
    if g.fin and g.fin<hoy:return 'Vencida'
    if g.inicio and g.inicio>hoy:return 'No iniciada'
    if not g.inicio or not g.fin:return 'Sin vigencia confirmada'
    if g.fin<=hoy+timedelta(days=30):return 'Por vencer'
    return 'Vigente'


def filas(contratos=None):
    qs=GarantiaLicitacion.objects.filter(sustituida_por__isnull=True).select_related('contrato__expediente__empresa','contrato__expediente__dependencia','documento','obligacion','registrado_por').prefetch_related('series__recepcion__logistica__adquisicion')
    if contratos is not None:qs=qs.filter(contrato__in=contratos)
    fallos={f.expediente_id:f for f in FalloLicitacion.objects.filter(expediente__contrato_licitacion__isnull=False).prefetch_related('adquisiciones')}
    result=[];hoy=timezone.localdate()
    for g in qs:
        e=g.expediente;f=fallos.get(e.pk); pp=partes(f) if f else {}; series=list(g.series.all())
        keys={s.partida for s in series} or ({g.partida} if g.partida else set())
        productos='; '.join(f"{pp.get(k,{}).get('numero',k)} · {pp.get(k,{}).get('descripcion','')}" for k in sorted(keys)) or 'Alcance general del contrato'
        contexto='; '.join(str(p.get('descripcion','')) for p in pp.values()) if not keys else ''
        proveedores=sorted({s.recepcion.logistica.adquisicion.proveedor_nombre for s in series})
        if not proveedores and f:
            proveedores=sorted({a.proveedor_nombre for a in f.adquisiciones.all() if not keys or any(str(p['id']) in keys for p in a.partidas)})
        seriales='; '.join(s.serie for s in series)
        result.append(dict(g=g,e=e,productos=productos,contexto=contexto,proveedores='; '.join(proveedores),seriales=seriales,estado=estado(g,hoy)))
    return result


def es_garantia(t):return any(x in (t or '').casefold() for x in ('garant','fianza','warranty'))

@login_required
@require_safe
def centro(request):
    actor=exigir_permiso(request.user,'ver'); editable=usuario_tiene_permiso(actor,'LICITACIONES','editar')
    contratos=ContratoLicitacion.objects.filter(expediente__estado__in=['EN_CUMPLIMIENTO','CERRADA']).select_related('expediente__dependencia','expediente__empresa').order_by('-pk')
    rows=filas(); counts={s:sum(r['estado']==s for r in rows) for s in ESTADOS}
    # Localizar antecedentes sin convertir un plazo de entrega de fianza en vencimiento de cobertura.
    oblig=[]; docs=[]
    for o in ObligacionContractualLicitacion.objects.select_related('contrato__expediente__dependencia','contrato__expediente__empresa').filter(garantias_historicas__isnull=True):
        if es_garantia(o.nombre):oblig.append(o)
    usados=set(GarantiaLicitacion.objects.filter(sustituida_por__isnull=True,documento__isnull=False).values_list('documento_id',flat=True))
    for d in VersionDocumentoLicitacion.objects.exclude(pk__in=usados).select_related('requisito__expediente__dependencia','requisito__expediente__empresa','requisito__expediente__contrato_licitacion').order_by('requisito_id','-version'):
        if es_garantia(d.requisito.nombre) or es_garantia(d.nombre_original):docs.append(d)
    return render(request,'licitaciones/garantias.html',dict(filas=rows,counts=counts,estados=ESTADOS,contratos=contratos if editable else [],editable=editable,obligaciones=oblig,documentos=docs))

@login_required
@require_http_methods(['GET','POST'])
def registrar(request,uuid,pk=None):
    actor=exigir_permiso(request.user,'editar'); e=get_object_or_404(ExpedienteLicitacion,uuid=uuid,estado__in=['EN_CUMPLIMIENTO','CERRADA']); c=get_object_or_404(ContratoLicitacion,expediente=e); f=get_object_or_404(FalloLicitacion,expediente=e,resultado__in=['ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL'])
    anterior=get_object_or_404(GarantiaLicitacion,pk=pk,contrato=c,sustituida_por__isnull=True) if pk else None
    initial={}
    if anterior:
        initial={k:getattr(anterior,k) for k in ('nombre','tipo','partida','emisor','inicio','fin','notas','obligacion')};initial.update(series=list(anterior.series.values_list('pk',flat=True)),fuente='ANTERIOR')
    else:
        if request.GET.get('obligacion'):
            o=get_object_or_404(c.obligaciones,pk=request.GET['obligacion']);initial.update(nombre=o.nombre,obligacion=o.pk,fuente='OBLIGACION' if o.cumplida_en and (o.archivo or o.documento_id) else 'CONTRATO')
        if request.GET.get('documento'):
            doc=get_object_or_404(VersionDocumentoLicitacion,requisito__expediente=e,pk=request.GET['documento']);initial.update(nombre=doc.requisito.nombre,documento=doc.pk,fuente='DOCUMENTO')
    form=GarantiaForm(request.POST or None,request.FILES or None,contrato=c,fallo=f,anterior=anterior,initial=initial)
    if request.method=='POST' and form.is_valid():
        d=form.cleaned_data; saved=[]
        try:
            with transaction.atomic():
                ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk,estado__in=['EN_CUMPLIMIENTO','CERRADA'])
                if anterior and GarantiaLicitacion.objects.filter(sustituye=anterior).exists():raise ValidationError('Esta versión ya fue sustituida. Vuelve al centro de garantías.')
                g=GarantiaLicitacion(contrato=c,registrado_por=actor,sustituye=anterior,**{k:d[k] for k in ('nombre','tipo','partida','emisor','inicio','fin','notas','obligacion')})
                g.fuente=d['fuente']
                if g.fuente in ('ARCHIVO','DOCUMENTO'):evidencia(g,d,saved)
                elif g.fuente=='ANTERIOR':
                    g.fuente=anterior.fuente;g.documento=anterior.documento;g.archivo=anterior.archivo;g.nombre_original=anterior.nombre_original;g.sha256=anterior.sha256
                    if g.fuente=='OBLIGACION':g.obligacion=anterior.obligacion
                    g.save()
                else:g.save()
                g.series.set(d['series'])
        except BaseException as exc:
            for storage,name in saved:storage.delete(name)
            if isinstance(exc,ValidationError):form.add_error(None,exc)
            else:raise
        else:
            messages.success(request,'Garantía registrada. El expediente y su cierre permanecen sin cambios.')
            return redirect('licitaciones:garantias')
    return render(request,'licitaciones/garantia_form.html',dict(form=form,e=e,c=c,anterior=anterior))

@login_required
@require_safe
def descargar(request,pk):
    exigir_permiso(request.user,'ver');g=get_object_or_404(GarantiaLicitacion,pk=pk)
    obj=g.contrato if g.fuente=='CONTRATO' else (g.obligacion if g.fuente=='OBLIGACION' else g)
    if not obj:raise Http404
    archivo=obj.documento.archivo if obj.documento_id else obj.archivo
    if not archivo:raise Http404
    try:f=archivo.open('rb')
    except (OSError,ValueError):raise Http404('Evidencia no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=obj.nombre_original,content_type='application/octet-stream');resp['Cache-Control']='private, no-store';resp['X-Content-Type-Options']='nosniff';return resp

@login_required
@require_safe
def historial(request,pk):
    exigir_permiso(request.user,'ver');g=get_object_or_404(GarantiaLicitacion,pk=pk); versiones=[]
    while g:
        versiones.append(g);g=g.sustituye
    return render(request,'licitaciones/garantia_historial.html',dict(versiones=versiones))

@login_required
@require_safe
def exportar(request):
    exigir_permiso(request.user,'ver');wb=Workbook();ws=wb.active;ws.title='Garantías'
    ws.append(['Expediente','Dependencia','Contrato','Garantía','Tipo','Cobertura','Series','Emisor','Proveedores relacionados','Inicio','Fin','Estado','Observaciones'])
    for r in filas():
        g=r['g'];e=r['e'];values=[e.folio,e.dependencia.nombre,g.contrato.numero,g.nombre,g.get_tipo_display(),r['productos'],r['seriales'],g.emisor,r['proveedores'],g.inicio,g.fin,r['estado'],g.notas]
        row=ws.max_row+1
        for j,v in enumerate(values,1):texto(ws.cell(row,j),v)
    for cell in ws[1]:cell.fill=PatternFill('solid',fgColor='001D6C');cell.font=Font(color='FFFFFF',bold=True)
    for col,width in zip('ABCDEFGHIJKLM',[21,38,26,40,29,55,40,30,35,16,16,27,55]):ws.column_dimensions[col].width=width
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions;stream=BytesIO();wb.save(stream);stream.seek(0)
    return FileResponse(stream,as_attachment=True,filename='garantias-licitaciones.xlsx',content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
