from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from apps.recursos_humanos.models import Trabajador, SolicitudVacaciones
from .forms import SolicitudVacacionesEmpleadoForm


@login_required
def mi_espacio_index(request):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    base_template = 'base/base_embed.html' if request.GET.get('embed') == '1' else 'base/base.html'

    return render(request, 'mi_espacio/index.html', {
        'trabajador': trabajador,
        'base_template': base_template,
    })

@login_required
def mis_solicitudes_index(request):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    if not trabajador:
        return render(request, 'mi_espacio/sin_trabajador.html')

    solicitudes = SolicitudVacaciones.objects.filter(
        trabajador=trabajador
    ).order_by('-fecha_solicitud', '-id')

    return render(request, 'mi_espacio/solicitudes/index.html', {
        'trabajador': trabajador,
        'solicitudes': solicitudes,
    })


@login_required
def mis_solicitudes_vacaciones_create(request):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    if not trabajador:
        return render(request, 'mi_espacio/sin_trabajador.html')

    if request.method == 'POST':
        form = SolicitudVacacionesEmpleadoForm(request.POST)

        if form.is_valid():
            solicitud = form.save(commit=False)
            solicitud.trabajador = trabajador
            solicitud.fecha_solicitud = timezone.localdate()
            solicitud.estado = SolicitudVacaciones.EstadoSolicitud.SOLICITADA
            solicitud.save()

            return redirect('/mi-espacio/solicitudes/')
    else:
        form = SolicitudVacacionesEmpleadoForm()

    return render(request, 'mi_espacio/solicitudes/vacaciones_form.html', {
        'form': form,
        'trabajador': trabajador,
        'titulo': 'Solicitar vacaciones',
    })


@login_required
def mis_solicitudes_vacaciones_cancelar(request, pk):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    if not trabajador:
        return render(request, 'mi_espacio/sin_trabajador.html')

    solicitud = get_object_or_404(
        SolicitudVacaciones,
        pk=pk,
        trabajador=trabajador
    )

    if solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.CANCELADA
        solicitud.observaciones_rh = 'Cancelada por el trabajador antes de autorización.'
        solicitud.save(update_fields=['estado', 'observaciones_rh', 'actualizado_en'])

    return redirect('/mi-espacio/solicitudes/')