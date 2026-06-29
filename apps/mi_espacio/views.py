from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from apps.recursos_humanos.models import Trabajador, SolicitudVacaciones
from .forms import SolicitudVacacionesEmpleadoForm

from datetime import datetime

from django.http import JsonResponse
from django.core.exceptions import ValidationError

from apps.recursos_humanos.services.vacaciones_service import calcular_preview_solicitud_vacaciones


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

@login_required
def vacaciones_preview(request):
    trabajador = getattr(request.user, 'trabajador', None)

    if not trabajador:
        perfil = getattr(request.user, 'perfil_sistema', None)
        trabajador = getattr(perfil, 'trabajador', None) if perfil else None

    if not trabajador:
        return JsonResponse({
            'ok': False,
            'error': 'No tienes un trabajador vinculado a tu usuario.'
        }, status=400)

    fecha_inicio_raw = request.GET.get('fecha_inicio', '').strip()
    fecha_fin_raw = request.GET.get('fecha_fin', '').strip()

    if not fecha_inicio_raw or not fecha_fin_raw:
        return JsonResponse({
            'ok': False,
            'error': 'Debes seleccionar fecha de inicio y fecha final.'
        }, status=400)

    try:
        fecha_inicio = datetime.strptime(fecha_inicio_raw, '%Y-%m-%d').date()
        fecha_fin = datetime.strptime(fecha_fin_raw, '%Y-%m-%d').date()

        preview = calcular_preview_solicitud_vacaciones(
            trabajador=trabajador,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin
        )

        return JsonResponse({
            'ok': True,
            'dias_solicitados': str(preview['dias_solicitados']),
            'fecha_reintegro': preview['fecha_reintegro'].strftime('%Y-%m-%d'),
            'fecha_reintegro_texto': preview['fecha_reintegro'].strftime('%d/%m/%Y'),
            'periodo_anual_inicio': preview['periodo_anual_inicio'].strftime('%d/%m/%Y') if preview['periodo_anual_inicio'] else '',
            'periodo_anual_fin': preview['periodo_anual_fin'].strftime('%d/%m/%Y') if preview['periodo_anual_fin'] else '',
            'dias_asignados_anio': str(preview['dias_disponibles']),
            'dias_usados': str(preview['dias_usados']),
            'dias_disponibles_actuales': str(preview['dias_restantes']),
            'dias_solicitud': str(preview['dias_solicitados']),
            'dias_restantes_si_envia': str(max(preview['dias_restantes'] - preview['dias_solicitados'], 0)
            ),
        })
    except ValidationError as error:
        return JsonResponse({
            'ok': False,
            'error': str(error)
        }, status=400)

    except Exception as error:
        return JsonResponse({
            'ok': False,
            'error': f'No se pudo calcular la solicitud: {error}'
        }, status=400)