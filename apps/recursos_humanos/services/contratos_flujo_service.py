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


ESTADOS_SECUENCIA_COMPLETADOS = {
    ContratoTrabajador.EstadoContrato.GENERADO,
    ContratoTrabajador.EstadoContrato.DESCARGADO,
    ContratoTrabajador.EstadoContrato.FIRMADO,
    ContratoTrabajador.EstadoContrato.ARCHIVADO,
}


def obtener_contratos_identidad_empresa(trabajador, *, excluir_contrato_id=None):
    """Contratos no cancelados de la identidad laboral para el patrón actual."""
    if not trabajador or not trabajador.pk or not trabajador.empresa_id:
        return ContratoTrabajador.objects.none()
    ingresos_ids = [
        ingreso.pk
        for ingreso in obtener_ingresos_anteriores(trabajador)
        if ingreso.empresa_id == trabajador.empresa_id
    ]
    contratos = ContratoTrabajador.objects.filter(
        trabajador_id__in=ingresos_ids,
    ).exclude(estado=ContratoTrabajador.EstadoContrato.CANCELADO)
    if excluir_contrato_id:
        contratos = contratos.exclude(pk=excluir_contrato_id)
    return contratos


def _es_prueba_secuencia(contrato):
    return bool(
        contrato.numero_prueba in (1, 2, 3)
        and (
            contrato.tipo_contrato
            == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
            or contrato.tipo_regimen_inicial
            == ContratoTrabajador.TipoRegimenInicial.PRUEBA
        )
    )


def _es_anual_secuencia(contrato):
    if contrato.tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
        return True
    return bool(
        not contrato.tipo_contrato
        and contrato.tipo_relacion
        == ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO
        and contrato.tipo_regimen_inicial
        == ContratoTrabajador.TipoRegimenInicial.NINGUNO
        and contrato.fecha_inicio
        and contrato.fecha_fin
        and contrato.fecha_fin
        == contrato.fecha_inicio + relativedelta(years=1) - timedelta(days=1)
    )


def contrato_pertenece_secuencia_inicial(contrato):
    if _es_prueba_secuencia(contrato):
        return True
    if not _es_anual_secuencia(contrato) or not contrato.trabajador_id:
        return False
    numeros = set(
        obtener_contratos_identidad_empresa(
            contrato.trabajador, excluir_contrato_id=contrato.pk
        ).filter(numero_prueba__in=(1, 2, 3)).values_list("numero_prueba", flat=True)
    )
    return {1, 2, 3}.issubset(numeros)


def obtener_siguiente_numero_prueba(
    trabajador, *, excluir_contrato_id=None, exigir_predecesores_completados=False
):
    """Devuelve 1, 2, 3 o ``None`` para la secuencia inicial de la empresa."""
    contratos = list(
        obtener_contratos_identidad_empresa(
            trabajador, excluir_contrato_id=excluir_contrato_id
        ).order_by("fecha_inicio", "fecha_generacion", "pk")
    )
    pruebas = {contrato.numero_prueba: contrato for contrato in contratos if _es_prueba_secuencia(contrato)}
    if {1, 2, 3}.issubset(pruebas) and any(
        _es_anual_secuencia(contrato) for contrato in contratos
    ):
        return None
    numeros = set(pruebas)
    if 2 in numeros and 1 not in numeros:
        raise ValidationError("La secuencia contractual registrada está incompleta.")
    if 3 in numeros and not {1, 2}.issubset(numeros):
        raise ValidationError("La secuencia contractual registrada está incompleta.")

    siguiente = next((numero for numero in (1, 2, 3) if numero not in numeros), None)
    if exigir_predecesores_completados and siguiente and siguiente > 1:
        anterior = pruebas[siguiente - 1]
        if anterior.estado not in ESTADOS_SECUENCIA_COMPLETADOS:
            raise ValidationError("El contrato anterior debe generarse antes de continuar.")
    return siguiente


def obtener_etapa_contractual_siguiente(trabajador, *, excluir_contrato_id=None):
    """Resuelve la única etapa que puede capturarse para persona y empresa."""
    contratos = list(
        obtener_contratos_identidad_empresa(
            trabajador, excluir_contrato_id=excluir_contrato_id
        ).order_by("fecha_inicio", "fecha_generacion", "pk")
    )
    pruebas = [contrato for contrato in contratos if _es_prueba_secuencia(contrato)]
    numeros_prueba = {contrato.numero_prueba for contrato in pruebas}
    anuales = [
        contrato
        for contrato in contratos
        if {1, 2, 3}.issubset(numeros_prueba) and _es_anual_secuencia(contrato)
    ]

    numero = obtener_siguiente_numero_prueba(
        trabajador,
        excluir_contrato_id=excluir_contrato_id,
        exigir_predecesores_completados=True,
    )
    if numero:
        anterior = next(
            (contrato for contrato in pruebas if contrato.numero_prueba == numero - 1),
            None,
        )
        return {
            "codigo": f"PRUEBA_{numero}",
            "nombre": f"Prueba {numero} de 3 · 30 días",
            "numero_prueba": numero,
            "fecha_inicio_obligatoria": numero > 1,
            "fecha_inicio_sugerida": (
                anterior.fecha_fin + timedelta(days=1)
                if anterior and anterior.fecha_fin
                else trabajador.fecha_ingreso
            ),
        }

    prueba_tres = next(
        (contrato for contrato in pruebas if contrato.numero_prueba == 3), None
    )
    if not prueba_tres or prueba_tres.estado not in ESTADOS_SECUENCIA_COMPLETADOS:
        raise ValidationError("El tercer contrato de prueba debe generarse antes de continuar.")
    anterior = max(
        anuales or [prueba_tres],
        key=lambda contrato: (contrato.fecha_fin or contrato.fecha_inicio, contrato.pk),
    )
    if anuales and anterior.estado not in ESTADOS_SECUENCIA_COMPLETADOS:
        raise ValidationError("El contrato anual anterior debe generarse antes de continuar.")
    es_renovacion = bool(anuales)
    return {
        "codigo": "RENOVACION_ANUAL" if es_renovacion else "ANUAL",
        "nombre": "Renovación anual" if es_renovacion else "Contrato anual",
        "numero_prueba": None,
        "fecha_inicio_obligatoria": True,
        "fecha_inicio_sugerida": (
            anterior.fecha_fin + timedelta(days=1) if anterior.fecha_fin else None
        ),
    }


def validar_borrador_secuencia(
    trabajador,
    *,
    tipo_relacion,
    tipo_regimen_inicial,
    dias_regimen_inicial,
    fecha_inicio,
    fecha_fin,
    excluir_contrato_id=None,
):
    etapa = obtener_etapa_contractual_siguiente(
        trabajador, excluir_contrato_id=excluir_contrato_id
    )
    es_prueba = etapa["codigo"].startswith("PRUEBA_")
    regimen_esperado = (
        ContratoTrabajador.TipoRegimenInicial.PRUEBA
        if es_prueba
        else ContratoTrabajador.TipoRegimenInicial.NINGUNO
    )
    if (
        tipo_relacion != ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO
        or tipo_regimen_inicial != regimen_esperado
        or (es_prueba and dias_regimen_inicial != 30)
    ):
        raise ValidationError("La configuración no corresponde con la etapa contractual siguiente.")

    if not fecha_inicio or not fecha_fin:
        raise ValidationError("Captura la vigencia completa del contrato.")
    inicio_esperado = etapa.get("fecha_inicio_sugerida")
    if etapa.get("fecha_inicio_obligatoria") and inicio_esperado and fecha_inicio != inicio_esperado:
        raise ValidationError("La fecha inicial debe continuar la vigencia contractual anterior.")
    fin_esperado = (
        fecha_inicio + timedelta(days=29)
        if es_prueba
        else fecha_inicio + relativedelta(years=1) - timedelta(days=1)
    )
    if fecha_fin != fin_esperado:
        raise ValidationError("La vigencia capturada no corresponde con la etapa contractual.")
    return etapa


def validar_periodo_prueba_disponible(trabajador, *, excluir_contrato_id=None):
    numero = obtener_siguiente_numero_prueba(
        trabajador,
        excluir_contrato_id=excluir_contrato_id,
        exigir_predecesores_completados=True,
    )
    if numero is None:
        raise ValidationError(
            'La secuencia de contratos de prueba ya está completa.'
        )
    return numero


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
    elif tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
        etapa = obtener_etapa_contractual_siguiente(trabajador)
        if etapa["codigo"] != "ANUAL":
            raise ValidationError(
                'El contrato anual requiere completar previamente las tres pruebas.'
            )


def preparar_contrato_flujo(contrato):
    trabajador = contrato.trabajador
    tipo_contrato = contrato.tipo_contrato

    validar_flujo_contrato(trabajador, tipo_contrato)

    if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
        contrato.numero_prueba = validar_periodo_prueba_disponible(trabajador)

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
