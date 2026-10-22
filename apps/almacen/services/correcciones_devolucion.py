from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    CorreccionDevolucionAlmacen, CuarentenaAlmacen, DevolucionAlmacenDetalle,
    ExistenciaAlmacen, IncidenciaDevolucionAlmacen,
    PrestamoHerramientaAlmacen, ValeSalidaAlmacen,
)
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario


class ErrorCorreccionDevolucion(ValueError):
    pass


@transaction.atomic
def solicitar_correccion_devolucion(usuario, motivo, detalle_id=None, incidencia_id=None):
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorCorreccionDevolucion("Describe el error que debe corregirse.")
    if bool(detalle_id) == bool(incidencia_id):
        raise ErrorCorreccionDevolucion("Selecciona un solo registro para corregir.")
    datos = {"motivo": motivo, "solicitada_por": usuario}
    if detalle_id:
        detalle = DevolucionAlmacenDetalle.objects.select_for_update().select_related("devolucion__vale").get(pk=detalle_id)
        if detalle.anulada:
            raise ErrorCorreccionDevolucion("Este registro ya fue anulado.")
        if hasattr(detalle.devolucion.vale, "conclusion_visita"):
            raise ErrorCorreccionDevolucion("La visita ya tiene conclusión y no admite una corrección ordinaria.")
        datos["detalle_devolucion"] = detalle
    else:
        incidencia = IncidenciaDevolucionAlmacen.objects.select_for_update().select_related("vale").get(pk=incidencia_id)
        if incidencia.tipo != IncidenciaDevolucionAlmacen.Tipo.PERDIDA:
            raise ErrorCorreccionDevolucion("Esta vía sólo corrige reportes de pérdida.")
        if incidencia.estado == IncidenciaDevolucionAlmacen.Estado.CANCELADA:
            raise ErrorCorreccionDevolucion("El reporte ya fue cancelado.")
        if hasattr(incidencia.vale, "conclusion_visita"):
            raise ErrorCorreccionDevolucion("La visita ya tiene conclusión y no admite una corrección ordinaria.")
        datos["incidencia_perdida"] = incidencia
    correccion = CorreccionDevolucionAlmacen.objects.create(**datos)
    vale = correccion.vale
    expediente = vale.preparacion.requisicion.expediente
    registrar_evento_inventario(
        accion="CORRECCION_DEVOLUCION_SOLICITADA",
        descripcion="Se solicitó corregir una captura de devolución.",
        entidad_tipo="CorreccionDevolucionAlmacen", entidad_id=correccion.pk,
        entidad_etiqueta=f"Corrección {correccion.pk} · {vale.folio}", actor=usuario,
        despues={"estado": {"correccion": correccion.estado}},
        referencias={
            "correccion_id": correccion.pk, "vale_id": vale.pk,
            "preparacion_id": vale.preparacion_id,
            "requisicion_id": vale.preparacion.requisicion_id,
            "expediente_id": expediente.pk,
            "devolucion_id": (
                correccion.detalle_devolucion.devolucion_id
                if correccion.detalle_devolucion_id else None
            ),
            "detalle_devolucion_id": correccion.detalle_devolucion_id,
            "incidencia_id": correccion.incidencia_perdida_id,
        },
        metadatos={"motivo_registrado": True},
        documento_referencia=vale.folio, expediente_id=expediente.pk,
        clave_deduplicacion=f"almacen:correccion-devolucion:{correccion.pk}:solicitada",
    )
    return correccion


@transaction.atomic
def resolver_correccion_devolucion(correccion_id, usuario, decision, resolucion):
    resolucion = (resolucion or "").strip()
    if not resolucion:
        raise ErrorCorreccionDevolucion("Escribe el dictamen de autorización o rechazo.")
    correccion = CorreccionDevolucionAlmacen.objects.select_for_update().select_related(
        "detalle_devolucion__devolucion__vale", "incidencia_perdida__vale"
    ).get(pk=correccion_id)
    if correccion.estado != CorreccionDevolucionAlmacen.Estado.SOLICITADA:
        raise ErrorCorreccionDevolucion("La solicitud ya fue resuelta.")
    if correccion.solicitada_por_id == usuario.pk:
        raise ErrorCorreccionDevolucion("Debe autorizar una persona distinta de quien solicitó.")
    estado_anterior = correccion.estado
    vale = correccion.vale
    estado_vale_anterior = vale.estado
    reversion = None
    if decision == "RECHAZAR":
        correccion.estado = CorreccionDevolucionAlmacen.Estado.RECHAZADA
    elif decision == "AUTORIZAR":
        if correccion.detalle_devolucion_id:
            reversion = _anular_detalle(correccion.detalle_devolucion, usuario, resolucion)
            vale = correccion.detalle_devolucion.devolucion.vale
        else:
            incidencia = IncidenciaDevolucionAlmacen.objects.select_for_update().get(pk=correccion.incidencia_perdida_id)
            estado_incidencia_anterior = incidencia.estado
            incidencia.estado = IncidenciaDevolucionAlmacen.Estado.CANCELADA
            incidencia.resolucion = f"Captura anulada por corrección autorizada: {resolucion}"
            incidencia.resuelta_por = usuario
            incidencia.fecha_resolucion = timezone.now()
            incidencia.save()
            vale = incidencia.vale
            reversion = {
                "detalle_devolucion_id": None,
                "incidencia_id": incidencia.pk,
                "cantidad": incidencia.cantidad,
                "estado_incidencia_anterior": estado_incidencia_anterior,
                "estado_incidencia_nuevo": incidencia.estado,
            }
        vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO
        vale.fecha_visita_terminada = None
        vale.visita_terminada_por = None
        vale.save(update_fields=["estado", "fecha_visita_terminada", "visita_terminada_por", "actualizado_en"])
        correccion.estado = CorreccionDevolucionAlmacen.Estado.AUTORIZADA
    else:
        raise ErrorCorreccionDevolucion("La decisión no es válida.")
    correccion.resolucion = resolucion
    correccion.autorizada_por = usuario
    correccion.fecha_resolucion = timezone.now()
    correccion.save()
    expediente = vale.preparacion.requisicion.expediente
    referencias = {
        "correccion_id": correccion.pk, "vale_id": vale.pk,
        "preparacion_id": vale.preparacion_id,
        "requisicion_id": vale.preparacion.requisicion_id,
        "expediente_id": expediente.pk,
        "devolucion_id": (
            correccion.detalle_devolucion.devolucion_id
            if correccion.detalle_devolucion_id else None
        ),
        "detalle_devolucion_id": correccion.detalle_devolucion_id,
        "incidencia_id": correccion.incidencia_perdida_id,
    }
    registrar_evento_inventario(
        accion="CORRECCION_DEVOLUCION_RESUELTA",
        descripcion=f"Se {correccion.get_estado_display().lower()} una corrección de devolución.",
        entidad_tipo="CorreccionDevolucionAlmacen", entidad_id=correccion.pk,
        entidad_etiqueta=f"Corrección {correccion.pk} · {vale.folio}", actor=usuario,
        antes={"estado": {"correccion": estado_anterior, "vale": estado_vale_anterior}},
        despues={"estado": {"correccion": correccion.estado, "vale": vale.estado}},
        referencias=referencias,
        metadatos={"decision": decision, "motivo_registrado": True},
        documento_referencia=vale.folio, expediente_id=expediente.pk,
        clave_deduplicacion=f"almacen:correccion-devolucion:{correccion.pk}:resuelta",
    )
    if reversion is not None:
        registrar_evento_inventario(
            accion="CAPTURA_DEVOLUCION_REVERTIDA",
            descripcion="Se revirtió una captura de devolución autorizada.",
            entidad_tipo="DevolucionAlmacenDetalle" if correccion.detalle_devolucion_id else "IncidenciaDevolucionAlmacen",
            entidad_id=correccion.detalle_devolucion_id or correccion.incidencia_perdida_id,
            entidad_etiqueta=vale.folio, actor=usuario,
            antes={"estado": {
                "anulada": False, "vale": estado_vale_anterior,
                "incidencia": reversion.get("estado_incidencia_anterior"),
            }, "saldos": {
                "total": reversion.get("saldo_total_anterior"),
                "cantidad_devuelta": reversion.get("cantidad_devuelta_anterior"),
            }},
            despues={"estado": {
                "anulada": bool(correccion.detalle_devolucion_id), "vale": vale.estado,
                "incidencia": reversion.get("estado_incidencia_nuevo"),
            }, "saldos": {
                "total": reversion.get("saldo_total_posterior"),
                "cantidad_devuelta": reversion.get("cantidad_devuelta_posterior"),
            }},
            referencias=referencias,
            metadatos={"cantidad": reversion.get("cantidad"), "motivo_registrado": True},
            documento_referencia=vale.folio, expediente_id=expediente.pk,
            clave_deduplicacion=f"almacen:correccion-devolucion:{correccion.pk}:reversion",
        )
    return correccion


def _anular_detalle(detalle, usuario, resolucion):
    detalle = DevolucionAlmacenDetalle.objects.select_for_update().select_related("existencia_destino", "detalle_vale", "devolucion").get(pk=detalle.pk)
    cuarentena = getattr(detalle, "cuarentena", None)
    if cuarentena:
        if cuarentena.estado in {CuarentenaAlmacen.Estado.REINTEGRADA, CuarentenaAlmacen.Estado.BAJA}:
            raise ErrorCorreccionDevolucion("La cuarentena ya fue reintegrada o dada de baja.")
        cuarentena.estado = CuarentenaAlmacen.Estado.ANULADA
        cuarentena.resolucion = f"Captura anulada por corrección: {resolucion}"
        cuarentena.resuelta_por = usuario
        cuarentena.fecha_resolucion = timezone.now()
        cuarentena.save()
        IncidenciaDevolucionAlmacen.objects.filter(devolucion=detalle.devolucion, detalle_vale=detalle.detalle_vale).update(estado=IncidenciaDevolucionAlmacen.Estado.CANCELADA, resolucion=f"Captura anulada: {resolucion}", resuelta_por=usuario, fecha_resolucion=timezone.now())
    saldo_anterior = saldo_posterior = None
    if detalle.condicion == DevolucionAlmacenDetalle.Condicion.BUENO:
        existencia = ExistenciaAlmacen.objects.select_for_update().get(pk=detalle.existencia_destino_id)
        if existencia.cantidad_disponible < detalle.cantidad:
            raise ErrorCorreccionDevolucion("La cantidad recibida ya fue reservada o utilizada.")
        saldo_anterior = existencia.cantidad_total
        existencia.cantidad_total -= detalle.cantidad
        existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
        saldo_posterior = existencia.cantidad_total
    prestamo = PrestamoHerramientaAlmacen.objects.select_for_update().filter(detalle_vale=detalle.detalle_vale).first()
    devuelta_anterior = devuelta_posterior = None
    if prestamo and detalle.condicion != DevolucionAlmacenDetalle.Condicion.CONSUMIDO:
        devuelta_anterior = prestamo.cantidad_devuelta
        prestamo.cantidad_devuelta -= detalle.cantidad
        prestamo.estado = PrestamoHerramientaAlmacen.Estado.PRESTADO if prestamo.cantidad_devuelta == 0 else PrestamoHerramientaAlmacen.Estado.DEVOLUCION_PARCIAL
        prestamo.save(update_fields=["cantidad_devuelta", "estado", "actualizado_en"])
        devuelta_posterior = prestamo.cantidad_devuelta
    detalle.anulada = True
    detalle.anulada_en = timezone.now()
    detalle.save(update_fields=["anulada", "anulada_en"])
    return {
        "detalle_devolucion_id": detalle.pk,
        "incidencia_id": None,
        "cantidad": detalle.cantidad,
        "saldo_total_anterior": saldo_anterior,
        "saldo_total_posterior": saldo_posterior,
        "cantidad_devuelta_anterior": devuelta_anterior,
        "cantidad_devuelta_posterior": devuelta_posterior,
    }
