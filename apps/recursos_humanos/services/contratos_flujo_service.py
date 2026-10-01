from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError
from django.db.models import Q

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


def obtener_ingresos_anteriores(trabajador):
    """Devuelve el ingreso actual y su cadena histórica, sin seguir ciclos corruptos."""
    ingresos = []
    visitados = set()
    actual = trabajador
    while actual and actual.pk and actual.pk not in visitados:
        ingresos.append(actual)
        visitados.add(actual.pk)
        actual = actual.ingreso_anterior
    return ingresos


def trabajador_tiene_periodo_prueba_previo_misma_empresa(
    trabajador, *, excluir_contrato_id=None
):
    """Detecta evidencia contractual de prueba en la misma empresa/patrón.

    Se consideran contratos no cancelados del ingreso actual o sus reingresos
    anteriores. Los documentos cancelados no acreditan un periodo utilizado.
    """
    if not trabajador.empresa_id:
        return False
    ingresos_ids = [
        ingreso.pk
        for ingreso in obtener_ingresos_anteriores(trabajador)
        if ingreso.empresa_id == trabajador.empresa_id
    ]
    contratos = ContratoTrabajador.objects.filter(
        trabajador_id__in=ingresos_ids,
    ).exclude(
        estado=ContratoTrabajador.EstadoContrato.CANCELADO,
    )
    if excluir_contrato_id:
        contratos = contratos.exclude(pk=excluir_contrato_id)
    return contratos.filter(
        Q(tipo_contrato=ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS)
        | Q(tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA)
    ).exists()


def validar_periodo_prueba_disponible(trabajador, *, excluir_contrato_id=None):
    if trabajador_tiene_periodo_prueba_previo_misma_empresa(
        trabajador, excluir_contrato_id=excluir_contrato_id
    ):
        raise ValidationError(
            'Ya existe un antecedente que impide registrar esta configuración.'
        )


def validar_ausencia_traslape_contractual(
    trabajador, *, fecha_inicio, fecha_fin=None, excluir_contrato_id=None
):
    """Impide vigencias coincidentes dentro de la misma identidad y empresa.

    Los históricos sin fecha de inicio no se reinterpretan y, por tanto, no
    participan en esta validación. Una fecha final vacía representa una
    vigencia abierta.
    """
    if not trabajador or not fecha_inicio:
        return

    ingresos = obtener_ingresos_anteriores(trabajador)
    if trabajador.empresa_id:
        ingresos = [
            ingreso for ingreso in ingresos
            if ingreso.empresa_id == trabajador.empresa_id
        ]
    contratos = ContratoTrabajador.objects.filter(
        trabajador_id__in=[ingreso.pk for ingreso in ingresos],
        fecha_inicio__isnull=False,
    ).exclude(
        estado=ContratoTrabajador.EstadoContrato.CANCELADO,
    ).exclude(
        # Un registro legacy sin fecha final ni clasificación nueva no aporta
        # evidencia suficiente para inferir que su vigencia sigue abierta.
        tipo_relacion__isnull=True,
        fecha_fin__isnull=True,
    )
    if excluir_contrato_id:
        contratos = contratos.exclude(pk=excluir_contrato_id)

    # Dos intervalos inclusivos se traslapan cuando el existente comienza
    # antes de que termine el nuevo y no terminó antes de que este comience.
    if fecha_fin:
        contratos = contratos.filter(fecha_inicio__lte=fecha_fin)
    contratos = contratos.filter(Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=fecha_inicio))

    if contratos.exists():
        raise ValidationError(
            "Ya existe una vigencia contractual que coincide con estas fechas."
        )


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
    tiene_anual = trabajador_tiene_contrato_anual(trabajador)

    if tiene_anual:
        raise ValidationError(
            'Este trabajador ya tiene contrato anual registrado. No se puede generar otro contrato dentro del flujo inicial.'
        )

    if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
        validar_periodo_prueba_disponible(trabajador)


def preparar_contrato_flujo(contrato):
    trabajador = contrato.trabajador
    tipo_contrato = contrato.tipo_contrato

    validar_flujo_contrato(trabajador, tipo_contrato)

    if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
        # Se conserva el campo histórico, pero las nuevas operaciones ya no
        # generan una secuencia 1/3, 2/3, 3/3.
        contrato.numero_prueba = 1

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
