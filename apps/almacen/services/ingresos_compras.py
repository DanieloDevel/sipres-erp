"""Ingreso atómico de compras conciliadas y reservas protegidas para servicios."""

from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.compras.models import (
    AsignacionDestinoContenidoCompra,
    ConciliacionContenidoCompra,
    DestinoSolicitudCompra,
    IngresoProtegidoDestinoCompra,
    PartidaRecepcionCompra,
)
from apps.compras.services.destinos_recepcion import _destino_snapshot
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    ContenidoReabastecimientoPaquete,
    EntradaInventarioPaquete,
    ExistenciaAlmacen,
    HistorialPaqueteAlmacen,
    PaqueteAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    UbicacionAlmacen,
    ValidacionRequisicionAlmacen,
)
from .preparaciones import (
    ErrorSolicitudPreparacion,
    asegurar_preparacion_enviada_almacen,
)


CERO = Decimal("0.00")


class ErrorIngresoCompraProtegido(ValueError):
    """Impide que una compra genere inventario o reservas parciales."""


def _error_validacion(exc):
    if hasattr(exc, "messages"):
        return " ".join(exc.messages)
    return str(exc)


def _validar_paquete(paquete):
    if not (paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO
            or (paquete.orden_compra_esperada_id and paquete.clasificacion in {
                PaqueteAlmacen.Clasificacion.SERVICIO, PaqueteAlmacen.Clasificacion.MIXTO,
            })):
        raise ErrorIngresoCompraProtegido("El paquete no corresponde a material identificable de Compras.")
    if paquete.estado == PaqueteAlmacen.Estado.INGRESADO_INVENTARIO:
        raise ErrorIngresoCompraProtegido("El paquete ya fue ingresado al inventario.")
    if paquete.estado in {
        PaqueteAlmacen.Estado.CANCELADO,
        PaqueteAlmacen.Estado.ENTREGADO,
    }:
        raise ErrorIngresoCompraProtegido(
            "El estado del paquete no permite ingresar inventario."
        )
    if not hasattr(paquete, "recepcion_compra"):
        raise ErrorIngresoCompraProtegido(
            "El paquete no está vinculado con una recepción de Compras."
        )


def _resolver_detalle_preparacion(destino, producto_id):
    decisiones = {
        ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_TODO,
        ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_SOLICITADO,
        ValidacionRequisicionAlmacen.DecisionProyectos.USAR_PARCIAL_Y_COMPRAR,
    }
    validacion = destino.partida.validacion_origen
    if not validacion or validacion.decision_proyectos not in decisiones:
        raise ErrorIngresoCompraProtegido(
            "El destino de servicio no conserva una decisión de compra válida de Proyectos."
        )

    candidatos = list(
        PreparacionServicioDetalle.objects.select_for_update()
        .select_related("preparacion__requisicion", "producto")
        .filter(
            detalle_requisicion_id=destino.detalle_requisicion_id,
            producto_id=producto_id,
            preparacion__estado__in={
                PreparacionServicioAlmacen.Estado.PENDIENTE,
                PreparacionServicioAlmacen.Estado.EN_PREPARACION,
                PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL,
            },
        )
        .order_by("pk")
    )
    habilitados = []
    for detalle in candidatos:
        try:
            asegurar_preparacion_enviada_almacen(detalle.preparacion)
        except ErrorSolicitudPreparacion:
            continue
        habilitados.append(detalle)

    if not habilitados:
        raise ErrorIngresoCompraProtegido(
            "No existe una preparación operativa inequívoca para el destino de servicio."
        )
    if len(habilitados) != 1:
        raise ErrorIngresoCompraProtegido(
            "Hay varias preparaciones operativas para el destino; resuelve la visita antes de ingresar."
        )
    detalle = habilitados[0]
    if detalle.estado == PreparacionServicioDetalle.Estado.OMITIDO:
        raise ErrorIngresoCompraProtegido("La partida de preparación está omitida.")
    return detalle


@transaction.atomic
def ingresar_compra_protegida(*, paquete_id, usuario):
    return _procesar_compra_protegida(paquete_id=paquete_id, usuario=usuario, solo_validar=False)


@transaction.atomic
def validar_compra_protegida(*, paquete_id):
    """Prevalidación interna sin escrituras; el ingreso vuelve a validar."""
    return _procesar_compra_protegida(paquete_id=paquete_id, usuario=None, solo_validar=True)


@transaction.atomic
def _procesar_compra_protegida(*, paquete_id, usuario, solo_validar):
    """Ingresa una recepción de Compras y reserva sus destinos de servicio."""

    if not solo_validar and not usuario_tiene_permiso(usuario, "ALMACEN", "ajustar_inventario"):
        raise PermissionDenied(
            "No tienes autorización para ingresar compras al inventario."
        )

    paquete = (
        PaqueteAlmacen.objects.select_for_update()
        .select_related("recepcion_compra")
        .get(pk=paquete_id)
    )
    _validar_paquete(paquete)
    recepcion = paquete.recepcion_compra

    contenidos = list(
        ContenidoReabastecimientoPaquete.objects.select_for_update()
        .select_related("producto", "ubicacion_destino__almacen")
        .filter(paquete=paquete)
        .order_by("pk")
    )
    if not contenidos:
        raise ErrorIngresoCompraProtegido(
            "El paquete no tiene contenidos identificados."
        )
    if any(item.ingresado for item in contenidos):
        raise ErrorIngresoCompraProtegido(
            "El paquete contiene partidas ya ingresadas."
        )

    partidas = list(
        PartidaRecepcionCompra.objects.select_for_update()
        .select_related("partida_envio__partida_orden__partida_solicitud")
        .filter(recepcion=recepcion)
        .order_by("pk")
    )
    conciliaciones = list(
        ConciliacionContenidoCompra.objects.select_for_update()
        .select_related(
            "contenido__ubicacion_destino__almacen",
            "partida_recepcion__partida_envio__partida_orden__partida_solicitud",
        )
        .filter(contenido__paquete=paquete)
        .order_by("pk")
    )
    if len(conciliaciones) != len(contenidos):
        raise ErrorIngresoCompraProtegido(
            "Todos los contenidos deben estar conciliados con Compras."
        )

    conciliacion_por_contenido = {item.contenido_id: item for item in conciliaciones}
    totales_partida = defaultdict(lambda: CERO)
    for contenido in contenidos:
        conciliacion = conciliacion_por_contenido.get(contenido.pk)
        if not conciliacion:
            raise ErrorIngresoCompraProtegido(
                "Todos los contenidos deben estar conciliados con Compras."
            )
        partida = conciliacion.partida_recepcion
        partida_orden = partida.partida_envio.partida_orden
        if partida.recepcion_id != recepcion.pk:
            raise ErrorIngresoCompraProtegido(
                "Existe una conciliación ajena a esta recepción."
            )
        if not partida_orden.producto_id or partida_orden.producto_id != contenido.producto_id:
            raise ErrorIngresoCompraProtegido(
                "Un producto conciliado no corresponde a la compra."
            )
        if contenido.cantidad <= CERO or conciliacion.cantidad_conciliada != contenido.cantidad:
            raise ErrorIngresoCompraProtegido(
                "La cantidad física cambió después de conciliarse."
            )
        if contenido.ubicacion_destino_id != conciliacion.ubicacion_destino_conciliada_id:
            raise ErrorIngresoCompraProtegido(
                "La ubicación destino cambió después de conciliarse."
            )
        if contenido.ubicacion_destino.almacen_id != paquete.almacen_receptor_id:
            raise ErrorIngresoCompraProtegido(
                "La ubicación destino no pertenece al almacén receptor."
            )
        totales_partida[partida.pk] += conciliacion.cantidad_conciliada

    for partida in partidas:
        if partida.cantidad_recibida != partida.cantidad_aceptada + partida.cantidad_rechazada:
            raise ErrorIngresoCompraProtegido("La recepción histórica contiene cantidades sin clasificar; resuélvelas con Compras antes del ingreso.")
        if totales_partida[partida.pk] != partida.cantidad_aceptada:
            raise ErrorIngresoCompraProtegido(
                "La cantidad conciliada no coincide con la aceptada."
            )

    asignaciones = list(
        AsignacionDestinoContenidoCompra.objects.select_for_update()
        .select_related(
            "conciliacion__contenido",
            "destino__partida__validacion_origen",
        )
        .filter(conciliacion__in=conciliaciones)
        .order_by("pk")
    )
    partidas_solicitud_ids = {
        item.partida_recepcion.partida_envio.partida_orden.partida_solicitud_id
        for item in conciliaciones
    }
    destinos_registrados_por_partida = defaultdict(list)
    for destino in (
        DestinoSolicitudCompra.objects.select_for_update()
        .select_related("partida__validacion_origen", "detalle_requisicion")
        .filter(partida_id__in=partidas_solicitud_ids)
        .order_by("pk")
    ):
        destinos_registrados_por_partida[destino.partida_id].append(destino)
    destinos = {
        item.pk: item
        for destinos_partida in destinos_registrados_por_partida.values()
        for item in destinos_partida
        if item.pk in {asignacion.destino_id for asignacion in asignaciones}
    }
    asignaciones_por_destino_global = defaultdict(lambda: CERO)
    for destino_id, cantidad in (
        AsignacionDestinoContenidoCompra.objects.select_for_update()
        .filter(destino_id__in=destinos)
        .order_by("destino_id", "pk")
        .values_list("destino_id", "cantidad_asignada")
    ):
        asignaciones_por_destino_global[destino_id] += cantidad

    asignaciones_por_conciliacion = defaultdict(list)
    for asignacion in asignaciones:
        asignacion.destino = destinos[asignacion.destino_id]
        asignaciones_por_conciliacion[asignacion.conciliacion_id].append(asignacion)

    detalles_por_destino = {}
    cantidades_nuevas_por_detalle = defaultdict(lambda: CERO)
    for conciliacion in conciliaciones:
        asignadas = asignaciones_por_conciliacion[conciliacion.pk]
        total_asignado = sum((item.cantidad_asignada for item in asignadas), CERO)
        partida_orden = conciliacion.partida_recepcion.partida_envio.partida_orden
        es_stock_legacy_sin_destinos = (
            paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO
            and partida_orden.partida_solicitud.solicitud.origen == 'REABASTECIMIENTO'
            and not asignadas
            and not (partida_orden.destino_snapshot or [])
            and not destinos_registrados_por_partida.get(
                partida_orden.partida_solicitud_id
            )
        )
        if es_stock_legacy_sin_destinos:
            # Compatibilidad con recepciones de reabastecimiento anteriores a
            # INC 5C.1: no existe destino de servicio ni desglose autorizado.
            # El contenido conserva el ingreso normal como stock del almacén.
            continue
        if total_asignado != conciliacion.cantidad_conciliada:
            raise ErrorIngresoCompraProtegido(
                "Distribuye completamente cada contenido entre sus destinos autorizados."
            )
        for asignacion in asignadas:
            destino = asignacion.destino
            if destino.partida_id != partida_orden.partida_solicitud_id:
                raise ErrorIngresoCompraProtegido(
                    "Un destino no pertenece a la partida que originó la compra."
                )
            try:
                cantidad_autorizada = _destino_snapshot(partida_orden, destino)
            except ValidationError as exc:
                raise ErrorIngresoCompraProtegido(_error_validacion(exc)) from exc
            if asignaciones_por_destino_global[destino.pk] > cantidad_autorizada:
                raise ErrorIngresoCompraProtegido(
                    "Las asignaciones acumuladas superan la cantidad autorizada del destino."
                )
            if destino.tipo == DestinoSolicitudCompra.Tipo.STOCK:
                if destino.almacen_destino_id != paquete.almacen_receptor_id:
                    raise ErrorIngresoCompraProtegido(
                        "El destino de stock no coincide con el almacén receptor."
                    )
                continue
            detalle = detalles_por_destino.get(destino.pk)
            if detalle is None:
                detalle = _resolver_detalle_preparacion(
                    destino, conciliacion.contenido.producto_id
                )
                detalles_por_destino[destino.pk] = detalle
            cantidades_nuevas_por_detalle[detalle.pk] += asignacion.cantidad_asignada

    reservas_activas_por_detalle = defaultdict(list)
    for reserva in (
        ReservaMaterialAlmacen.objects.select_for_update()
        .filter(
            detalle_preparacion_id__in=cantidades_nuevas_por_detalle,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by("detalle_preparacion_id", "existencia_id", "pk")
    ):
        reservas_activas_por_detalle[reserva.detalle_preparacion_id].append(reserva)

    detalles_por_id = {detalle.pk: detalle for detalle in detalles_por_destino.values()}
    for detalle_id, cantidad_nueva in cantidades_nuevas_por_detalle.items():
        detalle = detalles_por_id[detalle_id]
        reservada = sum(
            (item.cantidad for item in reservas_activas_por_detalle[detalle_id]), CERO
        )
        pendiente = (detalle.cantidad_objetivo or CERO) - reservada
        if pendiente < cantidad_nueva:
            raise ErrorIngresoCompraProtegido(
                "La cantidad destinada al servicio supera el pendiente real de la preparación."
            )

    producto_ids = sorted({item.producto_id for item in contenidos})
    ubicacion_ids = sorted({item.ubicacion_destino_id for item in contenidos})
    productos = {
        item.pk: item
        for item in ProductoAlmacen.objects.select_for_update()
        .filter(pk__in=producto_ids, activo=True)
        .order_by("pk")
    }
    ubicaciones = {
        item.pk: item
        for item in UbicacionAlmacen.objects.select_for_update()
        .select_related("almacen")
        .filter(pk__in=ubicacion_ids)
        .order_by("pk")
    }
    existencias = {
        (item.producto_id, item.ubicacion_id): item
        for item in ExistenciaAlmacen.objects.select_for_update()
        .filter(producto_id__in=producto_ids, ubicacion_id__in=ubicacion_ids)
        .order_by("pk")
    }

    for contenido in contenidos:
        producto = productos.get(contenido.producto_id)
        ubicacion = ubicaciones.get(contenido.ubicacion_destino_id)
        if not producto:
            raise ErrorIngresoCompraProtegido("Uno de los productos ya no está operativo.")
        if producto.es_longitudinal:
            raise ErrorIngresoCompraProtegido(
                "La recepción convencional no aplica a un producto longitudinal "
                "(regularizado o pendiente); registra cada unidad física recibida."
            )
        if (
            not ubicacion
            or not ubicacion.es_operativa
            or not ubicacion.almacen.activo
            or ubicacion.almacen_id != paquete.almacen_receptor_id
        ):
            raise ErrorIngresoCompraProtegido(
                "Una ubicación destino no es válida para este almacén."
            )
        clave_existencia = (producto.pk, ubicacion.pk)
        existencia = existencias.get(clave_existencia)
        if existencia and not existencia.activo:
            raise ErrorIngresoCompraProtegido(
                "Una posición producto/ubicación está inactiva; reactívala antes del ingreso."
            )
    if solo_validar:
        return paquete

    entradas = []
    trazas = []
    reservas_creadas = []
    for contenido in contenidos:
        producto = productos[contenido.producto_id]
        ubicacion = ubicaciones[contenido.ubicacion_destino_id]
        clave_existencia = (producto.pk, ubicacion.pk)
        existencia = existencias.get(clave_existencia)
        if not existencia:
            existencia = ExistenciaAlmacen.objects.create(
                producto=producto,
                ubicacion=ubicacion,
                cantidad_total=CERO,
                cantidad_reservada=CERO,
            )
            existencias[clave_existencia] = existencia

        asignadas = asignaciones_por_conciliacion[conciliacion_por_contenido[contenido.pk].pk]
        servicio = sum(
            (
                item.cantidad_asignada
                for item in asignadas
                if item.destino.tipo == DestinoSolicitudCompra.Tipo.SERVICIO
            ),
            CERO,
        )
        existencia.cantidad_total += contenido.cantidad
        existencia.cantidad_reservada += servicio
        existencia.oculta_en_listado = False
        existencia.restaurada_en = timezone.now()
        existencia.restaurada_por = usuario
        existencia.save(
            update_fields=[
                "cantidad_total",
                "cantidad_reservada",
                "cantidad_disponible",
                "oculta_en_listado",
                "restaurada_en",
                "restaurada_por",
                "actualizado_en",
            ]
        )
        entrada = EntradaInventarioPaquete.objects.create(
            contenido=contenido,
            existencia=existencia,
            cantidad=contenido.cantidad,
            registrada_por=usuario,
        )
        entradas.append(entrada)
        for asignacion in asignadas:
            if asignacion.destino.tipo != DestinoSolicitudCompra.Tipo.SERVICIO:
                continue
            detalle = detalles_por_destino[asignacion.destino_id]
            reserva = ReservaMaterialAlmacen.objects.create(
                detalle_preparacion=detalle,
                existencia=existencia,
                cantidad=asignacion.cantidad_asignada,
                reservada_por=usuario,
                observaciones=(
                    f"Reserva protegida por compra; paquete {paquete.folio}, "
                    f"asignación {asignacion.pk}."
                ),
            )
            reservas_creadas.append(reserva)
            trazas.append(
                IngresoProtegidoDestinoCompra.objects.create(
                    asignacion=asignacion,
                    entrada_inventario=entrada,
                    reserva=reserva,
                    cantidad=asignacion.cantidad_asignada,
                    registrada_por=usuario,
                )
            )
        contenido.ingresado = True
        contenido.save(update_fields=["ingresado"])

    for detalle_id, cantidad_nueva in cantidades_nuevas_por_detalle.items():
        detalle = detalles_por_id[detalle_id]
        reservada_anterior = sum(
            (item.cantidad for item in reservas_activas_por_detalle[detalle_id]), CERO
        )
        reservada_total = reservada_anterior + cantidad_nueva
        estado = (
            PreparacionServicioDetalle.Estado.APARTADO
            if detalle.cantidad_objetivo > CERO and reservada_total >= detalle.cantidad_objetivo
            else PreparacionServicioDetalle.Estado.PARCIAL
        )
        if detalle.estado != estado:
            detalle.estado = estado
            detalle.save(update_fields=["estado", "actualizado_en"])

    anterior = paquete.estado
    paquete.estado = PaqueteAlmacen.Estado.INGRESADO_INVENTARIO
    paquete.save(update_fields=["estado", "actualizado_en"])
    HistorialPaqueteAlmacen.objects.create(
        paquete=paquete,
        accion="INGRESO_COMPRA_PROTEGIDO",
        estado_anterior=anterior or "",
        estado_nuevo=paquete.estado,
        detalle=(
            f"{len(entradas)} contenido(s) ingresados y "
            f"{len(reservas_creadas)} reserva(s) de servicio creadas."
        ),
        usuario=usuario,
    )
    registrar_evento_inventario(
        accion="PAQUETE_INGRESADO_INVENTARIO",
        descripcion=(
            "Se ingresó una compra al inventario y se protegieron sus destinos de servicio."
        ),
        entidad_tipo="PaqueteAlmacen",
        entidad_id=paquete.pk,
        entidad_etiqueta=paquete.folio,
        actor=usuario,
        documento_referencia=paquete.folio,
        antes={"estado": anterior},
        despues={"estado": paquete.estado},
        referencias={
            "paquete_id": paquete.pk,
            "contenido_ids": [item.contenido_id for item in entradas],
            "reserva_ids": [item.pk for item in reservas_creadas],
            "existencia_ids": sorted({item.existencia_id for item in entradas}),
        },
        metadatos={
            "total_partidas": len(entradas),
            "total_reservas": len(reservas_creadas),
            "origen": "COMPRAS_RECEPCION_PROTEGIDA",
        },
        clave_deduplicacion=f"almacen:compra-ingreso-protegido:{paquete.pk}",
    )
    return paquete
