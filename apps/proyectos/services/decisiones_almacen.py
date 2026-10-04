from apps.almacen.models import ValidacionRequisicionAlmacen
from apps.ventas.models import RequisicionMaterialVenta


def obtener_decisiones_proyectos_permitidas(validacion):
    """
    Devuelve únicamente las decisiones que tienen sentido
    según el resultado reportado por Almacén.
    """

    D = ValidacionRequisicionAlmacen.DecisionProyectos
    E = ValidacionRequisicionAlmacen.EstadoValidacion

    if validacion.estado == E.DISPONIBLE_EXACTO:

        return [
            D.USAR_EXISTENCIA,
            D.COMPRAR_TODO,
        ]

    if validacion.estado == E.DISPONIBLE_PARCIAL:

        return [
            D.USAR_PARCIAL_Y_COMPRAR,
            D.COMPRAR_TODO,
            D.CONTINUAR_CON_DISPONIBLE,
            D.CONTINUAR_SIN_MATERIAL,
        ]

    if validacion.estado == E.ALTERNATIVA_PROPUESTA:

        return [
            D.ACEPTAR_ALTERNATIVA,
            D.COMPRAR_SOLICITADO,
            D.CONTINUAR_SIN_MATERIAL,
        ]

    if validacion.estado in [
        E.NO_DISPONIBLE,
        E.NO_REGISTRADO,
        E.ENVIAR_A_COMPRAS,
    ]:

        return [
            D.COMPRAR_SOLICITADO,
            D.CONTINUAR_SIN_MATERIAL,
        ]

    return []


def normalizar_decision_proyectos_anterior(validacion, decision):
    """
    Convierte decisiones antiguas al nuevo esquema operacional.
    Esto permite conservar compatibilidad con registros y formularios
    anteriores mientras terminamos el rediseño.
    """

    D = ValidacionRequisicionAlmacen.DecisionProyectos
    E = ValidacionRequisicionAlmacen.EstadoValidacion

    if decision == D.SIN_ACCION:

        if validacion.estado == E.DISPONIBLE_EXACTO:
            return D.USAR_EXISTENCIA

        if validacion.cantidad_cubierta > 0:
            return D.CONTINUAR_CON_DISPONIBLE

        return D.CONTINUAR_SIN_MATERIAL

    if decision == D.RECHAZAR_ALTERNATIVA:

        return D.COMPRAR_SOLICITADO

    if decision == D.ENVIAR_A_COMPRAS:

        if validacion.estado == E.DISPONIBLE_PARCIAL:
            return D.USAR_PARCIAL_Y_COMPRAR

        return D.COMPRAR_SOLICITADO

    if decision == D.CONTINUAR:

        if validacion.cantidad_cubierta > 0:
            return D.CONTINUAR_CON_DISPONIBLE

        return D.CONTINUAR_SIN_MATERIAL

    return decision


def actualizar_estado_requisicion_por_decisiones_proyectos(requisicion):

    validaciones = list(
        ValidacionRequisicionAlmacen.objects.filter(
            requisicion=requisicion,
            detalle_requisicion__activo=True,
        )
    )

    if not validaciones:
        return False

    D = ValidacionRequisicionAlmacen.DecisionProyectos
    E = ValidacionRequisicionAlmacen.EstadoValidacion

    # ============================================================
    # REVISAR SI TODAVÍA HAY DECISIONES PENDIENTES
    # ============================================================

    pendientes = []

    for validacion in validaciones:

        # Una existencia exacta puede considerarse resuelta
        # automáticamente si Proyectos todavía no eligió otra acción.
        if (
            validacion.estado == E.DISPONIBLE_EXACTO
            and validacion.decision_proyectos == D.PENDIENTE
        ):
            continue

        if validacion.decision_proyectos == D.PENDIENTE:
            pendientes.append(validacion)

    # ============================================================
    # TODAVÍA FALTA QUE PROYECTOS DECIDA
    # ============================================================

    if pendientes:

        tiene_alternativas_pendientes = any(
            validacion.estado == E.ALTERNATIVA_PROPUESTA for validacion in pendientes
        )

        if tiene_alternativas_pendientes:

            requisicion.estado = (
                RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES
            )

        else:

            requisicion.estado = (
                RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN
            )

        revision_completa = False

    # ============================================================
    # TODAS LAS INCIDENCIAS YA FUERON RESUELTAS
    # ============================================================

    else:

        decisiones_compra = {
            D.USAR_PARCIAL_Y_COMPRAR,
            D.COMPRAR_TODO,
            D.COMPRAR_SOLICITADO,
            # Compatibilidad histórica
            D.ENVIAR_A_COMPRAS,
            D.RECHAZAR_ALTERNATIVA,
        }

        requiere_compra = any(
            validacion.decision_proyectos in decisiones_compra
            for validacion in validaciones
        )

        if requiere_compra:

            requisicion.estado = (
                RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS
            )

        else:

            requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.COMPLETA

        revision_completa = True

    requisicion.save(
        update_fields=[
            "estado",
            "actualizado_en",
        ]
    )

    return revision_completa
