"""INC 5C.1: asignación trazable de contenidos conciliados a destinos autorizados."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    AsignacionDestinoContenidoCompra,
    ConciliacionContenidoCompra,
    DestinoSolicitudCompra,
)


MAX_CANTIDAD = Decimal("9999999999.99")
CENTESIMA = Decimal("0.01")


def _cantidad(valor):
    try:
        cantidad = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError("Indica una cantidad válida.") from exc

    if not cantidad.is_finite():
        raise ValidationError("La cantidad debe ser un número finito.")
    if cantidad <= 0:
        raise ValidationError("La cantidad debe ser mayor que cero.")
    if cantidad > MAX_CANTIDAD:
        raise ValidationError(
            "La cantidad excede el máximo permitido."
        )
    try:
        cantidad_cuantizada = cantidad.quantize(CENTESIMA)
    except InvalidOperation as exc:
        raise ValidationError("La cantidad está fuera del rango permitido.") from exc
    if cantidad != cantidad_cuantizada:
        raise ValidationError(
            "La cantidad debe tener como máximo dos decimales."
        )
    return cantidad_cuantizada


def _destino_snapshot(partida_orden, destino):
    coincidencias = []
    for item in partida_orden.destino_snapshot or []:
        if not isinstance(item, dict) or item.get("tipo") != destino.tipo:
            continue
        if destino.tipo == DestinoSolicitudCompra.Tipo.SERVICIO:
            coincide = (
                item.get("detalle_requisicion_id") == destino.detalle_requisicion_id
                and item.get("almacen_id") is None
            )
        else:
            coincide = (
                item.get("almacen_id") == destino.almacen_destino_id
                and item.get("detalle_requisicion_id") is None
            )
        if coincide:
            coincidencias.append(item)

    if len(coincidencias) != 1:
        raise ValidationError(
            "El destino no está identificado de forma inequívoca en la orden autorizada."
        )

    try:
        cantidad_snapshot = Decimal(str(coincidencias[0]["cantidad"]))
    except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
        raise ValidationError(
            "La cantidad autorizada del destino no es válida."
        ) from exc

    if partida_orden.orden.adjudicacion_id:
        # ALCANCE_V1 permite comprar menos que lo solicitado. El cupo de la
        # orden puede ser menor, pero el destino ORIGINAL no debe cambiar.
        try:
            original_snapshot = Decimal(str(coincidencias[0]["cantidad_origen"]))
        except (InvalidOperation, KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Falta la cantidad original del destino adjudicado.") from exc
        if (
            original_snapshot != destino.cantidad_asignada
            or cantidad_snapshot <= 0
            or cantidad_snapshot > original_snapshot
        ):
            raise ValidationError(
                "El destino original cambió o la orden excede la cantidad permitida."
            )
    elif cantidad_snapshot != destino.cantidad_asignada:
        raise ValidationError(
            "El destino cambió después de generarse la orden de compra."
        )
    return cantidad_snapshot


def _resolver_reintento(*, clave_idempotencia, conciliacion_id, destino_id, cantidad):
    # ``select_for_update`` fuerza una lectura actual en InnoDB, incluso bajo
    # REPEATABLE READ, y evita depender del snapshot consistente previo.
    existente = (
        AsignacionDestinoContenidoCompra.objects.select_for_update()
        .filter(clave_idempotencia=clave_idempotencia)
        .first()
    )
    if not existente:
        return None
    if (
        existente.conciliacion_id != conciliacion_id
        or existente.destino_id != destino_id
        or existente.cantidad_asignada != cantidad
    ):
        raise ValidationError(
            "La clave de reintento pertenece a otra asignación de destino."
        )
    return existente


@transaction.atomic
def asignar_contenido_a_destino(
    *, conciliacion_id, destino_id, cantidad, usuario, clave_idempotencia
):
    """Asigna parte de una conciliación sin crear reservas ni modificar stock."""

    if not usuario_tiene_permiso(usuario, "ALMACEN", "preparar_material"):
        raise PermissionDenied
    if not clave_idempotencia:
        raise ValidationError("Falta la clave de reintento de la operación.")

    cantidad = _cantidad(cantidad)
    # Orden estable de bloqueo: conciliación, destino y finalmente asignaciones.
    conciliacion = (
        ConciliacionContenidoCompra.objects.select_for_update()
        .select_related(
            "contenido",
            "partida_recepcion__partida_envio__partida_orden__partida_solicitud",
        )
        .get(pk=conciliacion_id)
    )
    destino = (
        DestinoSolicitudCompra.objects.select_for_update()
        .select_related("partida")
        .get(pk=destino_id)
    )

    existente = _resolver_reintento(
        clave_idempotencia=clave_idempotencia,
        conciliacion_id=conciliacion.pk,
        destino_id=destino.pk,
        cantidad=cantidad,
    )
    if existente:
        return existente, False

    if conciliacion.contenido.ingresado:
        raise ValidationError(
            "No se puede asignar un contenido que ya ingresó al inventario."
        )

    partida_orden = conciliacion.partida_recepcion.partida_envio.partida_orden
    if destino.partida_id != partida_orden.partida_solicitud_id:
        raise ValidationError(
            "El destino no pertenece a la partida que originó esta compra."
        )

    cantidad_autorizada = _destino_snapshot(partida_orden, destino)

    asignaciones_conciliacion = list(
        AsignacionDestinoContenidoCompra.objects.select_for_update()
        .filter(conciliacion=conciliacion)
        .order_by("pk")
        .values_list("cantidad_asignada", flat=True)
    )
    asignado_conciliacion = sum(asignaciones_conciliacion, Decimal("0"))
    if asignado_conciliacion + cantidad > conciliacion.cantidad_conciliada:
        raise ValidationError(
            "La asignación supera la cantidad conciliada del contenido."
        )

    asignaciones_destino = list(
        AsignacionDestinoContenidoCompra.objects.select_for_update()
        .filter(destino=destino)
        .order_by("pk")
        .values_list("cantidad_asignada", flat=True)
    )
    asignado_destino = sum(asignaciones_destino, Decimal("0"))
    if asignado_destino + cantidad > cantidad_autorizada:
        raise ValidationError(
            "Las asignaciones acumuladas superan la cantidad autorizada del destino."
        )

    try:
        # El savepoint permite resolver limpiamente una colisión excepcional
        # de la clave idempotente sin dejar inutilizable la transacción externa.
        with transaction.atomic():
            asignacion = AsignacionDestinoContenidoCompra.objects.create(
                clave_idempotencia=clave_idempotencia,
                conciliacion=conciliacion,
                destino=destino,
                cantidad_asignada=cantidad,
                asignada_por=usuario,
            )
    except IntegrityError:
        existente = _resolver_reintento(
            clave_idempotencia=clave_idempotencia,
            conciliacion_id=conciliacion.pk,
            destino_id=destino.pk,
            cantidad=cantidad,
        )
        if existente:
            return existente, False
        raise
    return asignacion, True
