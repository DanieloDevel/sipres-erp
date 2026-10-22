from dataclasses import dataclass
from decimal import Decimal

from apps.almacen.models import (
    BajaAlmacenDetalle,
    CorreccionDevolucionAlmacen,
    CuarentenaAlmacen,
    DevolucionAlmacenDetalle,
    EntregaInternaAlmacenDetalle,
    IncidenciaDevolucionAlmacen,
    MovimientoInventarioAlmacen,
    ReservaMaterialAlmacen,
)


@dataclass
class EventoHistorialAlmacen:
    fecha: object
    tipo: str
    etiqueta: str
    producto_id: int | None
    producto: str
    cantidad: Decimal
    direccion: str
    vale: str
    requisicion: str
    ubicacion: str
    usuario: str
    detalle: str


def _nombre(usuario):
    if not usuario:
        return "Sistema"
    return usuario.get_full_name() or usuario.username


def construir_historial_almacen(limite=2000):
    eventos = []
    movimientos = MovimientoInventarioAlmacen.objects.select_related(
        "existencia__producto",
        "existencia__ubicacion",
        "registrado_por",
    ).order_by("-creado_en")[:limite]
    for item in movimientos:
        eventos.append(EventoHistorialAlmacen(
            item.creado_en,
            item.tipo,
            item.get_tipo_display(),
            item.existencia.producto_id,
            item.existencia.producto.nombre,
            item.cantidad,
            "ENTRADA",
            "",
            "",
            item.existencia.ubicacion.nombre,
            _nombre(item.registrado_por),
            item.motivo,
        ))
    entregas_internas = EntregaInternaAlmacenDetalle.objects.select_related(
        "entrega__almacenista", "entrega__trabajador", "producto",
    ).filter(entrega__estado="ENTREGADA").order_by("-creado_en")[:limite]
    for item in entregas_internas:
        eventos.append(EventoHistorialAlmacen(
            item.creado_en, "ENTREGA_INTERNA", "Entrega interna",
            item.producto_id, item.producto_nombre, item.cantidad_entregada,
            "SALIDA", item.entrega.folio, "", item.ubicacion_origen,
            _nombre(item.entrega.almacenista),
            f"Entrega a {item.entrega.trabajador.nombre_completo}",
        ))
    reservas = ReservaMaterialAlmacen.objects.select_related(
        "existencia__producto", "existencia__ubicacion", "reservada_por",
        "liberada_por", "consumida_por",
        "detalle_preparacion__preparacion__requisicion",
        "detalle_vale_salida__vale",
    ).order_by("-fecha_reserva")[:limite]
    for item in reservas:
        producto = item.existencia.producto
        req = item.detalle_preparacion.preparacion.requisicion
        base = dict(producto_id=producto.pk, producto=producto.nombre, cantidad=item.cantidad,
                    requisicion=req.folio or "", ubicacion=item.existencia.ubicacion.nombre)
        eventos.append(EventoHistorialAlmacen(item.fecha_reserva, "RESERVA", "Reserva", direccion="RESERVA", vale="", usuario=_nombre(item.reservada_por), detalle=item.observaciones or "Material apartado", **base))
        if item.fecha_liberacion:
            eventos.append(EventoHistorialAlmacen(item.fecha_liberacion, "LIBERACION", "Liberación de reserva", direccion="LIBERA", vale="", usuario=_nombre(item.liberada_por), detalle=item.observaciones or "Reserva liberada", **base))
        if item.fecha_consumo:
            vale = getattr(getattr(item, "detalle_vale_salida", None), "vale", None)
            eventos.append(EventoHistorialAlmacen(item.fecha_consumo, "ENTREGA", "Salida a instaladores", direccion="SALIDA", vale=vale.folio if vale else "", usuario=_nombre(item.consumida_por), detalle="Entrega física confirmada", **base))

    devoluciones = DevolucionAlmacenDetalle.objects.select_related(
        "detalle_vale__producto", "devolucion__vale__preparacion__requisicion",
        "existencia_destino__ubicacion",
    ).order_by("-creado_en")[:limite]
    for item in devoluciones:
        req = item.devolucion.vale.preparacion.requisicion
        direccion = "ANULADO" if item.anulada else ("ENTRADA" if item.condicion == item.Condicion.BUENO else "CONTROL")
        eventos.append(EventoHistorialAlmacen(item.creado_en, "DEVOLUCION", item.get_condicion_display(), item.detalle_vale.producto_id, item.detalle_vale.producto_nombre, item.cantidad, direccion, item.devolucion.vale.folio, req.folio or "", item.existencia_destino.ubicacion.nombre if item.existencia_destino_id else "", "Almacén", ("CAPTURA ANULADA · " if item.anulada else "") + (item.observaciones or "Sin observaciones")))

    for item in CuarentenaAlmacen.objects.select_related("producto", "detalle_devolucion__devolucion__vale__preparacion__requisicion", "creada_por", "resuelta_por")[:limite]:
        vale = item.detalle_devolucion.devolucion.vale; req = vale.preparacion.requisicion
        eventos.append(EventoHistorialAlmacen(item.creado_en, "CUARENTENA", "Ingreso a cuarentena", item.producto_id, item.producto.nombre, item.cantidad, "CONTROL", vale.folio, req.folio or "", item.existencia_origen.ubicacion.nombre, _nombre(item.creada_por), item.observaciones or ""))
        if item.fecha_resolucion:
            eventos.append(EventoHistorialAlmacen(item.fecha_resolucion, "RESOLUCION_CUARENTENA", item.get_estado_display(), item.producto_id, item.producto.nombre, item.cantidad, "CONTROL", vale.folio, req.folio or "", "", _nombre(item.resuelta_por), item.resolucion or ""))

    for item in IncidenciaDevolucionAlmacen.objects.select_related("detalle_vale__producto", "vale__preparacion__requisicion", "creada_por", "resuelta_por")[:limite]:
        req = item.vale.preparacion.requisicion
        eventos.append(EventoHistorialAlmacen(item.creado_en, "INCIDENCIA", item.get_tipo_display(), item.detalle_vale.producto_id, item.detalle_vale.producto_nombre, item.cantidad, "CONTROL", item.vale.folio, req.folio or "", "", _nombre(item.creada_por), item.descripcion))
        if item.fecha_resolucion:
            eventos.append(EventoHistorialAlmacen(item.fecha_resolucion, "RESOLUCION_INCIDENCIA", item.get_estado_display(), item.detalle_vale.producto_id, item.detalle_vale.producto_nombre, item.cantidad, "CONTROL", item.vale.folio, req.folio or "", "", _nombre(item.resuelta_por), item.resolucion or ""))

    for item in CorreccionDevolucionAlmacen.objects.select_related("solicitada_por", "autorizada_por", "detalle_devolucion__detalle_vale", "detalle_devolucion__devolucion__vale__preparacion__requisicion", "incidencia_perdida__detalle_vale", "incidencia_perdida__vale__preparacion__requisicion")[:limite]:
        origen = item.detalle_devolucion or item.incidencia_perdida
        detalle_vale = origen.detalle_vale
        vale = origen.devolucion.vale if item.detalle_devolucion_id else origen.vale
        req = vale.preparacion.requisicion
        eventos.append(EventoHistorialAlmacen(item.fecha_solicitud, "CORRECCION", "Corrección solicitada", detalle_vale.producto_id, detalle_vale.producto_nombre, origen.cantidad, "CONTROL", vale.folio, req.folio or "", "", _nombre(item.solicitada_por), item.motivo))
        if item.fecha_resolucion:
            eventos.append(EventoHistorialAlmacen(item.fecha_resolucion, "CORRECCION", item.get_estado_display(), detalle_vale.producto_id, detalle_vale.producto_nombre, origen.cantidad, "REVERSA" if item.estado == item.Estado.AUTORIZADA else "CONTROL", vale.folio, req.folio or "", "", _nombre(item.autorizada_por), item.resolucion or ""))

    for detalle in BajaAlmacenDetalle.objects.select_related("baja__aplicada_por", "cuarentena__producto", "cuarentena__detalle_devolucion__devolucion__vale__preparacion__requisicion").filter(baja__estado="APLICADA")[:limite]:
        vale = detalle.cuarentena.detalle_devolucion.devolucion.vale; req = vale.preparacion.requisicion
        eventos.append(EventoHistorialAlmacen(detalle.baja.fecha_aplicacion, "BAJA", "Baja definitiva", detalle.cuarentena.producto_id, detalle.cuarentena.producto.nombre, detalle.cuarentena.cantidad, "BAJA", vale.folio, req.folio or "", "", _nombre(detalle.baja.aplicada_por), f"{detalle.baja.folio}: {detalle.motivo}"))
    return sorted((e for e in eventos if e.fecha), key=lambda e: e.fecha, reverse=True)
