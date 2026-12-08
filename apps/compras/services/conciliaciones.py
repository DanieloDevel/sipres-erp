"""INC 5B: conciliación física de compras sin modificar inventario."""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.almacen.models import ContenidoReabastecimientoPaquete, PaqueteAlmacen
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    ConciliacionContenidoCompra,
    PartidaRecepcionCompra,
)


@transaction.atomic
def conciliar_contenido_compra(*, partida_recepcion_id, contenido_id, usuario):
    """Relaciona un contenido físico con una partida aceptada de Compras."""

    if not usuario_tiene_permiso(usuario, "ALMACEN", "preparar_material"):
        raise PermissionDenied

    # Serializa las conciliaciones del paquete, incluso cuando utilizan
    # contenidos diferentes.
    contenido_base = ContenidoReabastecimientoPaquete.objects.get(pk=contenido_id)
    paquete = PaqueteAlmacen.objects.select_for_update().get(
        pk=contenido_base.paquete_id
    )

    if not (paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO
            or (paquete.orden_compra_esperada_id and paquete.clasificacion in {
                PaqueteAlmacen.Clasificacion.SERVICIO, PaqueteAlmacen.Clasificacion.MIXTO,
            })):
        raise ValidationError("El paquete no corresponde a material identificable de Compras.")

    if paquete.estado in {
        PaqueteAlmacen.Estado.CANCELADO,
        PaqueteAlmacen.Estado.INGRESADO_INVENTARIO,
        PaqueteAlmacen.Estado.ENTREGADO,
    }:
        raise ValidationError("El paquete no admite nuevas conciliaciones.")

    contenido = ContenidoReabastecimientoPaquete.objects.select_for_update().get(
        pk=contenido_id,
        paquete=paquete,
    )

    if contenido.ingresado:
        raise ValidationError("El contenido ya fue ingresado al inventario.")

    if ConciliacionContenidoCompra.objects.select_for_update().filter(
        contenido_id=contenido.pk
    ).exists():
        raise ValidationError("Este contenido ya fue conciliado.")

    partida = (
        PartidaRecepcionCompra.objects.select_related(
            "recepcion__paquete",
            "partida_envio__partida_orden",
        )
        .get(pk=partida_recepcion_id)
    )

    if partida.recepcion.paquete_id != paquete.pk:
        raise ValidationError(
            "La partida de recepción no corresponde al paquete."
        )

    producto_comprado_id = partida.partida_envio.partida_orden.producto_id

    if not producto_comprado_id:
        raise ValidationError(
            "La partida de Compras no tiene producto identificado."
        )

    if producto_comprado_id != contenido.producto_id:
        raise ValidationError(
            "El producto físico no coincide con el producto comprado."
        )

    if contenido.cantidad <= Decimal("0"):
        raise ValidationError("La cantidad debe ser mayor que cero.")

    if contenido.ubicacion_destino.almacen_id != paquete.almacen_receptor_id:
        raise ValidationError(
            "La ubicación destino no pertenece al almacén receptor."
        )

    acumulado = sum(
        ConciliacionContenidoCompra.objects.select_for_update()
        .filter(partida_recepcion_id=partida.pk)
        .values_list("cantidad_conciliada", flat=True),
        Decimal("0"),
    )

    if acumulado + contenido.cantidad > partida.cantidad_aceptada:
        raise ValidationError(
            "La cantidad conciliada supera la cantidad aceptada."
        )

    return ConciliacionContenidoCompra.objects.create(
        partida_recepcion=partida,
        contenido=contenido,
        cantidad_conciliada=contenido.cantidad,
        ubicacion_destino_conciliada_id=contenido.ubicacion_destino_id,
        conciliada_por=usuario,
    )
