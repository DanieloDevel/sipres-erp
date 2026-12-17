from hashlib import sha256
from datetime import timedelta
# LIC-UX-LIC-27
from pathlib import Path
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.http import Http404, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe, require_POST
from .models import ConfiguracionEmpresaLicitacion as Config, DocumentoEmpresaLicitacion as Doc, VersionDocumentoEmpresaLicitacion as Ver, RequisitoDocumentalLicitacion as Req
from .services.permisos import exigir_permiso
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .views_documentos import validar_documento, SUGERENCIAS


class VersionForm(forms.Form):
    archivo = forms.FileField(validators=[validar_documento], widget=forms.FileInput(attrs={'class':'form-control','accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))
    vigencia_hasta = forms.DateField(required=False, label='Válido hasta (si aplica)', widget=forms.DateInput(attrs={'class':'form-control','type':'date'},format='%Y-%m-%d'))
    nota = forms.CharField(required=False,max_length=4000,widget=forms.Textarea(attrs={'class':'form-control','rows':2}))


class DocumentoForm(VersionForm):
    categoria = forms.ChoiceField(choices=Req.Categoria.choices,initial='LEGAL',widget=forms.Select(attrs={'class':'form-select'}))
    nombre = forms.CharField(required=False,max_length=220,widget=forms.TextInput(attrs={'class':'form-control','list':'licNombresRepo','placeholder':'Nombre o sugerencia'}))

    def clean(self):
        datos = super().clean()
        if not datos.get('nombre') and datos.get('archivo'):
            datos['nombre'] = Path(datos['archivo'].name).stem[:220]
        return datos


def guardar_version(doc, datos, actor):
    archivo = datos['archivo']
    digest = sha256()
    for chunk in archivo.chunks(): digest.update(chunk)
    archivo.seek(0)
    actual = doc.versiones.first()
    if actual and actual.sha256 == digest.hexdigest() and actual.vigencia_hasta == datos['vigencia_hasta']:
        raise ValidationError('Ya existe una versión con el mismo archivo y vigencia.')
    v = Ver(documento=doc,version=actual.version+1 if actual else 1,nombre_original=Path(archivo.name).name[:255],tamano=archivo.size,sha256=digest.hexdigest(),vigencia_hasta=datos['vigencia_hasta'],nota=datos['nota'],cargado_por=actor)
    try:
        if actual and actual.sha256 == v.sha256:
            v.archivo = actual.archivo.name
        else:
            v.archivo.save(archivo.name,archivo,save=False)
        v.save(force_insert=True)
    except Exception:
        if v.archivo and v.archivo._committed and (not actual or v.archivo.name != actual.archivo.name):
            v.archivo.storage.delete(v.archivo.name)
        raise
    return v


@login_required
@require_http_methods(['GET','POST'])
def repositorio(request):
    actor = exigir_permiso(request.user,'ver')
    configs = list(Config.objects.select_related('empresa').filter(habilitada=True,empresa__activa=True).order_by('-predeterminada','empresa__nombre_comercial'))
    empresas = [c.empresa for c in configs]
    elegido = request.POST.get('empresa') if request.method=='POST' else request.GET.get('empresa')
    empresa = next((x for x in empresas if str(x.pk)==elegido),None) if elegido else (empresas[0] if empresas else None)
    if elegido and empresa is None: raise Http404('Empresa no habilitada.')
    crear = usuario_tiene_permiso(actor,'LICITACIONES','crear')
    editar = usuario_tiene_permiso(actor,'LICITACIONES','editar')
    alta = DocumentoForm(prefix='alta')
    version = VersionForm(prefix='version')
    if request.method=='POST':
        if empresa is None: raise Http404
        accion=request.POST.get('accion')
        actor=exigir_permiso(actor,'crear' if accion=='alta' else 'editar')
        if accion not in ('alta','version','activar'): raise Http404
        alta=DocumentoForm(request.POST,request.FILES,prefix='alta') if accion=='alta' else alta
        version=VersionForm(request.POST,request.FILES,prefix='version') if accion=='version' else version
        form=alta if accion=='alta' else version
        if accion=='activar' or form.is_valid():
            try:
                with transaction.atomic():
                    if accion=='alta':
                        d=alta.cleaned_data
                        doc=Doc.objects.create(empresa=empresa,categoria=d['categoria'],nombre=d['nombre'],creado_por=actor)
                        guardar_version(doc,d,actor)
                    else:
                        doc=get_object_or_404(Doc.objects.select_for_update(),pk=request.POST.get('documento'),empresa=empresa)
                        if accion=='activar':
                            doc.activo=not doc.activo
                            doc.save(update_fields=['activo'])
                        elif not doc.activo: raise ValidationError('Reactiva el documento antes de actualizarlo.')
                        else: guardar_version(doc,version.cleaned_data,actor)
                messages.success(request,'Repositorio actualizado.')
            except (ValidationError,IntegrityError) as exc:
                messages.error(request,exc.messages[0] if isinstance(exc,ValidationError) else 'Ya existe un documento con ese nombre y categoría.')
            else:
                from django.urls import reverse
                return redirect(reverse('licitaciones:repositorio')+'?empresa='+str(empresa.pk))
        else:
            messages.error(request,'Revisa los datos: '+ ' '.join(str(e) for errores in form.errors.values() for e in errores))
    filas=[]
    if empresa:
        for doc in Doc.objects.filter(empresa=empresa).prefetch_related('versiones__cargado_por'):
            vs=list(doc.versiones.all()); v=vs[0] if vs else None
            filas.append({'doc':doc,'v':v,'historial':vs[1:],'vencido':bool(v and v.vigencia_hasta and v.vigencia_hasta<timezone.localdate()),'por_vencer':bool(doc.activo and v and v.vigencia_hasta and timezone.localdate()<=v.vigencia_hasta<=timezone.localdate()+timedelta(days=30))})
    nombres=[n for grupo in SUGERENCIAS.values() for n in grupo]
    return render(request,'licitaciones/repositorio.html',{'empresa':empresa,'empresas':empresas,'filas':filas,'alta':alta,'version':version,'puede_crear':crear,'puede_editar':editar,'nombres':nombres})


@login_required
@require_safe
def descargar(request, pk):
    exigir_permiso(request.user,'ver')
    # Mismo alcance empresarial que el listado del repositorio. Se conserva
    # la descarga de versiones históricas y documentos inactivos de empresas habilitadas.
    v=get_object_or_404(Ver, pk=pk, documento__empresa__activa=True,
                       documento__empresa__configuracion_licitaciones__habilitada=True)
    try: f=v.archivo.open('rb')
    except (OSError,ValueError): raise Http404('Archivo no disponible.')
    r=FileResponse(f,as_attachment=True,filename=v.nombre_original,content_type='application/octet-stream')
    r['Cache-Control']='private, no-store'; r['X-Content-Type-Options']='nosniff'
    return r


@login_required
@require_POST
def reutilizar(request, uuid):
    from .models import ExpedienteLicitacion as Exp, VersionDocumentoLicitacion as Version
    from .views_documentos import EDITABLES, volver
    from django.core.exceptions import PermissionDenied
    actor=exigir_permiso(request.user,'editar')
    e=get_object_or_404(Exp,uuid=uuid)
    try:
        with transaction.atomic():
            e=get_object_or_404(Exp.objects.select_for_update(),pk=e.pk)
            if e.estado not in EDITABLES: raise PermissionDenied('El expediente no permite cambios documentales.')
            req=get_object_or_404(Req.objects.select_for_update(),pk=request.POST.get('requisito'),expediente=e)
            v=get_object_or_404(Ver,pk=request.POST.get('version'),documento__empresa_id=e.empresa_id)
            doc=get_object_or_404(Doc.objects.select_for_update(),pk=v.documento_id,empresa_id=e.empresa_id,activo=True,categoria=req.categoria)
            actual=doc.versiones.first()
            if not actual or actual.pk!=v.pk:
                raise ValidationError('La versión empresarial cambió. Selecciona nuevamente el documento.')
            if v.vigencia_hasta and v.vigencia_hasta<timezone.localdate():
                raise ValidationError('El documento empresarial está vencido.')
            anterior=req.versiones.first()
            if anterior and anterior.sha256==v.sha256:
                raise ValidationError('El requisito ya tiene este archivo como versión vigente.')
            if not v.archivo.storage.exists(v.archivo.name):
                raise ValidationError('El archivo empresarial no está disponible.')
            Version.objects.create(requisito=req,version=anterior.version+1 if anterior else 1,archivo=v.archivo.name,nombre_original=v.nombre_original,tamano=v.tamano,sha256=v.sha256,nota='Incorporado desde el repositorio empresarial.',cargado_por=actor,origen_empresarial=v)
        messages.success(request,'Documento incorporado sin volver a cargar el archivo.')
    except ValidationError as exc:
        messages.error(request,exc.messages[0])
    return volver(e)
