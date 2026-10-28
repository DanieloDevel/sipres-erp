import uuid
from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    ConfirmacionProveedorCompra, EnvioOrdenCompra, HistorialAdquisicionCompra,
    OrdenCompra, PagoExternoCompra, PartidaEnvioOrdenCompra, PartidaOrdenCompra,
    SolicitudAutorizacionCompra, SolicitudPagoCompra,
)


@transaction.atomic
def crear_ordenes_desde_autorizacion(*, autorizacion_id, usuario, clave_idempotencia):
    autorizacion = SolicitudAutorizacionCompra.objects.select_for_update().get(pk=autorizacion_id)
    if autorizacion.estado != SolicitudAutorizacionCompra.Estado.AUTORIZADA:
        raise ValidationError("La orden requiere una autorización económica vigente.")
    existentes = list(autorizacion.ordenes.all())
    if existentes:
        return existentes, False
    grupos = defaultdict(list)
    propuestas = {p["proveedor"]: p for p in autorizacion.snapshot_economico["propuestas"]}
    for linea in autorizacion.snapshot_economico["selecciones"]:
        grupos[(linea["proveedor"], linea["moneda"])].append(linea)
    ordenes = []
    for indice, ((proveedor_nombre, moneda), lineas) in enumerate(sorted(grupos.items()), 1):
        propuesta = propuestas[proveedor_nombre]
        total = Decimal(propuesta["total_presentado"])
        orden = OrdenCompra.objects.create(
            autorizacion=autorizacion, proveedor_id=propuesta["proveedor_id"], moneda=moneda,
            modalidad="EN_LINEA", referencia_proveedor=propuesta["referencia"],
            total_autorizado=total, snapshot_autorizado={"propuesta": propuesta, "selecciones": lineas},
            creada_por=usuario, clave_idempotencia=uuid.uuid5(clave_idempotencia, str(indice)),
        )
        for linea in lineas:
            partida = autorizacion.comparativo.solicitud.partidas.get(pk=linea["partida_solicitud_id"])
            PartidaOrdenCompra.objects.create(
                orden=orden, partida_solicitud=partida, producto=partida.producto,
                descripcion=linea["descripcion_ofertada"], unidad=linea["unidad"],
                cantidad=Decimal(linea["cantidad"]), precio_unitario=Decimal(linea["precio_unitario"]),
                subtotal=Decimal(linea["subtotal"]), destino_snapshot=[{
                    "tipo": d.tipo, "cantidad": str(d.cantidad_asignada),
                    "almacen_id": d.almacen_destino_id, "detalle_requisicion_id": d.detalle_requisicion_id,
                } for d in partida.destinos.all()],
            )
        HistorialAdquisicionCompra.objects.create(orden=orden, accion="ORDEN_CREADA", descripcion="Orden interna creada desde autorización económica.", actor=usuario)
        ordenes.append(orden)
    return ordenes, True


@transaction.atomic
def solicitar_pago(*, orden_id, usuario, importe, beneficiario, concepto="", datos_enmascarados="", observaciones="", vencimiento=None, clave_idempotencia=None, instrucciones_documento=None):
    orden = OrdenCompra.objects.select_for_update().get(pk=orden_id)
    if orden.estado not in {OrdenCompra.Estado.PREPARACION, OrdenCompra.Estado.PAGO_SOLICITADO}:
        raise ValidationError("La orden ya no admite nuevas solicitudes de pago.")
    if importe <= 0 or importe > orden.total_autorizado:
        raise ValidationError("El importe debe ser positivo y no exceder lo autorizado.")
    if not beneficiario.strip():
        raise ValidationError("Indica el beneficiario proporcionado por el proveedor.")
    existente = SolicitudPagoCompra.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        return existente, False
    solicitado = orden.solicitudes_pago.exclude(
        estado__in=[SolicitudPagoCompra.Estado.DEVUELTA, SolicitudPagoCompra.Estado.RECHAZADA]
    ).aggregate(total=Sum("importe"))["total"] or Decimal("0")
    if solicitado + importe > orden.total_autorizado:
        raise ValidationError("Las solicitudes de pago acumuladas exceden el total autorizado.")
    solicitud = SolicitudPagoCompra.objects.create(
        orden=orden, importe=importe, moneda=orden.moneda, beneficiario=beneficiario.strip(),
        datos_bancarios_enmascarados=datos_enmascarados, concepto_transferencia=concepto,
        instrucciones_vencen_en=vencimiento, observaciones=observaciones,
        solicitada_por=usuario, clave_idempotencia=clave_idempotencia,
        instrucciones_documento=instrucciones_documento,
    )
    orden.estado = OrdenCompra.Estado.PAGO_SOLICITADO
    orden.save(update_fields=["estado", "actualizado_en"])
    HistorialAdquisicionCompra.objects.create(orden=orden, accion="PAGO_SOLICITADO", descripcion="Compras solicitó el pago externo.", actor=usuario, metadatos={"importe": str(importe), "moneda": orden.moneda})
    transaction.on_commit(lambda: crear_notificacion_sistema(
        titulo="Solicitud de pago de compra", mensaje=f"{usuario.get_full_name().strip() or usuario.username} solicitó el pago de {orden.folio}.",
        modulo_origen="COMPRAS", modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino=reverse("direccion:solicitud_pago_compra_detalle", args=[solicitud.pk]) + "?embed=1",
        referencia_modelo="compras.SolicitudPagoCompra", referencia_id=solicitud.pk,
    ))
    return solicitud, True


@transaction.atomic
def registrar_pago_externo(*, solicitud_id, usuario, estado, importe, fecha_pago, referencia, comprobante, observaciones="", clave_idempotencia=None):
    if not usuario_tiene_permiso(usuario, "DIRECCION", "registrar_pago"):
        raise PermissionDenied
    solicitud = SolicitudPagoCompra.objects.select_for_update().select_related("orden", "solicitada_por").get(pk=solicitud_id)
    if solicitud.estado not in {
        SolicitudPagoCompra.Estado.PENDIENTE,
        SolicitudPagoCompra.Estado.EN_VERIFICACION,
    }:
        raise ValidationError("La solicitud ya no admite nuevos pagos reportados.")
    existente = PagoExternoCompra.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        return existente, False
    acumulado = solicitud.pagos_reportados.exclude(estado=PagoExternoCompra.Estado.RECHAZADO).aggregate(total=Sum("importe"))["total"] or Decimal("0")
    if importe <= 0 or acumulado + importe > solicitud.importe or solicitud.moneda != solicitud.orden.moneda:
        raise ValidationError("El pago acumulado no puede exceder el importe solicitado.")
    if not comprobante:
        raise ValidationError("Adjunta el comprobante del sistema bancario externo.")
    pago = PagoExternoCompra.objects.create(
        clave_idempotencia=clave_idempotencia,
        solicitud_pago=solicitud, estado=estado, importe=importe, moneda=solicitud.moneda,
        fecha_pago=fecha_pago, referencia_operacion=referencia, comprobante=comprobante,
        observaciones=observaciones, registrado_por=usuario,
    )
    nuevo_acumulado = acumulado + (importe if estado != PagoExternoCompra.Estado.RECHAZADO else Decimal("0"))
    if estado == PagoExternoCompra.Estado.RECHAZADO:
        solicitud.estado = SolicitudPagoCompra.Estado.RECHAZADA
    elif estado == PagoExternoCompra.Estado.REPORTADO and nuevo_acumulado == solicitud.importe:
        solicitud.estado = SolicitudPagoCompra.Estado.PAGADA
    else:
        solicitud.estado = SolicitudPagoCompra.Estado.EN_VERIFICACION
    solicitud.resuelta_en = timezone.now() if solicitud.estado in {
        SolicitudPagoCompra.Estado.PAGADA, SolicitudPagoCompra.Estado.RECHAZADA,
    } else None
    solicitud.save(update_fields=["estado", "resuelta_en"])
    if estado != PagoExternoCompra.Estado.RECHAZADO:
        solicitud.orden.estado = OrdenCompra.Estado.PAGO_REPORTADO
        campos_orden = ["estado", "actualizado_en"]
    else:
        campos_orden = ["actualizado_en"]
    solicitud.orden.actualizado_en = timezone.now()
    solicitud.orden.save(update_fields=campos_orden)
    HistorialAdquisicionCompra.objects.create(orden=solicitud.orden, accion="TRANSFERENCIA_REPORTADA", descripcion="Dirección registró una operación efectuada externamente.", actor=usuario, metadatos={"importe": str(importe), "moneda": solicitud.moneda})
    transaction.on_commit(lambda: crear_notificacion_sistema(
        titulo="Actualización de pago de compra",
        mensaje=f"{usuario.get_full_name().strip() or usuario.username} registró {solicitud.get_estado_display().lower()} para {solicitud.orden.folio}.",
        modulo_origen="DIRECCION", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        usuario_destino=solicitud.solicitada_por,
        url_destino=reverse("compras:orden_detalle", args=[solicitud.orden_id]) + "?embed=1",
        referencia_modelo="compras.SolicitudPagoCompra", referencia_id=solicitud.pk,
    ))
    return pago, True


@transaction.atomic
def devolver_solicitud_pago(*, solicitud_id, usuario, motivo):
    if not usuario_tiene_permiso(usuario, "DIRECCION", "registrar_pago"):
        raise PermissionDenied
    if not (motivo or "").strip():
        raise ValidationError("Indica el motivo de devolución.")
    solicitud = SolicitudPagoCompra.objects.select_for_update().select_related("orden", "solicitada_por").get(pk=solicitud_id)
    if solicitud.estado != SolicitudPagoCompra.Estado.PENDIENTE:
        raise ValidationError("Solo pueden devolverse solicitudes pendientes.")
    solicitud.estado = SolicitudPagoCompra.Estado.DEVUELTA
    solicitud.resuelta_en = timezone.now()
    solicitud.resolucion_observaciones = motivo.strip()
    solicitud.save(update_fields=["estado", "resuelta_en", "resolucion_observaciones"])
    solicitud.orden.actualizado_en = timezone.now()
    solicitud.orden.save(update_fields=["actualizado_en"])
    HistorialAdquisicionCompra.objects.create(orden=solicitud.orden, accion="PAGO_DEVUELTO", descripcion=motivo.strip(), actor=usuario)
    transaction.on_commit(lambda: crear_notificacion_sistema(
        titulo="Solicitud de pago devuelta",
        mensaje=f"{usuario.get_full_name().strip() or usuario.username} devolvió la solicitud de pago de {solicitud.orden.folio}: {motivo.strip()}",
        modulo_origen="DIRECCION", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        usuario_destino=solicitud.solicitada_por,
        url_destino=reverse("compras:orden_detalle", args=[solicitud.orden_id]) + "?embed=1",
        referencia_modelo="compras.SolicitudPagoCompra", referencia_id=solicitud.pk,
    ))
    return solicitud


@transaction.atomic
def confirmar_proveedor(*, orden_id, usuario, pago_reconocido=None, pedido_confirmado=None, numero_pedido=None, entrega_estimada=None, incidencia=None, evidencia=None):
    orden = OrdenCompra.objects.select_for_update().get(pk=orden_id)
    confirmacion, _ = ConfirmacionProveedorCompra.objects.get_or_create(
        orden=orden, defaults={"registrado_por": usuario},
    )
    pago_resultante = confirmacion.pago_reconocido if pago_reconocido is None else pago_reconocido
    pedido_resultante = confirmacion.pedido_confirmado if pedido_confirmado is None else pedido_confirmado
    if pago_resultante and not PagoExternoCompra.objects.filter(
        solicitud_pago__orden=orden,
        estado__in=[PagoExternoCompra.Estado.REPORTADO, PagoExternoCompra.Estado.EN_VERIFICACION],
    ).exists():
        raise ValidationError("No puede reconocerse un pago que Dirección todavía no ha reportado.")
    if pedido_resultante and not pago_resultante:
        raise ValidationError("El pedido no puede confirmarse sin registrar el reconocimiento del pago.")
    confirmacion.pago_reconocido = pago_resultante
    confirmacion.pedido_confirmado = pedido_resultante
    if numero_pedido is not None:
        confirmacion.numero_pedido_externo = numero_pedido
    if entrega_estimada is not None:
        confirmacion.entrega_estimada = entrega_estimada or None
    if incidencia is not None:
        confirmacion.incidencia = incidencia
    confirmacion.registrado_por = usuario
    if evidencia:
        confirmacion.evidencia = evidencia
    confirmacion.save()
    campos_orden = ["actualizado_en"]
    if pedido_resultante:
        orden.estado = OrdenCompra.Estado.PEDIDO_CONFIRMADO
        campos_orden.insert(0, "estado")
    orden.actualizado_en = timezone.now()
    orden.save(update_fields=campos_orden)
    HistorialAdquisicionCompra.objects.create(orden=orden, accion="CONFIRMACION_PROVEEDOR", descripcion="Compras registró la respuesta del proveedor.", actor=usuario, metadatos={"pago_reconocido": pago_resultante, "pedido_confirmado": pedido_resultante})
    return confirmacion


@transaction.atomic
def registrar_envio(*, orden_id, usuario, estado, partidas, **datos):
    orden = OrdenCompra.objects.select_for_update().get(pk=orden_id)
    if not hasattr(orden, "confirmacion_proveedor") or not orden.confirmacion_proveedor.pedido_confirmado:
        raise ValidationError("El proveedor debe confirmar el pedido antes de registrar envíos.")
    if estado not in EnvioOrdenCompra.Estado.values:
        raise ValidationError("El estado de seguimiento no es válido.")
    if not partidas:
        raise ValidationError("Indica al menos una partida del envío.")
    envio = EnvioOrdenCompra.objects.create(orden=orden, estado=estado, registrado_por=usuario, **datos)
    for partida, enviada, entregada in partidas:
        total_enviado = partida.partidas_envio.aggregate(total=Sum("cantidad_enviada"))["total"] or Decimal("0")
        if enviada <= 0 or total_enviado + enviada > partida.cantidad or entregada < 0 or entregada > enviada:
            raise ValidationError("Las cantidades del envío exceden la orden o son inválidas.")
        PartidaEnvioOrdenCompra.objects.create(envio=envio, partida_orden=partida, cantidad_enviada=enviada, cantidad_entrega_reportada=entregada)
    orden.estado = OrdenCompra.Estado.EN_SEGUIMIENTO
    orden.save(update_fields=["estado", "actualizado_en"])
    HistorialAdquisicionCompra.objects.create(orden=orden, accion="ENVIO_REGISTRADO", descripcion="Se registró seguimiento logístico; no constituye recepción física.", actor=usuario)
    return envio


@transaction.atomic
def reportar_entrega_envio(*, envio_id, usuario, cantidades):
    """Actualiza entregas acumuladas de un paquete sin alterar lo enviado."""
    if not usuario_tiene_permiso(usuario, "COMPRAS", "editar"):
        raise PermissionDenied
    envio = EnvioOrdenCompra.objects.select_for_update().select_related("orden").get(pk=envio_id)
    partidas = list(
        PartidaEnvioOrdenCompra.objects.select_for_update()
        .select_related("partida_orden")
        .filter(envio=envio)
        .order_by("pk")
    )
    ids_validos = {partida.pk for partida in partidas}
    if set(cantidades) - ids_validos:
        raise ValidationError("La entrega contiene partidas que no pertenecen al envío.")
    cambios = []
    for partida in partidas:
        if partida.pk not in cantidades:
            continue
        anterior = partida.cantidad_entrega_reportada
        nueva = cantidades[partida.pk]
        if nueva < anterior:
            raise ValidationError("La cantidad entregada acumulada no puede disminuir.")
        if nueva > partida.cantidad_enviada:
            raise ValidationError("La cantidad entregada no puede superar la enviada en este paquete.")
        if nueva != anterior:
            cambios.append({
                "partida_envio_id": partida.pk,
                "partida_orden_id": partida.partida_orden_id,
                "descripcion": partida.partida_orden.descripcion,
                "anterior": str(anterior), "nueva": str(nueva),
                "enviada": str(partida.cantidad_enviada),
            })
            partida.cantidad_entrega_reportada = nueva
            partida.save(update_fields=["cantidad_entrega_reportada"])
    if not cambios:
        return envio, False
    if all(
        partida.cantidad_entrega_reportada == partida.cantidad_enviada
        for partida in partidas
    ):
        envio.estado = EnvioOrdenCompra.Estado.ENTREGA_REPORTADA
        envio.save(update_fields=["estado"])
    envio.orden.actualizado_en = timezone.now()
    envio.orden.save(update_fields=["actualizado_en"])
    HistorialAdquisicionCompra.objects.create(
        orden=envio.orden, accion="ENTREGA_PAQUETE_REPORTADA",
        descripcion=f"Compras actualizó la entrega reportada del envío {envio.pk}; no constituye recepción física.",
        actor=usuario, metadatos={"envio_id": envio.pk, "cambios": cambios},
    )
    return envio, True
