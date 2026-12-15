from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion, RevisionFinalLicitacion, VersionDocumentoLicitacion
from .services.permisos import exigir_permiso, exigir_direccion
from .services.revision import preparar_revision, enviar, resolver
from .views_exportacion import contexto_exportacion  # LIC-UX-LIC-28


class EnvioForm(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    huella=forms.CharField(max_length=64,widget=forms.HiddenInput)
    confirma=forms.BooleanField(label='Confirmo que el checklist refleja los requisitos de las bases y que la propuesta está lista para revisión.')


class DecisionForm(forms.Form):
    decision=forms.ChoiceField(choices=[('autorizar','Autorizar presentación'),('devolver','Devolver a preparación')],widget=forms.Select(attrs={'class':'form-select'}))
    motivo=forms.CharField(required=False,max_length=5000,label='Observaciones (obligatorias al devolver)',widget=forms.Textarea(attrs={'class':'form-control','rows':3}))
    confirma=forms.BooleanField(required=False,label='Confirmo que revisé las bases, los documentos y la propuesta económica de esta versión.')


@login_required
@require_http_methods(['GET','POST'])
def revision(request,uuid):
    actor=exigir_permiso(request.user,'ver')
    e=get_object_or_404(ExpedienteLicitacion,uuid=uuid)
    historial=e.revisiones_finales.select_related('solicitado_por','resuelto_por','economia')
    datos,errores,huella,_=preparar_revision(e)
    ultima=historial.first()
    if e.estado!='EN_PREPARACION' and ultima:
        datos=ultima.snapshot
        errores=[]
    form=EnvioForm(request.POST if request.method=='POST' else None,initial={'version':e.version,'huella':huella})
    puede_enviar=e.estado=='EN_PREPARACION' and usuario_tiene_permiso(actor,'LICITACIONES','enviar')
    if request.method=='POST' and form.is_valid():
        try: enviar(actor,e.pk,form.cleaned_data['version'],form.cleaned_data['huella'])
        except ValidationError as exc: form.add_error(None,exc)
        else:
            messages.success(request,'Propuesta enviada a revisión final de Dirección.')
            return redirect('licitaciones:expediente_revision',uuid=e.uuid)
    return render(request,'licitaciones/revision.html',dict(exportacion_economica=contexto_exportacion(e),e=e,datos=datos,errores=errores,form=form,puede_enviar=puede_enviar,historial=historial,ultima=ultima))


@login_required
@require_safe
def bandeja(request):
    exigir_direccion(request.user)
    registros=list(RevisionFinalLicitacion.objects.select_related('expediente','solicitado_por','resuelto_por','economia').order_by('-solicitado_en','-pk'))
    return render(request,'direccion/autorizaciones/licitaciones/revision_index.html',dict(registros=registros,pendientes=sum(r.estado=='PENDIENTE' for r in registros),autorizadas=sum(r.estado=='AUTORIZADA' for r in registros),devueltas=sum(r.estado=='DEVUELTA' for r in registros)))


@login_required
@require_http_methods(['GET','POST'])
def detalle(request,pk):
    actor=exigir_direccion(request.user)
    r=get_object_or_404(RevisionFinalLicitacion.objects.select_related('expediente','economia','solicitado_por','resuelto_por'),pk=pk)
    e=r.expediente
    puede=r.estado=='PENDIENTE' and e.estado=='EN_REVISION' and r.solicitado_por_id!=actor.pk
    form=DecisionForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try: resolver(actor,r.pk,e.pk,form.cleaned_data['decision']=='autorizar',form.cleaned_data['motivo'],form.cleaned_data['confirma'])
        except ValidationError as exc: form.add_error(None,exc)
        else:
            messages.success(request,'Resolución final registrada.')
            return redirect('direccion:revision_final_licitacion_detalle',pk=r.pk)
    return render(request,'direccion/autorizaciones/licitaciones/revision_detail.html',dict(e=e,r=r,datos=r.snapshot,form=form,puede=puede,direccion=True))


@login_required
@require_safe
def descargar(request,pk,version_id):
    exigir_direccion(request.user)
    r=get_object_or_404(RevisionFinalLicitacion,pk=pk)
    if not any(d.get('version_id')==version_id for d in r.snapshot.get('documentos',[])): raise Http404
    v=get_object_or_404(VersionDocumentoLicitacion,pk=version_id,requisito__expediente=r.expediente)
    try: f=v.archivo.open('rb')
    except (OSError,ValueError): raise Http404('Archivo no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=v.nombre_original,content_type='application/octet-stream')
    resp['Cache-Control']='private, no-store'; resp['X-Content-Type-Options']='nosniff'
    return resp
