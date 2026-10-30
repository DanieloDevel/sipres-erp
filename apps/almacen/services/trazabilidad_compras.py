"""Consultas de solo lectura para la cadena Compras -> entrega de servicio."""

from decimal import Decimal

from apps.compras.models import IngresoProtegidoDestinoCompra

from .devoluciones import cantidad_disponible_devolucion_detalle


CERO = Decimal("0.00")


def trazabilidad_compras_preparacion(preparacion):
    """Devuelve las asignaciones compradas que terminaron en esta preparación.

    La relación canónica sigue siendo la reserva estándar de Almacén. Esta
    consulta únicamente recorre las relaciones protegidas creadas en INC 5C.2;
    no crea estados paralelos ni modifica inventario.
    """

    trazas = list(
        IngresoProtegidoDestinoCompra.objects.select_related(
            "asignacion__destino",
            "asignacion__conciliacion__contenido__paquete",
            "asignacion__conciliacion__partida_recepcion__recepcion",
            "asignacion__conciliacion__partida_recepcion__partida_envio__partida_orden__orden",
            "entrada_inventario__existencia__producto__unidad",
            "entrada_inventario__existencia__ubicacion",
            "reserva__detalle_preparacion",
            "reserva__detalle_vale_salida__vale",
        )
        .filter(reserva__detalle_preparacion__preparacion=preparacion)
        .order_by("reserva__detalle_preparacion_id", "pk")
    )

    for traza in trazas:
        reserva = traza.reserva
        detalle_vale = getattr(reserva, "detalle_vale_salida", None)
        vale = detalle_vale.vale if detalle_vale else None
        traza.vale_salida = vale
        traza.cantidad_pendiente_devolucion = CERO

        if detalle_vale and vale and vale.estado in {
            vale.Estado.ENTREGADO,
            vale.Estado.VISITA_TERMINADA,
        }:
            traza.cantidad_pendiente_devolucion = (
                cantidad_disponible_devolucion_detalle(detalle_vale)
            )

        if reserva.estado == reserva.Estado.CONSUMIDA:
            traza.estado_operativo = "ENTREGADO"
            traza.estado_operativo_etiqueta = "Entregado"
        elif reserva.estado == reserva.Estado.LIBERADA:
            traza.estado_operativo = "LIBERADO"
            traza.estado_operativo_etiqueta = "Reserva liberada"
        elif vale:
            traza.estado_operativo = "VALE_GENERADO"
            traza.estado_operativo_etiqueta = "Pendiente de entrega"
        else:
            traza.estado_operativo = "RESERVADO"
            traza.estado_operativo_etiqueta = "Reservado para el servicio"

    return trazas
