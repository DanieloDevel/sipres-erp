from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import (
    EntregaInternaAlmacen,
    EntregaInternaAlmacenDetalle,
    EvidenciaEntregaInternaAlmacen,
    ExistenciaAlmacen,
    HistorialEntregaInternaAlmacen,
)
from .paqueteria import validar_evidencia_paquete
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario


class ErrorEntregaInterna(ValueError):
    pass


@transaction.atomic
def registrar_entrega_interna(*, trabajador, vale_autorizado, evidencia, observaciones, partidas, usuario):
    if not vale_autorizado:
        raise ErrorEntregaInterna("No puede entregarse material sin el vale físico autorizado.")
    try:
        validar_evidencia_paquete(evidencia)
    except ValueError as exc:
        raise ErrorEntregaInterna(str(exc)) from exc
    if not trabajador.activo or not trabajador.empresa_id or trabajador.empresa.nombre_comercial.strip().upper() != "GDS":
        raise ErrorEntregaInterna("El solicitante debe ser un trabajador activo de GDS.")
    partidas = [item for item in partidas if item and item.get("existencia") and not item.get("DELETE")]
    if not partidas:
        raise ErrorEntregaInterna("Registra al menos un material para entregar.")

    ids = [item["existencia"].pk for item in partidas]
    existencias = {
        item.pk: item for item in ExistenciaAlmacen.objects.select_for_update()
        .select_related("producto__unidad", "ubicacion__almacen")
        .filter(pk__in=ids)
    }
    acumulados = {}
    for item in partidas:
        existencia = existencias.get(item["existencia"].pk)
        cantidad = item["cantidad"]
        if not existencia or not existencia.es_operativa or existencia.ubicacion.almacen.empresa != "GDS":
            raise ErrorEntregaInterna("Una existencia seleccionada no es operativa para GDS.")
        if existencia.producto.es_longitudinal:
            raise ErrorEntregaInterna(
                "La salida interna convencional no aplica a un producto "
                "longitudinal."
            )
        acumulados[existencia.pk] = acumulados.get(existencia.pk, Decimal("0")) + cantidad
        if item.get("requiere_devolucion"):
            if not (item.get("material_devuelto") or "").strip() or (item.get("cantidad_devuelta") or 0) <= 0:
                raise ErrorEntregaInterna("Documenta el material anterior recibido y su cantidad.")
    for existencia_id, cantidad in acumulados.items():
        if cantidad <= 0 or cantidad > existencias[existencia_id].cantidad_disponible:
            raise ErrorEntregaInterna(
                f"La cantidad solicitada de {existencias[existencia_id].producto.nombre} supera la disponible."
            )

    entrega = EntregaInternaAlmacen.objects.create(
        trabajador=trabajador, vale_fisico_autorizado=True, almacenista=usuario,
        fecha_entrega=timezone.now(), observaciones=(observaciones or "").strip(),
    )
    for item in partidas:
        existencia = existencias[item["existencia"].pk]
        cantidad = item["cantidad"]
        existencia.cantidad_total -= cantidad
        existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
        producto = existencia.producto
        producto.fecha_ultimo_movimiento = timezone.now()
        producto.save(update_fields=["fecha_ultimo_movimiento", "actualizado_en"])
        EntregaInternaAlmacenDetalle.objects.create(
            entrega=entrega, existencia_origen=existencia, producto=producto,
            cantidad_entregada=cantidad,
            requiere_devolucion=bool(item.get("requiere_devolucion")),
            material_devuelto=(item.get("material_devuelto") or "").strip(),
            cantidad_devuelta=item.get("cantidad_devuelta") or Decimal("0"),
            producto_nombre=producto.nombre, producto_codigo=producto.codigo or "",
            unidad=str(producto.unidad), ubicacion_origen=existencia.ubicacion.etiqueta_completa,
        )
    EvidenciaEntregaInternaAlmacen.objects.create(
        entrega=entrega, archivo=evidencia, cargada_por=usuario,
    )
    HistorialEntregaInternaAlmacen.objects.create(
        entrega=entrega, accion="ENTREGA_REGISTRADA",
        detalle=f"{len(partidas)} partida(s) entregadas con vale físico autorizado.",
        usuario=usuario,
    )
    registrar_evento_inventario(
        accion="ENTREGA_INTERNA_REGISTRADA",
        descripcion="Se registró una entrega interna de materiales.",
        entidad_tipo="EntregaInternaAlmacen", entidad_id=entrega.pk,
        entidad_etiqueta=f"Entrega interna {entrega.pk}", actor=usuario,
        referencias={"entrega_id": entrega.pk},
        metadatos={"total_partidas": len(partidas), "trabajador_id": trabajador.pk},
        clave_deduplicacion=f"almacen:entrega-interna:{entrega.pk}",
    )
    return entrega
