from decimal import Decimal
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.shortcuts import get_object_or_404, render, redirect
from django.http import Http404, FileResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe
from apps.core.validadores_archivos import validar_archivo_privado
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import AdquisicionLicitacion, MovimientoPagoLicitacion
from .services.permisos import exigir_direccion, exigir_permiso
from .services.pagos import resolver, reportar, importes, ESTADOS_COMPRAS
from .views_logistica import contexto, procesar


def validar(f):
    validar_archivo_privado(f,permitir_pdf=True,requerido=True)


class DecisionForm(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    accion=forms.ChoiceField(choices=[('AUTORIZAR','Autorizar'),('DEVOLVER','Devolver')],widget=forms.HiddenInput)
    motivo=forms.CharField(max_length=4000,widget=forms.Textarea(attrs={'class':'form-control','rows':3}),label='Motivo de la decisión')


class PagoForm(forms.Form):
    version=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    importe=forms.DecimalField(min_value=Decimal('0.01'),max_digits=20,decimal_places=2,label='Importe de la transferencia')
    fecha_pago=forms.DateField(widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),label='Fecha real del pago')
    referencia=forms.CharField(max_length=180,label='Referencia de operación')
    comprobante=forms.FileField(validators=[validar],widget=forms.ClearableFileInput(attrs={'accept':'.pdf,.jpg,.jpeg,.png,.webp'}))
    motivo=forms.CharField(required=False,max_length=4000,widget=forms.Textarea(attrs={'rows':2}),label='Observaciones')
    confirma=forms.BooleanField(label='Confirmo que la transferencia se realizó externamente y el comprobante corresponde a esta operación.')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for k,f in self.fields.items():
            if k not in ('version','confirma'): f.widget.attrs['class']='form-control'


def consulta():
    return AdquisicionLicitacion.objects.select_related('fallo__expediente__empresa','solicitado_por','evidencia').order_by('-solicitado_en','-pk')


@login_required
@require_safe
def bandeja(request):
    exigir_direccion(request.user)
    registros=consulta().filter(solicitado_en__isnull=False)
    return render(request,'direccion/autorizaciones/licitaciones/adquisiciones_index.html',dict(registros=registros))


@login_required
@require_http_methods(['GET','POST'])
def detalle(request,pk):
    actor=exigir_direccion(request.user)
    a=get_object_or_404(consulta(),pk=pk,solicitado_en__isnull=False)
    pagado,saldo=importes(a)
    puede_decidir=a.estado=='PENDIENTE_PAGO' and a.solicitado_por_id!=actor.pk and a.fallo.expediente.estado=='EN_CUMPLIMIENTO'
    puede_pagar=a.estado in ('PAGO_AUTORIZADO','PAGO_PARCIAL') and saldo>0 and a.fallo.expediente.estado=='EN_CUMPLIMIENTO' and usuario_tiene_permiso(actor,'DIRECCION','registrar_pago')
    form=PagoForm(initial={'version':a.version,'importe':saldo,'fecha_pago':timezone.localdate()})
    if request.method=='POST':
        tipo=request.POST.get('tipo')
        if tipo=='decision':
            if not puede_decidir: raise PermissionDenied
            decision=DecisionForm(request.POST)
            if decision.is_valid():
                try: resolver(actor=actor,pk=pk,**decision.cleaned_data)
                except ValidationError as exc: messages.error(request,' '.join(exc.messages))
                else: messages.success(request,'Decisión registrada. La autorización no equivale a un pago.')
            else: messages.error(request,'Completa el motivo y la decisión.')
            return redirect('direccion:adquisicion_licitacion_detalle',pk=pk)
        if tipo!='pago' or not puede_pagar: raise PermissionDenied
        form=PagoForm(request.POST,request.FILES)
        if form.is_valid():
            d=dict(form.cleaned_data); d.pop('confirma')
            try: reportar(actor=actor,pk=pk,**d)
            except ValidationError as exc: form.add_error(None,exc)
            else:
                messages.success(request,'Transferencia reportada. Seguimiento logístico y preaviso activados automáticamente.')
                return redirect('direccion:adquisicion_licitacion_detalle',pk=pk)
    return render(request,'direccion/autorizaciones/licitaciones/adquisicion_detail.html',dict(a=a,e=a.fallo.expediente,pagado=pagado,saldo=saldo,puede_decidir=puede_decidir,puede_pagar=puede_pagar,form=form,historial=a.movimientos_pago.select_related('registrado_por'),**contexto(a,request.user,'DIRECCION')))


@login_required
@require_safe
def compras_bandeja(request):
    exigir_permiso(request.user,'ver','COMPRAS')
    return render(request,'compras/licitaciones/index.html',dict(registros=consulta().filter(estado__in=ESTADOS_COMPRAS)))


@login_required
@require_http_methods(['GET','POST'])
def compras_detalle(request,pk):
    exigir_permiso(request.user,'ver','COMPRAS')
    a=get_object_or_404(consulta(),pk=pk,estado__in=ESTADOS_COMPRAS)
    if request.method=='POST':
        procesar(request,pk,'COMPRAS')
        return redirect('compras:licitacion_adquisicion_detalle',pk=pk)
    pagado,saldo=importes(a)
    return render(request,'compras/licitaciones/detail.html',dict(a=a,e=a.fallo.expediente,pagado=pagado,saldo=saldo,historial=a.movimientos_pago.select_related('registrado_por'),**contexto(a,request.user,'COMPRAS')))


def descargar(archivo,nombre):
    try: f=archivo.open('rb')
    except (OSError,ValueError): raise Http404('Archivo no disponible.')
    resp=FileResponse(f,as_attachment=True,filename=nombre,content_type='application/octet-stream')
    resp['Cache-Control']='private, no-store';resp['X-Content-Type-Options']='nosniff'
    return resp


@login_required
@require_safe
def evidencia_direccion(request,pk):
    exigir_direccion(request.user)
    a=get_object_or_404(consulta(),pk=pk,solicitado_en__isnull=False)
    if not a.evidencia or a.evidencia.requisito.expediente_id!=a.fallo.expediente_id: raise Http404
    return descargar(a.evidencia.archivo,a.evidencia.nombre_original)


@login_required
@require_safe
def evidencia_compras(request,pk):
    exigir_permiso(request.user,'ver','COMPRAS')
    a=get_object_or_404(consulta(),pk=pk,estado__in=ESTADOS_COMPRAS)
    if not a.evidencia or a.evidencia.requisito.expediente_id!=a.fallo.expediente_id: raise Http404
    return descargar(a.evidencia.archivo,a.evidencia.nombre_original)


@login_required
@require_safe
def comprobante_direccion(request,pk):
    exigir_direccion(request.user)
    m=get_object_or_404(MovimientoPagoLicitacion,pk=pk,accion='REPORTAR')
    return descargar(m.comprobante,m.nombre_original)


@login_required
@require_safe
def comprobante_compras(request,pk):
    exigir_permiso(request.user,'ver','COMPRAS')
    m=get_object_or_404(MovimientoPagoLicitacion,pk=pk,accion='REPORTAR',adquisicion__estado__in=ESTADOS_COMPRAS)
    return descargar(m.comprobante,m.nombre_original)
