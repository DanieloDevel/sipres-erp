from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, BadZipFile
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction, IntegrityError
from django.db.models import Prefetch
from django.http import Http404, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe
from .models import ExpedienteLicitacion, RequisitoDocumentalLicitacion as Requisito, VersionDocumentoLicitacion as Version
from .services.permisos import exigir_permiso
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.core.validadores_archivos import validar_archivo_privado

SUGERENCIAS = {
    'BASES': ['Convocatoria o invitación', 'Bases de licitación'],
    'LEGAL': ['Acta constitutiva', 'Constancia de situación fiscal', 'Identificación del representante legal', 'Poder del representante legal', 'Opinión de cumplimiento fiscal'],
    'TECNICA': ['Propuesta técnica', 'Fichas técnicas'],
    'ECONOMICA': ['Propuesta económica'],
    'ANEXOS': ['Formatos solicitados por la dependencia'],
}
EDITABLES = {'BORRADOR', 'EN_PREPARACION'}
MAX_BYTES = 100 * 1024 * 1024
MAX_IMAGEN_BYTES = 15 * 1024 * 1024


def validar_documento(f):
    if not 0 < f.size <= MAX_BYTES:
        raise ValidationError('Selecciona un archivo de hasta 100 MB, no vacío.')
    ext = Path(f.name).suffix.lower()
    if ext == '.pdf':
        return validar_archivo_privado(f, permitir_pdf=True, requerido=True, max_bytes=MAX_BYTES)
    if ext in {'.png','.jpg','.jpeg','.webp'}:
        return validar_archivo_privado(f, permitir_pdf=False, requerido=True, max_bytes=MAX_IMAGEN_BYTES)
    formatos = {'.docx':'word/document.xml', '.xlsx':'xl/workbook.xml', '.pptx':'ppt/presentation.xml'}
    if ext not in formatos:
        raise ValidationError('Usa PDF, DOCX, XLSX, PPTX, JPG, PNG o WEBP.')
    try:
        f.seek(0)
        with ZipFile(f) as z:
            nombres = set(z.namelist())
            if '[Content_Types].xml' not in nombres or formatos[ext] not in nombres:
                raise ValidationError('El archivo no corresponde al formato seleccionado.')
            if any('vbaproject' in n.lower() for n in nombres):
                raise ValidationError('No se permiten documentos con macros.')
    except (BadZipFile, OSError, ValueError) as exc:
        raise ValidationError('El documento está dañado o no es válido.') from exc
    finally:
        f.seek(0)
    return f


class RequisitoForm(forms.Form):
    categoria = forms.ChoiceField(choices=Requisito.Categoria.choices, widget=forms.Select(attrs={'class':'form-select'}))
    nombre = forms.CharField(max_length=220, label='Nombre del requisito', widget=forms.TextInput(attrs={'class':'form-control'}))
    obligatorio = forms.BooleanField(required=False, initial=True)
    observaciones = forms.CharField(required=False, max_length=4000, widget=forms.Textarea(attrs={'class':'form-control','rows':2}))
    archivo = forms.FileField(required=False, validators=[validar_documento], widget=forms.ClearableFileInput(attrs={'class':'form-control','accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nombre'].required = False

    def clean(self):
        d = super().clean()
        if not d.get('nombre'):
            if d.get('archivo'):
                d['nombre'] = Path(d['archivo'].name).stem[:220]
            else:
                self.add_error('nombre','Indica el requisito o selecciona un archivo.')
        return d


class CargaForm(forms.Form):
    archivo = forms.FileField(validators=[validar_documento], widget=forms.ClearableFileInput(attrs={'class':'form-control','accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))
    nota = forms.CharField(required=False, max_length=4000, widget=forms.Textarea(attrs={'class':'form-control','rows':2}))


def guardar_version(req, archivo, actor, nota=''):
    digest = sha256()
    for parte in archivo.chunks():
        digest.update(parte)
    archivo.seek(0)
    actual = req.versiones.first()
    if actual and actual.sha256 == digest.hexdigest():
        raise ValidationError('El archivo coincide con la versión vigente; no es necesario cargarlo otra vez.')
    v = Version(requisito=req, version=(actual.version+1 if actual else 1), nombre_original=Path(archivo.name).name[:255], tamano=archivo.size, sha256=digest.hexdigest(), nota=nota, cargado_por=actor)
    try:
        v.archivo.save(archivo.name, archivo, save=False)
        v.save(force_insert=True)
    except Exception:
        if v.archivo and v.archivo._committed:
            v.archivo.storage.delete(v.archivo.name)
        raise
    return v


def volver(e):
    return redirect('licitaciones:expediente_documentos', uuid=e.uuid)


@login_required
@require_http_methods(['GET','POST'])
def documentos(request, uuid):
    actor = exigir_permiso(request.user,'ver')
    e = get_object_or_404(ExpedienteLicitacion.objects.select_related('empresa','dependencia'),uuid=uuid)
    editable = e.estado in EDITABLES and usuario_tiene_permiso(actor,'LICITACIONES','editar')
    form = RequisitoForm(prefix='req')
    carga = CargaForm(prefix='carga')
    carga_pk = None
    carga_nombre = None
    if request.method == 'POST':
        actor = exigir_permiso(actor,'editar')
        accion = request.POST.get('accion')
        if accion == 'crear':
            form = RequisitoForm(request.POST, request.FILES, prefix='req')
            valido = form.is_valid()
        elif accion == 'cargar':
            carga = CargaForm(request.POST, request.FILES,prefix='carga')
            carga_pk = request.POST.get('requisito')
            if not carga_pk or not carga_pk.isdecimal():
                raise Http404
            carga_nombre = get_object_or_404(Requisito, pk=carga_pk, expediente=e).nombre
            valido = carga.is_valid()
        elif accion == 'sugerencias':
            seleccion = set(request.POST.getlist('sugerencia'))
            valido = True
        else:
            raise Http404
        if valido:
            try:
                with transaction.atomic():
                    e = get_object_or_404(ExpedienteLicitacion.objects.select_for_update(),pk=e.pk)
                    if e.estado not in EDITABLES:
                        raise PermissionDenied('El expediente no permite modificaciones documentales en este estado.')
                    if accion == 'crear':
                        d = form.cleaned_data
                        req = Requisito.objects.create(expediente=e,categoria=d['categoria'],nombre=d['nombre'],obligatorio=d['obligatorio'],observaciones=d['observaciones'],creado_por=actor)
                        if d.get('archivo'):
                            guardar_version(req,d['archivo'],actor)
                    elif accion == 'cargar':
                        req = get_object_or_404(Requisito.objects.select_for_update(),pk=carga_pk,expediente=e)
                        guardar_version(req,carga.cleaned_data['archivo'],actor,carga.cleaned_data['nota'])
                    else:
                        for cat, nombres in SUGERENCIAS.items():
                            for nombre in nombres:
                                if cat+'|'+nombre in seleccion:
                                    Requisito.objects.get_or_create(expediente=e,categoria=cat,nombre=nombre,defaults={'creado_por':actor,'obligatorio':True})
                messages.success(request,'Documentación actualizada.')
                return volver(e)
            except (ValidationError, IntegrityError) as exc:
                mensaje = exc.messages[0] if isinstance(exc,ValidationError) else 'Ya existe un requisito con ese nombre en la categoría.'
                if accion == 'crear': form.add_error(None,mensaje)
                elif accion == 'cargar': carga.add_error(None,mensaje)
                else: messages.error(request,mensaje)
    registros = list(e.requisitos_documentales.prefetch_related(Prefetch('versiones',queryset=Version.objects.defer('sha256').select_related('cargado_por').order_by('-version'))))
    grupos = []
    for cat,label in Requisito.Categoria.choices:
        items = []
        for r in registros:
            if r.categoria != cat: continue
            vs = list(r.versiones.all())
            items.append({'r':r,'vigente':vs[0] if vs else None,'historial':vs[1:]})
        grupos.append({'nombre':label,'items':items})
    existentes = {(r.categoria,r.nombre) for r in registros}
    sugerencias = [{'valor':cat+'|'+nombre,'nombre':nombre,'categoria':Requisito.Categoria(cat).label} for cat,nombres in SUGERENCIAS.items() for nombre in nombres if (cat,nombre) not in existentes]
    obligatorios = [i for g in grupos for i in g['items'] if i['r'].obligatorio]
    cargados = sum(bool(i['vigente']) for i in obligatorios)
    # LIC-UX-LIC-27: sugerencias por coincidencia exacta; no vincular sin confirmación.
    repositorio = []
    if editable:
        from django.utils import timezone
        from .models import DocumentoEmpresaLicitacion
        for doc in DocumentoEmpresaLicitacion.objects.filter(empresa_id=e.empresa_id,activo=True).prefetch_related('versiones'):
            versiones = list(doc.versiones.all())
            if not versiones: continue
            vigente = versiones[0]
            if vigente.vigencia_hasta and vigente.vigencia_hasta < timezone.localdate(): continue
            repositorio.append({'doc':doc,'v':vigente})
    import unicodedata
    def normalizar(valor):
        return ''.join(c for c in unicodedata.normalize('NFKD',valor.casefold().strip()) if not unicodedata.combining(c))
    por_nombre = {(d['doc'].categoria,normalizar(d['doc'].nombre)):d['v'] for d in repositorio}
    for g in grupos:
        for item in g['items']:
            if not item['vigente']:
                item['sugerido']=por_nombre.get((item['r'].categoria,normalizar(item['r'].nombre)))
    return render(request,'licitaciones/documentos.html',{'e':e,'repositorio':repositorio,'grupos':grupos,'editable':editable,'form':form,'carga':carga,'carga_pk':carga_pk,'carga_nombre':carga_nombre,'sugerencias':sugerencias,'total':len(registros),'obligatorios':len(obligatorios),'cargados':cargados,'avance':round(cargados*100/len(obligatorios)) if obligatorios else 0,'error_alta':bool(form.errors),'error_carga':bool(carga.errors)})


@login_required
@require_safe
def descargar(request, uuid, pk):
    exigir_permiso(request.user,'ver')
    v = get_object_or_404(Version,pk=pk,requisito__expediente__uuid=uuid)
    try:
        f = v.archivo.open('rb')
    except (OSError, ValueError):
        raise Http404('Archivo no disponible.')
    response = FileResponse(f, as_attachment=True, filename=v.nombre_original,content_type='application/octet-stream')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
