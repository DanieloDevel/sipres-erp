from apps.recursos_humanos.models import (
    AsistenciaDiaria,
    SolicitudVacaciones,
    IncapacidadTrabajador,
    DiaNoLaborable,
)

from apps.recursos_humanos.services.vacaciones_service import (
    obtener_fechas_vacaciones_validas,
)


def trabajador_tiene_incapacidad_en_fecha(trabajador, fecha):
    """
    Incapacidades:
    - Sí cuentan domingos.
    - Sí cuentan días festivos.
    - Si existe incapacidad registrada en el rango, tiene prioridad.
    """

    if not trabajador:
        return False

    return IncapacidadTrabajador.objects.filter(
        trabajador=trabajador,
        estado=IncapacidadTrabajador.Estado.REGISTRADA,
        fecha_inicio__lte=fecha,
        fecha_fin__gte=fecha,
    ).exists()


def trabajador_tiene_vacaciones_aprobadas_en_fecha(trabajador, fecha):
    """
    Vacaciones:
    - Solo cuentan si la solicitud está APROBADA.
    - Solo aplican en días válidos según horario laboral.
    - No cuentan días no laborables/festivos/memorándums.
    """

    if not trabajador:
        return False

    solicitudes = SolicitudVacaciones.objects.filter(
        trabajador=trabajador,
        estado=SolicitudVacaciones.EstadoSolicitud.APROBADA,
        activo=True,
        fecha_inicio__lte=fecha,
        fecha_fin__gte=fecha,
    )

    for solicitud in solicitudes:
        fechas_validas = obtener_fechas_vacaciones_validas(
            trabajador=trabajador,
            fecha_inicio=solicitud.fecha_inicio,
            fecha_fin=solicitud.fecha_fin,
        )

        if fecha in fechas_validas:
            return True

    return False


def es_no_laborable_para_trabajador(trabajador, fecha):
    """
    Día no laborable:
    - Aplica si es general para todas las empresas.
    - O si corresponde a la empresa del trabajador.
    """

    if not trabajador:
        return False

    empresa = trabajador.empresa

    existe_general = DiaNoLaborable.objects.filter(
        activo=True,
        empresa__isnull=True,
        fecha_inicio__lte=fecha,
        fecha_fin__gte=fecha,
    ).exists()

    if existe_general:
        return True

    if empresa:
        return DiaNoLaborable.objects.filter(
            activo=True,
            empresa=empresa,
            fecha_inicio__lte=fecha,
            fecha_fin__gte=fecha,
        ).exists()

    return False


def aplicar_estado_automatico_a_asistencia(asistencia):
    """
    Aplica estados automáticos a una asistencia ya creada/importada.

    Prioridad:
    1. INCAPACIDAD
    2. VACACIONES
    3. NO_LABORABLE

    Nota:
    La incapacidad tiene prioridad porque, según la regla definida,
    sí cuenta domingos y días festivos.
    """

    if not asistencia or not asistencia.trabajador:
        return asistencia

    trabajador = asistencia.trabajador
    fecha = asistencia.fecha

    estado_original = asistencia.estado
    observacion_original = asistencia.observaciones or ''

    nuevo_estado = None
    nueva_observacion = None

    if trabajador_tiene_incapacidad_en_fecha(trabajador, fecha):
        nuevo_estado = 'INCAPACIDAD'
        nueva_observacion = 'Estado automático: incapacidad registrada.'

    elif trabajador_tiene_vacaciones_aprobadas_en_fecha(trabajador, fecha):
        nuevo_estado = 'VACACIONES'
        nueva_observacion = 'Estado automático: vacaciones aprobadas.'

    elif es_no_laborable_para_trabajador(trabajador, fecha):
        nuevo_estado = 'NO_LABORABLE'
        nueva_observacion = 'Estado automático: día no laborable.'

    if not nuevo_estado:
        return asistencia

    if estado_original == nuevo_estado:
        return asistencia

    if observacion_original:
        asistencia.observaciones = f'{observacion_original}\n{nueva_observacion}'
    else:
        asistencia.observaciones = nueva_observacion

    asistencia.estado = nuevo_estado
    asistencia.save(update_fields=['estado', 'observaciones', 'actualizado_en'])

    return asistencia


def aplicar_estados_automaticos_a_importacion(importacion):
    """
    Aplica reglas automáticas a todas las asistencias de una importación.

    Se debe ejecutar al final del proceso de importación biométrica,
    después de que las asistencias ya fueron creadas.
    """

    asistencias = AsistenciaDiaria.objects.filter(
        importacion=importacion,
        trabajador__isnull=False,
    ).select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__horario_laboral',
    )

    total_revisadas = 0
    total_actualizadas = 0

    for asistencia in asistencias:
        estado_anterior = asistencia.estado

        aplicar_estado_automatico_a_asistencia(asistencia)

        total_revisadas += 1

        if asistencia.estado != estado_anterior:
            total_actualizadas += 1

    return {
        'total_revisadas': total_revisadas,
        'total_actualizadas': total_actualizadas,
    }


def aplicar_estados_automaticos_por_rango(fecha_inicio, fecha_fin, trabajador=None):
    """
    Útil para recalcular un rango después de aprobar/cancelar vacaciones
    o después de registrar incapacidades.

    Si se manda trabajador, recalcula solo ese trabajador.
    Si no, recalcula todos.
    """

    asistencias = AsistenciaDiaria.objects.filter(
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
        trabajador__isnull=False,
    ).select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__horario_laboral',
    )

    if trabajador:
        asistencias = asistencias.filter(trabajador=trabajador)

    total_revisadas = 0
    total_actualizadas = 0

    for asistencia in asistencias:
        estado_anterior = asistencia.estado

        aplicar_estado_automatico_a_asistencia(asistencia)

        total_revisadas += 1

        if asistencia.estado != estado_anterior:
            total_actualizadas += 1

    return {
        'total_revisadas': total_revisadas,
        'total_actualizadas': total_actualizadas,
    }