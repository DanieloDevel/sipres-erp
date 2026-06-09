from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone

from apps.recursos_humanos.models import SolicitudVacaciones


from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required

from apps.sistema.decorators import permiso_modulo_required

from .models import Empresa
from .forms import EmpresaForm


def es_usuario_direccion(user):
    """
    Temporalmente permitimos staff o superusuario.
    Después podemos cambiarlo por grupo/permiso específico: Dirección.
    """
    return user.is_authenticated and (user.is_staff or user.is_superuser)


@login_required
@user_passes_test(es_usuario_direccion)
def direccion_index(request):
    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    return render(request, 'direccion/index.html', {
        'vacaciones_pendientes': vacaciones_pendientes,
    })


@login_required
@user_passes_test(es_usuario_direccion)
def autorizaciones_index(request):
    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    return render(request, 'direccion/autorizaciones/index.html', {
        'vacaciones_pendientes': vacaciones_pendientes,
    })


@login_required
@user_passes_test(es_usuario_direccion)
def vacaciones_pendientes(request):
    solicitudes = SolicitudVacaciones.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto'
    ).filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).order_by('fecha_solicitud', 'fecha_inicio')

    return render(request, 'direccion/autorizaciones/vacaciones/index.html', {
        'solicitudes': solicitudes,
    })


@login_required
@user_passes_test(es_usuario_direccion)
def vacaciones_detail(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto'
        ),
        pk=pk
    )

    return render(request, 'direccion/autorizaciones/vacaciones/detail.html', {
        'solicitud': solicitud,
    })


@login_required
@user_passes_test(es_usuario_direccion)
def vacaciones_autorizar(request, pk):
    solicitud = get_object_or_404(SolicitudVacaciones, pk=pk)

    if request.method == 'POST' and solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        nombre_usuario = request.user.get_full_name() or request.user.username

        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.AUTORIZADA
        solicitud.autorizado_por = nombre_usuario
        solicitud.fecha_autorizacion = timezone.localdate()
        solicitud.observacion_direccion = request.POST.get('observacion_direccion', '').strip()

        solicitud.save(update_fields=[
            'estado',
            'autorizado_por',
            'fecha_autorizacion',
            'observacion_direccion',
            'actualizado_en',
        ])

    return redirect('/direccion/autorizaciones/vacaciones/?embed=1')


@login_required
@user_passes_test(es_usuario_direccion)
def vacaciones_rechazar(request, pk):
    solicitud = get_object_or_404(SolicitudVacaciones, pk=pk)

    if request.method == 'POST' and solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        nombre_usuario = request.user.get_full_name() or request.user.username

        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.RECHAZADA
        solicitud.autorizado_por = nombre_usuario
        solicitud.fecha_autorizacion = timezone.localdate()
        solicitud.observacion_direccion = request.POST.get('observacion_direccion', '').strip()

        solicitud.save(update_fields=[
            'estado',
            'autorizado_por',
            'fecha_autorizacion',
            'observacion_direccion',
            'actualizado_en',
        ])

    return redirect('/direccion/autorizaciones/vacaciones/?embed=1')


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def empresas_index(request):
    empresas = Empresa.objects.all().order_by('nombre_comercial')

    return render(request, 'direccion/empresas/index.html', {
        'empresas': empresas,
    })


@login_required
@permiso_modulo_required('DIRECCION', 'crear')
def empresa_create(request):
    if request.method == 'POST':
        form = EmpresaForm(request.POST)

        if form.is_valid():
            empresa = form.save()
            return redirect(f'/direccion/empresas/{empresa.id}/?embed=1')
    else:
        form = EmpresaForm()

    return render(request, 'direccion/empresas/form.html', {
        'form': form,
        'titulo': 'Nueva empresa',
        'modo': 'crear',
    })


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def empresa_detail(request, pk):
    empresa = get_object_or_404(
        Empresa.objects.prefetch_related('trabajadores'),
        pk=pk
    )

    trabajadores = empresa.trabajadores.select_related(
        'area',
        'puesto',
        'horario_laboral',
    ).order_by(
        'nombre',
        'apellido_paterno',
        'apellido_materno',
    )

    return render(request, 'direccion/empresas/detail.html', {
        'empresa': empresa,
        'trabajadores': trabajadores,
    })


@login_required
@permiso_modulo_required('DIRECCION', 'editar')
def empresa_update(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)

    if request.method == 'POST':
        form = EmpresaForm(request.POST, instance=empresa)

        if form.is_valid():
            form.save()
            return redirect(f'/direccion/empresas/{empresa.id}/?embed=1')
    else:
        form = EmpresaForm(instance=empresa)

    return render(request, 'direccion/empresas/form.html', {
        'form': form,
        'empresa': empresa,
        'titulo': 'Editar empresa',
        'modo': 'editar',
    })


@login_required
@permiso_modulo_required('DIRECCION', 'editar')
def empresa_toggle_activa(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)

    if request.method == 'POST':
        empresa.activa = not empresa.activa
        empresa.save(update_fields=['activa', 'actualizado_en'])

    return redirect(f'/direccion/empresas/{empresa.id}/?embed=1')