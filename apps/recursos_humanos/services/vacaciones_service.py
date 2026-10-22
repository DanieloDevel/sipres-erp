from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from django.db.models import Q
from django.utils import timezone

from apps.recursos_humanos.models import (
    SolicitudVacaciones,
    AsistenciaDiaria,
    DiaNoLaborable,
)
from dateutil.relativedelta import relativedelta


def obtener_dias_vacaciones_por_ley(anios_cumplidos):
    """
    Tabla de vacaciones según regla legal usada por la empresa:
    1 año = 12 días
    2 años = 14 días
    3 años = 16 días
    4 años = 18 días
    5 años = 20 días
    6 a 10 años = 22 días
    11 a 15 años = 24 días
    16 a 20 años = 26 días
    y así sucesivamente.
    """

    if anios_cumplidos < 1:
        return 0

    if anios_cumplidos <= 5:
        return 12 + ((anios_cumplidos - 1) * 2)

    bloque_cinco_anios = ((anios_cumplidos - 6) // 5) + 1

    return 20 + (bloque_cinco_anios * 2)


def sumar_anios(fecha_base, anios):
    """
    Suma años respetando fechas como 29 de febrero.
    """

    try:
        return fecha_base.replace(year=fecha_base.year + anios)
    except ValueError:
        return fecha_base.replace(month=2, day=28, year=fecha_base.year + anios)


def calcular_anios_cumplidos(trabajador, fecha_referencia=None):
    if fecha_referencia is None:
        fecha_referencia = timezone.now().date()

    if not trabajador.fecha_ingreso:
        return 0

    anios = max(fecha_referencia.year - trabajador.fecha_ingreso.year, 0)

    if fecha_referencia < sumar_anios(trabajador.fecha_ingreso, anios):
        anios -= 1

    return max(anios, 0)


def obtener_periodo_anual_vacaciones(trabajador, fecha_referencia=None):
    """
    Devuelve el periodo anual vigente del trabajador según su fecha de ingreso.

    Ejemplo:
    ingreso: 26/06/2026
    referencia: 10/07/2027

    periodo:
    26/06/2027 al 25/06/2028
    """

    if fecha_referencia is None:
        fecha_referencia = timezone.now().date()

    anios_cumplidos = calcular_anios_cumplidos(trabajador, fecha_referencia)

    if anios_cumplidos < 1:
        return None, None, 0

    periodo_inicio = sumar_anios(trabajador.fecha_ingreso, anios_cumplidos)
    periodo_fin = sumar_anios(trabajador.fecha_ingreso, anios_cumplidos + 1) - timedelta(days=1)

    return periodo_inicio, periodo_fin, anios_cumplidos


def trabajador_labora_en_fecha(trabajador, fecha):
    """
    Revisa si el trabajador labora ese día según su horario laboral.
    Django/Python: lunes=0, domingo=6.
    En DetalleHorarioLaboral: lunes=1, domingo=7.
    """

    if not trabajador.horario_laboral:
        return False

    dia_semana = fecha.weekday() + 1

    detalle = trabajador.horario_laboral.detalles.filter(
        dia_semana=dia_semana
    ).first()

    if not detalle:
        return False

    return detalle.labora


def es_dia_no_laborable(trabajador, fecha):
    """
    Vacaciones excluye días no laborables/festivos/memorándums.
    Si el día no laborable aplica a todas las empresas o a la empresa del trabajador,
    se excluye.
    """

    from .calendario_laboral_service import es_no_laborable_para_trabajador

    return es_no_laborable_para_trabajador(trabajador, fecha)


def obtener_fechas_vacaciones_validas(trabajador, fecha_inicio, fecha_fin):
    """
    Devuelve únicamente los días que sí cuentan como vacaciones.

    Reglas:
    - No cuenta domingo si no lo labora.
    - No cuentan días no laborables/festivos/memorándums.
    - Solo cuenta si el trabajador labora ese día según su horario.
    """

    fechas = []
    fecha_actual = fecha_inicio

    while fecha_actual <= fecha_fin:
        if trabajador_labora_en_fecha(trabajador, fecha_actual):
            if not es_dia_no_laborable(trabajador, fecha_actual):
                fechas.append(fecha_actual)

        fecha_actual += timedelta(days=1)

    return fechas


def obtener_fechas_rango(fecha_inicio, fecha_fin):
    fechas = []
    fecha_actual = fecha_inicio

    while fecha_actual <= fecha_fin:
        fechas.append(fecha_actual)
        fecha_actual += timedelta(days=1)

    return fechas


def calcular_dias_usados_en_periodo(trabajador, periodo_inicio, periodo_fin, excluir_solicitud_id=None):
    solicitudes = SolicitudVacaciones.objects.filter(
        trabajador=trabajador,
        estado=SolicitudVacaciones.EstadoSolicitud.APROBADA,
        activo=True,
        fecha_inicio__lte=periodo_fin,
        fecha_fin__gte=periodo_inicio
    )

    if excluir_solicitud_id:
        solicitudes = solicitudes.exclude(id=excluir_solicitud_id)

    total = Decimal('0.00')

    for solicitud in solicitudes:
        total += Decimal(str(solicitud.dias_solicitados))

    return total


def calcular_resumen_vacaciones(trabajador, fecha_referencia=None, excluir_solicitud_id=None):
    """
    Calcula saldo del periodo anual actual.
    No acumula años anteriores.
    No permite vacaciones adelantadas.
    """

    if fecha_referencia is None:
        fecha_referencia = timezone.now().date()

    antiguedad = relativedelta(fecha_referencia, trabajador.fecha_ingreso) if trabajador.fecha_ingreso else None
    periodo_inicio, periodo_fin, anios_cumplidos = obtener_periodo_anual_vacaciones(
        trabajador,
        fecha_referencia
    )

    if anios_cumplidos < 1:
        return {
            'trabajador': trabajador,
            'tiene_derecho': False,
            'anios_cumplidos': anios_cumplidos,
            'antiguedad_anios': antiguedad.years if antiguedad else 0,
            'antiguedad_meses': antiguedad.months if antiguedad else 0,
            'antiguedad_dias': antiguedad.days if antiguedad else 0,
            'periodo_inicio': None,
            'periodo_fin': None,
            'dias_disponibles': Decimal('0.00'),
            'dias_correspondientes': Decimal('0.00'),
            'dias_usados': Decimal('0.00'),
            'dias_utilizados': Decimal('0.00'),
            'dias_restantes': Decimal('0.00'),
        }

    dias_disponibles = Decimal(str(obtener_dias_vacaciones_por_ley(anios_cumplidos)))

    dias_usados = calcular_dias_usados_en_periodo(
        trabajador=trabajador,
        periodo_inicio=periodo_inicio,
        periodo_fin=periodo_fin,
        excluir_solicitud_id=excluir_solicitud_id
    )

    dias_restantes = dias_disponibles - dias_usados

    if dias_restantes < 0:
        dias_restantes = Decimal('0.00')

    return {
        'trabajador': trabajador,
        'tiene_derecho': True,
        'anios_cumplidos': anios_cumplidos,
        'antiguedad_anios': antiguedad.years,
        'antiguedad_meses': antiguedad.months,
        'antiguedad_dias': antiguedad.days,
        'periodo_inicio': periodo_inicio,
        'periodo_fin': periodo_fin,
        'dias_disponibles': dias_disponibles,
        'dias_correspondientes': dias_disponibles,
        'dias_usados': dias_usados,
        'dias_utilizados': dias_usados,
        'dias_restantes': dias_restantes,
    }


def validar_solicitud_vacaciones(trabajador, fecha_inicio, fecha_fin, solicitud_id=None):
    hoy = timezone.now().date()

    if fecha_inicio < hoy:
        raise ValidationError('No se permiten vacaciones retroactivas.')

    if fecha_fin < fecha_inicio:
        raise ValidationError('La fecha final no puede ser menor que la fecha inicial.')

    if not trabajador.activo or trabajador.estado_laboral == trabajador.EstadoLaboral.BAJA:
        raise ValidationError('No se pueden solicitar vacaciones para un trabajador dado de baja.')

    fechas_validas = obtener_fechas_vacaciones_validas(
        trabajador=trabajador,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin
    )

    if not fechas_validas:
        raise ValidationError(
            'El rango seleccionado no contiene días laborables válidos para vacaciones.'
        )

    resumen = calcular_resumen_vacaciones(
        trabajador=trabajador,
        fecha_referencia=fecha_inicio,
        excluir_solicitud_id=solicitud_id
    )

    if not resumen['tiene_derecho']:
        raise ValidationError('El trabajador todavía no cumple un año para tener vacaciones.')

    dias_solicitados = Decimal(str(len(fechas_validas)))

    if dias_solicitados > resumen['dias_restantes']:
        raise ValidationError(
            f'El trabajador solo tiene {resumen["dias_restantes"]} días disponibles.'
        )

    return {
        'fechas_validas': fechas_validas,
        'dias_solicitados': dias_solicitados,
        'resumen': resumen,
    }


def preparar_solicitud_vacaciones(solicitud):
    """
    Calcula y llena los datos de saldo antes de guardar una solicitud.
    """

    datos = validar_solicitud_vacaciones(
        trabajador=solicitud.trabajador,
        fecha_inicio=solicitud.fecha_inicio,
        fecha_fin=solicitud.fecha_fin,
        solicitud_id=solicitud.id
    )

    solicitud.dias_solicitados = datos['dias_solicitados']
    solicitud.periodo_anual_inicio = datos['resumen']['periodo_inicio']
    solicitud.periodo_anual_fin = datos['resumen']['periodo_fin']
    solicitud.dias_disponibles_al_solicitar = datos['resumen']['dias_disponibles']
    solicitud.dias_usados_al_solicitar = datos['resumen']['dias_usados']
    solicitud.dias_restantes_al_solicitar = datos['resumen']['dias_restantes']
    
    solicitud.fecha_reintegro = calcular_fecha_reintegro_vacaciones(
        trabajador=solicitud.trabajador,
        fecha_fin=solicitud.fecha_fin
    )

    return solicitud


@transaction.atomic
def aprobar_solicitud_vacaciones(solicitud, usuario_autoriza, observacion=None):
    """
    Aprueba la solicitud y marca asistencias existentes como VACACIONES.

    Nota importante:
    AsistenciaDiaria depende de una importación.
    Por eso aquí actualizamos asistencias existentes.
    Si no existe asistencia para alguna fecha, se devuelve como fecha pendiente.
    """

    if solicitud.estado != SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        raise ValidationError('Solo se pueden aprobar solicitudes en estado SOLICITADA.')

    datos = validar_solicitud_vacaciones(
        trabajador=solicitud.trabajador,
        fecha_inicio=solicitud.fecha_inicio,
        fecha_fin=solicitud.fecha_fin,
        solicitud_id=solicitud.id
    )

    fechas_validas = datos['fechas_validas']

    solicitud.estado = SolicitudVacaciones.EstadoSolicitud.APROBADA
    solicitud.autorizado_por = usuario_autoriza
    solicitud.fecha_autorizacion = timezone.now().date()
    solicitud.observacion_direccion = observacion
    solicitud.dias_solicitados = datos['dias_solicitados']
    solicitud.periodo_anual_inicio = datos['resumen']['periodo_inicio']
    solicitud.periodo_anual_fin = datos['resumen']['periodo_fin']
    solicitud.dias_disponibles_al_solicitar = datos['resumen']['dias_disponibles']
    solicitud.dias_usados_al_solicitar = datos['resumen']['dias_usados']
    solicitud.dias_restantes_al_solicitar = datos['resumen']['dias_restantes']
    solicitud.save()

    asistencias_actualizadas = 0
    fechas_sin_asistencia = []

    for fecha in fechas_validas:
        asistencias = AsistenciaDiaria.objects.filter(
            trabajador=solicitud.trabajador,
            fecha=fecha
        )

        if asistencias.exists():
            asistencias.update(
                estado='VACACIONES',
                observaciones='Vacaciones aprobadas desde SiPREs.'
            )
            asistencias_actualizadas += asistencias.count()
        else:
            fechas_sin_asistencia.append(fecha)

    from apps.recursos_humanos.services.asistencia_automaticos_service import (
        aplicar_estados_automaticos_por_rango,
    )

    resultado_recalculo = aplicar_estados_automaticos_por_rango(
        fecha_inicio=solicitud.fecha_inicio,
        fecha_fin=solicitud.fecha_fin,
        trabajador=solicitud.trabajador,
    )
    registrar_evento_rrhh(
        accion="VACACIONES_AUTORIZADAS", descripcion="Se autorizó una solicitud de vacaciones.",
        entidad_tipo="SolicitudVacaciones", entidad_id=solicitud.pk,
        entidad_etiqueta=f"Vacaciones {solicitud.pk}", actor=usuario_autoriza,
        antes={"estado": SolicitudVacaciones.EstadoSolicitud.SOLICITADA},
        despues={"estado": solicitud.estado},
        referencias={"solicitud_id": solicitud.pk, "trabajador_id": solicitud.trabajador_id},
        metadatos={"canal": "RRHH", "motivo_registrado": bool(observacion)},
        clave_deduplicacion=f"rrhh:vacaciones:{solicitud.pk}:aprobada",
    )

    return {
        'solicitud': solicitud,
        'asistencias_actualizadas': asistencias_actualizadas,
        'fechas_sin_asistencia': fechas_sin_asistencia,
        'resultado_recalculo': resultado_recalculo,
    }

@transaction.atomic
def rechazar_solicitud_vacaciones(solicitud, usuario_rechaza, observacion=None):
    if solicitud.estado != SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        raise ValidationError('Solo se pueden rechazar solicitudes en estado SOLICITADA.')

    solicitud.estado = SolicitudVacaciones.EstadoSolicitud.RECHAZADA
    solicitud.autorizado_por = usuario_rechaza
    solicitud.fecha_autorizacion = timezone.now().date()
    solicitud.observacion_direccion = observacion
    solicitud.save()
    registrar_evento_rrhh(
        accion="VACACIONES_RECHAZADAS", descripcion="Se rechazó una solicitud de vacaciones.",
        entidad_tipo="SolicitudVacaciones", entidad_id=solicitud.pk,
        entidad_etiqueta=f"Vacaciones {solicitud.pk}", actor=usuario_rechaza,
        antes={"estado": SolicitudVacaciones.EstadoSolicitud.SOLICITADA},
        despues={"estado": solicitud.estado},
        referencias={"solicitud_id": solicitud.pk, "trabajador_id": solicitud.trabajador_id},
        metadatos={"canal": "RRHH", "motivo_registrado": bool(observacion)},
        clave_deduplicacion=f"rrhh:vacaciones:{solicitud.pk}:rechazada",
    )

    return solicitud


@transaction.atomic
def cancelar_solicitud_vacaciones(solicitud, observacion=None, usuario=None, canal="RRHH"):
    """
    Cancela solicitud y quita bandera VACACIONES de asistencias existentes.

    Después de esto, esas asistencias quedan como ERROR para que se recalculen/importen,
    o para que el proceso de asistencia las vuelva a determinar.
    """

    if solicitud.estado not in [
        SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        SolicitudVacaciones.EstadoSolicitud.APROBADA,
    ]:
        raise ValidationError('Solo se pueden cancelar solicitudes solicitadas o aprobadas.')

    fechas_validas = obtener_fechas_vacaciones_validas(
        trabajador=solicitud.trabajador,
        fecha_inicio=solicitud.fecha_inicio,
        fecha_fin=solicitud.fecha_fin
    )

    estado_anterior = solicitud.estado
    solicitud.estado = SolicitudVacaciones.EstadoSolicitud.CANCELADA
    solicitud.observaciones_rh = observacion
    solicitud.save()

    asistencias_actualizadas = AsistenciaDiaria.objects.filter(
        trabajador=solicitud.trabajador,
        fecha__in=fechas_validas,
        estado='VACACIONES'
    ).update(
        estado='ERROR',
        observaciones='Vacaciones canceladas. Asistencia pendiente de recalcular.'
    )
    registrar_evento_rrhh(
        accion="VACACIONES_CANCELADAS", descripcion="Se canceló una solicitud de vacaciones.",
        entidad_tipo="SolicitudVacaciones", entidad_id=solicitud.pk,
        entidad_etiqueta=f"Vacaciones {solicitud.pk}", actor=usuario,
        antes={"estado": estado_anterior}, despues={"estado": solicitud.estado},
        referencias={"solicitud_id": solicitud.pk, "trabajador_id": solicitud.trabajador_id},
        metadatos={"canal": canal, "motivo_registrado": bool(observacion)},
        clave_deduplicacion=f"rrhh:vacaciones:{solicitud.pk}:cancelada",
    )

    return {
        'solicitud': solicitud,
        'asistencias_actualizadas': asistencias_actualizadas,
    }
    

def calcular_fecha_reintegro_vacaciones(trabajador, fecha_fin):
    """
    Calcula el siguiente día hábil/laborable después de la fecha fin.

    Reglas:
    - Debe ser un día que el trabajador labore según su horario.
    - No debe ser día no laborable/festivo/memorándum.
    - Si cae domingo, descanso o festivo, se recorre hasta el siguiente válido.
    """

    fecha_reintegro = fecha_fin + timedelta(days=1)

    while True:
        if trabajador_labora_en_fecha(trabajador, fecha_reintegro):
            if not es_dia_no_laborable(trabajador, fecha_reintegro):
                return fecha_reintegro

        fecha_reintegro += timedelta(days=1)


def calcular_preview_solicitud_vacaciones(trabajador, fecha_inicio, fecha_fin, solicitud_id=None):
    """
    Calcula datos previos para mostrar en el formulario antes de guardar:
    - Días solicitados reales
    - Fecha de reintegro
    - Saldo de vacaciones
    - Periodo anual
    """

    datos = validar_solicitud_vacaciones(
        trabajador=trabajador,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        solicitud_id=solicitud_id
    )

    fecha_reintegro = calcular_fecha_reintegro_vacaciones(
        trabajador=trabajador,
        fecha_fin=fecha_fin
    )

    return {
        'dias_solicitados': datos['dias_solicitados'],
        'fecha_reintegro': fecha_reintegro,
        'periodo_anual_inicio': datos['resumen']['periodo_inicio'],
        'periodo_anual_fin': datos['resumen']['periodo_fin'],
        'dias_disponibles': datos['resumen']['dias_disponibles'],
        'dias_usados': datos['resumen']['dias_usados'],
        'dias_restantes': datos['resumen']['dias_restantes'],
        'fechas_validas': datos['fechas_validas'],
    }
