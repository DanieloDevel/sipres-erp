"""Coherencia entre unidades físicas longitudinales y saldos agregados.

Las cantidades de ``ExistenciaAlmacen`` son una proyección de las unidades
físicas cuando el control longitudinal está activo. Ningún flujo convencional
debe escribir esa proyección directamente.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Q, Sum

from ..models import ExistenciaAlmacen, ProductoAlmacen, UnidadLongitudinalAlmacen


CERO = Decimal("0.000")
ESTADOS_EN_ALMACEN = {
    UnidadLongitudinalAlmacen.EstadoOperativo.DISPONIBLE,
    UnidadLongitudinalAlmacen.EstadoOperativo.RESERVADO,
    UnidadLongitudinalAlmacen.EstadoOperativo.CUARENTENA,
}
ESTADOS_INMOVILIZADOS = {
    UnidadLongitudinalAlmacen.EstadoOperativo.RESERVADO,
    UnidadLongitudinalAlmacen.EstadoOperativo.CUARENTENA,
}


def validar_escritura_convencional(producto, *, operacion="esta operación"):
    """Rechaza cualquier escritor convencional sobre un producto activado."""
    if producto.control_longitudinal:
        raise ValidationError(
            f"{operacion} no aplica a un producto con control longitudinal activo. "
            "Utiliza las operaciones por unidad física."
        )


def sincronizar_existencias_longitudinales(producto_id):
    """Reconstruye la proyección agregada a partir de las unidades bloqueadas.

    La unidad reservada se inmoviliza completa. Una unidad entregada o agotada
    no forma parte del saldo físico en Almacén. La función debe invocarse dentro
    de una transacción atómica que ya haya bloqueado el producto o las unidades.
    """
    producto = ProductoAlmacen.objects.select_for_update().get(pk=producto_id)
    if not producto.control_longitudinal:
        raise ValidationError(
            "La sincronización agregada solo está disponible con control longitudinal activo."
        )

    existencias = {
        item.pk: item
        for item in ExistenciaAlmacen.objects.select_for_update()
        .filter(producto=producto)
        .order_by("pk")
    }
    resumen = {
        row["existencia_id"]: row
        for row in UnidadLongitudinalAlmacen.objects.select_for_update()
        .filter(existencia__producto=producto, existencia__isnull=False)
        .values("existencia_id")
        .annotate(
            total=Sum(
                "metraje_actual",
                filter=Q(estado_operativo__in=ESTADOS_EN_ALMACEN),
            ),
            inmovilizado=Sum(
                "metraje_actual",
                filter=Q(estado_operativo__in=ESTADOS_INMOVILIZADOS),
            ),
        )
    }
    for existencia in existencias.values():
        valores = resumen.get(existencia.pk, {})
        existencia.cantidad_total = valores.get("total") or CERO
        existencia.cantidad_reservada = valores.get("inmovilizado") or CERO
        existencia._sincronizacion_longitudinal_autorizada = True
        try:
            existencia.save(
                update_fields=[
                    "cantidad_total",
                    "cantidad_reservada",
                    "cantidad_disponible",
                    "actualizado_en",
                ]
            )
        finally:
            existencia._sincronizacion_longitudinal_autorizada = False
    return existencias
