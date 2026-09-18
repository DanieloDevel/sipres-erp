from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError

from apps.recursos_humanos.models import ContratoTrabajador
from apps.direccion.services.salarios_service import asignar_salario_contractual


def obtener_contratos_validos_trabajador(trabajador):
    return ContratoTrabajador.objects.filter(
        trabajador=trabajador
    ).exclude(
        estado=ContratoTrabajador.EstadoContrato.CANCELADO
    )


def obtener_total_pruebas_trabajador(trabajador):
    return obtener_contratos_validos_trabajador(trabajador).filter(
        tipo_contrato=ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
    ).count()


def trabajador_tiene_contrato_anual(trabajador):
    return obtener_contratos_validos_trabajador(trabajador).filter(
        tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO
    ).exists()


def obtener_ultimo_contrato_trabajador(trabajador):
    return obtener_contratos_validos_trabajador(trabajador).order_by(
        '-fecha_fin',
        '-fecha_generacion',
        '-id'
    ).first()


def calcular_fechas_contrato(trabajador, tipo_contrato):
    ultimo_contrato = obtener_ultimo_contrato_trabajador(trabajador)

    if ultimo_contrato and ultimo_contrato.fecha_fin:
        fecha_inicio = ultimo_contrato.fecha_fin + timedelta(days=1)
    else:
        fecha_inicio = trabajador.fecha_ingreso

    if not fecha_inicio:
        raise ValidationError(
            'El trabajador no tiene fecha de ingreso registrada.'
        )

    if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
        fecha_fin = fecha_inicio + timedelta(days=29)

    elif tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
        fecha_fin = fecha_inicio + relativedelta(years=1) - timedelta(days=1)

    else:
        raise ValidationError('Tipo de contrato no válido.')

    return fecha_inicio, fecha_fin


def validar_flujo_contrato(trabajador, tipo_contrato):
    total_pruebas = obtener_total_pruebas_trabajador(trabajador)
    tiene_anual = trabajador_tiene_contrato_anual(trabajador)

    if tiene_anual:
        raise ValidationError(
            'Este trabajador ya tiene contrato anual registrado. No se puede generar otro contrato dentro del flujo inicial.'
        )

    if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
        if total_pruebas >= 3:
            raise ValidationError(
                'Este trabajador ya tiene los 3 contratos de prueba de 30 días. El siguiente contrato debe ser anual.'
            )

    if tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
        if total_pruebas < 3:
            raise ValidationError(
                f'No se puede generar el contrato anual. Primero deben existir los 3 contratos de prueba de 30 días. Actualmente tiene {total_pruebas}/3.'
            )


def preparar_contrato_flujo(contrato):
    trabajador = contrato.trabajador
    tipo_contrato = contrato.tipo_contrato

    validar_flujo_contrato(trabajador, tipo_contrato)

    total_pruebas = obtener_total_pruebas_trabajador(trabajador)

    if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
        contrato.numero_prueba = total_pruebas + 1

    elif tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
        contrato.numero_prueba = None

    fecha_inicio, fecha_fin = calcular_fechas_contrato(
        trabajador=trabajador,
        tipo_contrato=tipo_contrato
    )

    contrato.fecha_inicio = fecha_inicio
    contrato.fecha_fin = fecha_fin
    asignar_salario_contractual(contrato)

    return contrato
