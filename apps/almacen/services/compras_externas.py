from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    CompraExternaServicio,
    ExistenciaAlmacen,
    PreparacionServicioAlmacen,
    ProductoAlmacen,
)
from apps.ventas.models import ExpedienteServicio


class ErrorCompraExterna(ValueError):
    pass


def _decimal(valor, etiqueta):
    try:
        numero = Decimal(str(valor))
    except (TypeError, ValueError, ArithmeticError):
        raise ErrorCompraExterna(f"{etiqueta} no es válida.")
    return numero


@transaction.atomic
def registrar_compra_externa_directa(
    preparacion_id, usuario, descripcion, unidad, cantidad, costo_unitario,
    motivo, comprobante, producto_id=None, proveedor=None,
):
    preparacion = PreparacionServicioAlmacen.objects.select_for_update().select_related(
        "requisicion__expediente"
    ).get(pk=preparacion_id)
    if preparacion.estado != PreparacionServicioAlmacen.Estado.ENTREGADA:
        raise ErrorCompraExterna("La visita debe estar en sitio.")
    if preparacion.requisicion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        raise ErrorCompraExterna("El servicio ya está cerrado.")
    cantidad = _decimal(cantidad, "La cantidad")
    costo = _decimal(costo_unitario, "El costo unitario")
    if cantidad <= 0 or costo < 0:
        raise ErrorCompraExterna("La cantidad debe ser mayor que cero y el costo no puede ser negativo.")
    if not (descripcion or "").strip() or not (unidad or "").strip() or not (motivo or "").strip():
        raise ErrorCompraExterna("Descripción, unidad y motivo son obligatorios.")
    if not comprobante:
        raise ErrorCompraExterna("Adjunta el ticket, factura o comprobante de compra.")
    if comprobante.size > 15 * 1024 * 1024:
        raise ErrorCompraExterna("El comprobante no puede superar 15 MB.")
    producto = ProductoAlmacen.objects.filter(pk=producto_id, activo=True).first() if producto_id else None
    return CompraExternaServicio.objects.create(
        preparacion=preparacion, producto=producto,
        descripcion=descripcion.strip(), unidad=unidad.strip(),
        cantidad_comprada=cantidad, costo_unitario=costo,
        proveedor=(proveedor or "").strip() or None,
        comprobante=comprobante, motivo_urgencia=motivo.strip(),
        registrada_por=usuario,
    )


@transaction.atomic
def conciliar_compra_externa(
    compra_id, usuario, cantidad_utilizada, cantidad_sobrante,
    cantidad_merma, observaciones=None, evidencia=None,
):
    compra = CompraExternaServicio.objects.select_for_update().select_related(
        "producto__ubicacion_predeterminada"
    ).get(pk=compra_id)
    if compra.estado != CompraExternaServicio.Estado.PENDIENTE_CONCILIACION:
        raise ErrorCompraExterna("La compra ya fue conciliada o cancelada.")
    utilizada = _decimal(cantidad_utilizada, "La cantidad utilizada")
    sobrante = _decimal(cantidad_sobrante, "La cantidad sobrante")
    merma = _decimal(cantidad_merma, "La merma")
    if min(utilizada, sobrante, merma) < 0:
        raise ErrorCompraExterna("Las cantidades no pueden ser negativas.")
    if utilizada + sobrante + merma != compra.cantidad_comprada:
        raise ErrorCompraExterna(
            "Utilizado + sobrante recibido + merma debe ser igual a la cantidad comprada."
        )
    if not evidencia:
        raise ErrorCompraExterna(
            "Adjunta una fotografía del sobrante recibido o una evidencia "
            "de que el material se utilizó completamente en sitio."
        )
    if evidencia.size > 15 * 1024 * 1024:
        raise ErrorCompraExterna("La evidencia no puede superar 15 MB.")
    if evidencia.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ErrorCompraExterna("La evidencia debe ser una imagen JPG, PNG o WEBP.")

    existencia = None
    if sobrante > 0:
        if not compra.producto_id:
            raise ErrorCompraExterna(
                "Relaciona un producto de Almacén para recibir físicamente el sobrante."
            )
        existencia = (
            ExistenciaAlmacen.objects.select_for_update()
            .filter(producto=compra.producto, activo=True)
            .order_by(
                "-ubicacion_id" if compra.producto.ubicacion_predeterminada_id else "pk"
            )
            .first()
        )
        if not existencia:
            raise ErrorCompraExterna(
                "El producto no tiene una existencia/ubicación activa para recibir el sobrante."
            )
        existencia.cantidad_total += sobrante
        existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])

    compra.cantidad_utilizada = utilizada
    compra.cantidad_sobrante_recibida = sobrante
    compra.cantidad_merma = merma
    compra.existencia_destino = existencia
    compra.observaciones_conciliacion = (observaciones or "").strip() or None
    compra.evidencia_conciliacion = evidencia
    compra.estado = CompraExternaServicio.Estado.CONCILIADA
    compra.conciliada_por = usuario
    compra.fecha_conciliacion = timezone.now()
    compra.save()
    return compra
