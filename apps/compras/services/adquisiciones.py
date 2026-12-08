import hashlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    AdjudicacionCompra, CotizacionProveedor, DestinoSolicitudCompra,
    ConfirmacionProveedorCompra, EnvioOrdenCompra, HistorialAdquisicionCompra,
    OrdenCompra, PagoExternoCompra, PartidaCotizacionProveedor, PartidaEnvioOrdenCompra,
    PartidaOrdenCompra, SolicitudAutorizacionCompra, SolicitudPagoCompra,
    redondear_moneda, validar_documento_cotizacion_proveedor,
)
from .alcances import validacion_alcance_vigente
from .adjudicaciones import construir_snapshot_adjudicacion


@transaction.atomic
def crear_ordenes_desde_autorizacion(*, autorizacion_id, usuario, clave_idempotencia):
    autorizacion = SolicitudAutorizacionCompra.objects.select_for_update().get(pk=autorizacion_id)
    if autorizacion.comparativo.solicitud.flujo_comercial_version == "ALCANCE_V1":
        raise ValidationError(
            "No se pueden generar órdenes de ALCANCE_V1 antes de la adjudicación de Dirección."
        )
    if autorizacion.estado != SolicitudAutorizacionCompra.Estado.AUTORIZADA:
        raise ValidationError("La orden requiere una autorización económica vigente.")
    existentes = list(autorizacion.ordenes.all())
    if existentes:
        return existentes, False
    grupos = defaultdict(list)
    propuestas_por_id = {
        p["cotizacion_id"]: p
        for p in autorizacion.snapshot_economico["propuestas"]
        if p.get("cotizacion_id") is not None
    }
    propuestas_por_proveedor = {
        p["proveedor"]: p for p in autorizacion.snapshot_economico["propuestas"]
    }
    for linea in autorizacion.snapshot_economico["selecciones"]:
        clave_propuesta = linea.get("cotizacion_id") or linea["proveedor"]
        grupos[(clave_propuesta, linea["proveedor"], linea["moneda"])].append(linea)
    ordenes = []
    for indice, ((cotizacion_id, proveedor_nombre, moneda), lineas) in enumerate(
        sorted(grupos.items(), key=lambda item: str(item[0])), 1
    ):
        propuesta = (
            propuestas_por_id.get(cotizacion_id)
            or propuestas_por_proveedor[proveedor_nombre]
        )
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


# Incremento 4 — ejecución de la adjudicación económica (ALCANCE_V1).
# El servicio histórico anterior permanece independiente.
def _importe_verificado(valor, campo):
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError(f"{campo}: importe no válido.") from exc
    if not numero.is_finite() or numero < 0 or numero.as_tuple().exponent < -2:
        raise ValidationError(f"{campo}: importe no válido.")
    return numero


def _cantidad_verificada(valor, campo):
    numero = _importe_verificado(valor, campo)
    if numero > Decimal("9999999999.99"):
        raise ValidationError(f"{campo}: cantidad fuera del rango permitido.")
    return numero


def _destinos_orden_nueva(partida, cantidad, distribucion):
    """No inventar la repartición de material reducido entre varios destinos."""
    destinos = list(partida.destinos.select_for_update().order_by("pk"))
    distribucion = distribucion or {}
    if not isinstance(distribucion, dict):
        raise ValidationError("La distribución de destinos no es válida.")
    if not destinos:
        if distribucion:
            raise ValidationError("La partida no tiene destinos registrados.")
        return []
    ids = {str(destino.pk) for destino in destinos}
    if set(str(k) for k in distribucion) - ids:
        raise ValidationError("Se recibió un destino que no pertenece a la partida.")

    suma_original = sum((d.cantidad_asignada for d in destinos), Decimal("0"))
    if suma_original < cantidad:
        raise ValidationError("Los destinos originales no cubren la cantidad adjudicada.")
    if distribucion:
        cantidades = {
            str(d.pk): _cantidad_verificada(distribucion.get(str(d.pk), "0"), "Destino")
            for d in destinos
        }
    elif len(destinos) == 1:
        cantidades = {str(destinos[0].pk): cantidad}
    elif suma_original == cantidad:
        cantidades = {str(d.pk): d.cantidad_asignada for d in destinos}
    else:
        raise ValidationError(
            "Dirección redujo la cantidad de una partida con varios destinos. "
            "Compras debe indicar cuánto corresponde a cada destino antes de emitir la orden."
        )
    if sum(cantidades.values(), Decimal("0")) != cantidad:
        raise ValidationError("La distribución debe sumar exactamente la cantidad adjudicada.")
    resultado = []
    for destino in destinos:
        asignada = cantidades[str(destino.pk)]
        if asignada > destino.cantidad_asignada:
            raise ValidationError("La asignación supera la necesidad original de un destino.")
        if asignada:
            resultado.append({
                "tipo": destino.tipo,
                "cantidad": str(asignada),
                "cantidad_origen": str(destino.cantidad_asignada),
                "almacen_id": destino.almacen_destino_id,
                "detalle_requisicion_id": destino.detalle_requisicion_id,
            })
    return resultado


@transaction.atomic
def crear_ordenes_desde_adjudicacion(
    *, adjudicacion_id, usuario, clave_idempotencia, distribucion_destinos=None,
):
    """Emite órdenes por cotización ganadora, sin tocar pagos ni inventario."""
    if not usuario_tiene_permiso(usuario, "COMPRAS", "crear"):
        raise PermissionDenied
    try:
        clave = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError("La clave de reintento no es válida.") from exc

    adjudicacion = AdjudicacionCompra.objects.select_for_update().select_related(
        "presentacion__comparativo__solicitud", "validacion_alcance",
    ).get(pk=adjudicacion_id)
    solicitud = adjudicacion.presentacion.comparativo.solicitud
    if solicitud.flujo_comercial_version != "ALCANCE_V1":
        raise ValidationError("Este servicio solo genera órdenes del nuevo flujo de compras.")
    if adjudicacion.estado != AdjudicacionCompra.Estado.AUTORIZADA:
        raise ValidationError("Dirección todavía no ha autorizado la adjudicación.")
    if adjudicacion.presentacion.estado != adjudicacion.presentacion.Estado.PRESENTADA:
        raise ValidationError("La presentación fue devuelta o sustituida.")
    alcance = validacion_alcance_vigente(solicitud)
    if not alcance or alcance.pk != adjudicacion.validacion_alcance_id:
        raise ValidationError("La validación de alcance fue sustituida o dejó de estar vigente.")
    if adjudicacion.presentacion.validacion_alcance_id != alcance.pk:
        raise ValidationError("La presentación y la adjudicación utilizan alcances diferentes.")
    if not adjudicacion.huella_snapshot or not adjudicacion.snapshot_economico:
        raise ValidationError("La adjudicación no contiene el snapshot autorizado.")

    # Comparar con el contrato económico que Dirección congeló al autorizar.
    # Si la cotización cambió, expiró o sus ganadores dejaron de coincidir, no comprar.
    snapshot_actual, huella_actual = construir_snapshot_adjudicacion(adjudicacion)
    if huella_actual != adjudicacion.huella_snapshot or snapshot_actual != adjudicacion.snapshot_economico:
        raise ValidationError("La adjudicación ya no coincide con el importe autorizado por Dirección.")

    snapshot = adjudicacion.snapshot_economico
    propuestas = snapshot.get("propuestas") or []
    lineas = snapshot.get("lineas") or []
    if not propuestas or not lineas:
        raise ValidationError("La adjudicación autorizada está incompleta.")
    if len({p.get("cotizacion_id") for p in propuestas}) != len(propuestas):
        raise ValidationError("La adjudicación tiene cotizaciones duplicadas.")
    if set(str(k) for k in (distribucion_destinos or {})) - {str(x["partida_solicitud_id"]) for x in lineas}:
        raise ValidationError("Se recibió una distribución de partida no adjudicada.")

    ofertas = PartidaCotizacionProveedor.objects.select_related(
        "cotizacion__proveedor", "partida_solicitud__producto",
    ).in_bulk([l["oferta_id"] for l in lineas])
    condiciones_presentadas = {
        int(item["oferta_id"]): item
        for item in adjudicacion.presentacion.snapshot_candidatos.get("candidatos", [])
    }
    grupos = defaultdict(list)
    for linea in lineas:
        oferta = ofertas.get(linea["oferta_id"])
        if not oferta or oferta.cotizacion_id != linea["cotizacion_id"]:
            raise ValidationError("Una oferta ganadora ya no coincide con su cotización.")
        if oferta.partida_solicitud_id != linea["partida_solicitud_id"]:
            raise ValidationError("Una oferta ganadora no corresponde a la partida.")
        if oferta.cotizacion.proveedor_id != linea["proveedor_id"]:
            raise ValidationError("El proveedor de la oferta no corresponde al ganador.")
        condiciones = condiciones_presentadas.get(oferta.pk)
        if (
            not condiciones
            or oferta.precio_unitario != Decimal(str(condiciones["precio_unitario"]))
            or oferta.descripcion_ofertada != condiciones["descripcion_ofertada"]
            or oferta.cantidad_ofertada != Decimal(str(condiciones["cantidad_ofertada"]))
        ):
            raise ValidationError("La oferta cambió respecto a lo presentado a Dirección.")
        cantidad = _cantidad_verificada(linea["cantidad_autorizada"], "Cantidad adjudicada")
        if cantidad <= 0 or cantidad != adjudicacion.ganadores.get(
            partida_solicitud_id=linea["partida_solicitud_id"]
        ).cantidad:
            raise ValidationError("La cantidad de la orden no coincide con la adjudicación.")
        grupos[oferta.cotizacion_id].append((linea, oferta, cantidad))

    if set(grupos) != {p["cotizacion_id"] for p in propuestas}:
        raise ValidationError("La adjudicación no contiene exactamente las propuestas ganadoras.")
    distribucion_destinos = distribucion_destinos or {}
    paquetes = []
    for propuesta in sorted(propuestas, key=lambda p: p["cotizacion_id"]):
        cotizacion_id = propuesta["cotizacion_id"]
        oferta_cotizacion = grupos[cotizacion_id][0][1].cotizacion
        if oferta_cotizacion.moneda != propuesta["moneda"] or oferta_cotizacion.proveedor_id != propuesta["proveedor_id"]:
            raise ValidationError("La propuesta ganadora no coincide con su moneda y proveedor.")
        total = _importe_verificado(propuesta["total_autorizado"], "Importe autorizado")
        partidas = []
        for linea, oferta, cantidad in grupos[cotizacion_id]:
            partida = oferta.partida_solicitud
            destinos = _destinos_orden_nueva(
                partida, cantidad,
                distribucion_destinos.get(str(partida.pk), {}),
            )
            partidas.append({
                "partida_id": partida.pk,
                "producto_id": oferta.producto_ofertado_id or partida.producto_id,
                "descripcion": oferta.descripcion_ofertada,
                "unidad": partida.unidad_snapshot,
                "cantidad": cantidad,
                "precio_unitario": oferta.precio_unitario,
                "subtotal": redondear_moneda(cantidad * oferta.precio_unitario),
                "destinos": destinos,
                "linea_snapshot": linea,
            })
        paquetes.append((propuesta, oferta_cotizacion, total, partidas))

    resumen = {
        "adjudicacion_id": adjudicacion.pk,
        "huella_adjudicacion": adjudicacion.huella_snapshot,
        "ordenes": [
            {"cotizacion_id": p[0]["cotizacion_id"], "destinos": [
                {"partida_id": l["partida_id"], "destinos": l["destinos"]} for l in p[3]
            ]} for p in paquetes
        ],
    }
    huella_peticion = hashlib.sha256(json.dumps(
        resumen, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()

    existentes = list(OrdenCompra.objects.select_for_update().filter(
        adjudicacion=adjudicacion,
    ).order_by("cotizacion_origen_id", "pk"))
    if existentes:
        if len(existentes) != len(paquetes) or any(
            o.snapshot_autorizado.get("huella_peticion") != huella_peticion
            for o in existentes
        ):
            raise ValidationError("La adjudicación ya tiene órdenes con un contenido diferente.")
        if any(
            o.snapshot_autorizado.get("clave_emision") == str(clave)
            for o in existentes
        ) and not all(
            o.snapshot_autorizado.get("clave_emision") == str(clave)
            for o in existentes
        ):
            raise ValidationError("La emisión de órdenes quedó inconsistente.")
        return existentes, False

    # La primera orden usa la clave raíz sin transformaciones. Su restricción
    # UNIQUE protege también contra reutilizarla en otra adjudicación; las
    # órdenes adicionales reciben UUID deterministas del mismo grupo.
    claves_por_cotizacion = {
        paquete[0]["cotizacion_id"]: (
            clave if indice == 0 else uuid.uuid5(clave, str(paquete[0]["cotizacion_id"]))
        )
        for indice, paquete in enumerate(paquetes)
    }
    if OrdenCompra.objects.filter(clave_idempotencia__in=claves_por_cotizacion.values()).exists():
        raise ValidationError("La clave de reintento ya fue utilizada por otra adjudicación.")

    nuevas = []
    for propuesta, cotizacion, total, partidas in paquetes:
        orden = OrdenCompra.objects.create(
            autorizacion=None,
            adjudicacion=adjudicacion,
            cotizacion_origen=cotizacion,
            proveedor_id=propuesta["proveedor_id"],
            moneda=propuesta["moneda"],
            modalidad=cotizacion.modalidad,
            referencia_proveedor=cotizacion.referencia,
            total_autorizado=total,
            snapshot_autorizado={
                "origen": "ALCANCE_V1",
                "adjudicacion_id": adjudicacion.pk,
                "huella_adjudicacion": adjudicacion.huella_snapshot,
                "clave_emision": str(clave),
                "huella_peticion": huella_peticion,
                "propuesta": propuesta,
                "selecciones": [p["linea_snapshot"] for p in partidas],
            },
            creada_por=usuario,
            clave_idempotencia=claves_por_cotizacion[cotizacion.pk],
        )
        for item in partidas:
            PartidaOrdenCompra.objects.create(
                orden=orden,
                partida_solicitud_id=item["partida_id"],
                producto_id=item["producto_id"],
                descripcion=item["descripcion"],
                unidad=item["unidad"],
                cantidad=item["cantidad"],
                precio_unitario=item["precio_unitario"],
                subtotal=item["subtotal"],
                destino_snapshot=item["destinos"],
            )
        HistorialAdquisicionCompra.objects.create(
            orden=orden, accion="ORDEN_CREADA",
            descripcion="Orden interna emitida desde adjudicación autorizada por Dirección.",
            actor=usuario,
            metadatos={
                "adjudicacion_id": adjudicacion.pk,
                "huella_adjudicacion": adjudicacion.huella_snapshot,
                "cotizacion_id": cotizacion.pk,
            },
        )
        nuevas.append(orden)
    return nuevas, True


@transaction.atomic
def solicitar_pago(*, orden_id, usuario, importe, beneficiario=None, concepto="", datos_enmascarados="", observaciones="", vencimiento=None, clave_idempotencia=None, instrucciones_documento=None):
    """Solicita pago externo. En ALCANCE_V1 los datos bancarios no vienen de Compras."""
    orden = OrdenCompra.objects.select_for_update().select_related(
        "proveedor", "adjudicacion",
    ).get(pk=orden_id)
    nuevo = bool(orden.adjudicacion_id)
    if nuevo:
        if not usuario_tiene_permiso(usuario, "COMPRAS", "enviar"):
            raise PermissionDenied
        if orden.adjudicacion.estado != AdjudicacionCompra.Estado.AUTORIZADA:
            raise ValidationError("La adjudicación de Dirección ya no está autorizada.")
        if orden.snapshot_autorizado.get("huella_adjudicacion") != orden.adjudicacion.huella_snapshot:
            raise ValidationError("La orden ya no coincide con la adjudicación aprobada.")
        alcance = validacion_alcance_vigente(
            orden.adjudicacion.presentacion.comparativo.solicitud,
        )
        if not alcance or alcance.pk != orden.adjudicacion.validacion_alcance_id:
            raise ValidationError("El alcance autorizado de esta orden fue sustituido.")
    elif not (beneficiario or "").strip():
        raise ValidationError("Indica el beneficiario proporcionado por el proveedor.")

    try:
        clave_idempotencia = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError("Clave de reintento no válida.") from exc
    importe = _importe_verificado(importe, "Importe solicitado")
    if importe <= 0 or importe > orden.total_autorizado:
        raise ValidationError("El importe debe ser positivo y no exceder lo autorizado.")

    # Comprobar primero idempotencia para aceptar reintentos aunque la orden cambió de estado.
    existente = SolicitudPagoCompra.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        if nuevo and (
            existente.orden_id != orden.pk
            or existente.importe != importe
            or existente.solicitada_por_id != usuario.pk
            or existente.concepto_transferencia != (concepto or "").strip()
            or existente.observaciones != (observaciones or "")
            or existente.instrucciones_vencen_en != vencimiento
        ):
            raise ValidationError("La clave de reintento ya fue utilizada con otra solicitud de pago.")
        if existente.orden_id != orden.pk:
            raise ValidationError("La clave de reintento corresponde a otra orden.")
        return existente, False

    if orden.estado not in {OrdenCompra.Estado.PREPARACION, OrdenCompra.Estado.PAGO_SOLICITADO}:
        raise ValidationError("La orden ya no admite nuevas solicitudes de pago.")
    solicitado = orden.solicitudes_pago.exclude(
        estado__in=[SolicitudPagoCompra.Estado.DEVUELTA, SolicitudPagoCompra.Estado.RECHAZADA]
    ).aggregate(total=Sum("importe"))["total"] or Decimal("0")
    if solicitado + importe > orden.total_autorizado:
        raise ValidationError("Las solicitudes de pago acumuladas exceden el total autorizado.")

    # La columna histórica sigue siendo NOT NULL. Para el flujo nuevo se guarda
    # exclusivamente el nombre del proveedor de la orden como dato de compatibilidad.
    # Nunca se persiste beneficiario ni información bancaria recibida del cliente.
    beneficiario_guardado = orden.proveedor.nombre if nuevo else beneficiario.strip()
    datos_guardados = "" if nuevo else (datos_enmascarados or "")
    solicitud = SolicitudPagoCompra.objects.create(
        orden=orden, importe=importe, moneda=orden.moneda,
        beneficiario=beneficiario_guardado,
        datos_bancarios_enmascarados=datos_guardados,
        concepto_transferencia=(concepto or "").strip(),
        instrucciones_vencen_en=vencimiento, observaciones=observaciones,
        solicitada_por=usuario, clave_idempotencia=clave_idempotencia,
        instrucciones_documento=instrucciones_documento,
    )
    orden.estado = OrdenCompra.Estado.PAGO_SOLICITADO
    orden.save(update_fields=["estado", "actualizado_en"])
    HistorialAdquisicionCompra.objects.create(
        orden=orden, accion="PAGO_SOLICITADO",
        descripcion="Compras solicitó el pago externo.", actor=usuario,
        metadatos={"importe": str(importe), "moneda": orden.moneda,
                   "adjudicacion_id": orden.adjudicacion_id},
    )
    transaction.on_commit(lambda: crear_notificacion_sistema(
        titulo="Solicitud de pago de compra",
        mensaje=f"{usuario.get_full_name().strip() or usuario.username} solicitó el pago de {orden.folio}.",
        modulo_origen="COMPRAS", modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino=reverse("direccion:solicitud_pago_compra_detalle", args=[solicitud.pk]) + "?embed=1",
        referencia_modelo="compras.SolicitudPagoCompra", referencia_id=solicitud.pk,
    ))
    return solicitud, True


@transaction.atomic
def registrar_pago_externo(*, solicitud_id, usuario, estado, importe, fecha_pago, referencia, comprobante, observaciones="", clave_idempotencia=None):
    """Dirección informa un pago externo; no ejecuta transferencias."""
    if not usuario_tiene_permiso(usuario, "DIRECCION", "registrar_pago"):
        raise PermissionDenied
    solicitud = SolicitudPagoCompra.objects.select_for_update().select_related(
        "orden", "solicitada_por",
    ).get(pk=solicitud_id)
    nuevo = bool(solicitud.orden.adjudicacion_id)
    try:
        clave_idempotencia = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError("Clave de reintento no válida.") from exc

    # La repetición de un pago completado debe devolver el evento previo antes
    # de validar el estado PAGADA. Una clave ajena nunca puede cruzar solicitudes.
    existente = PagoExternoCompra.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        if existente.solicitud_pago_id != solicitud.pk:
            raise ValidationError("La clave de reintento corresponde a otro pago.")
        if nuevo and (
            existente.estado != estado
            or existente.importe != _importe_verificado(importe, "Importe del pago")
            or existente.referencia_operacion != (referencia or "").strip()
            or existente.registrado_por_id != usuario.pk
            or existente.fecha_pago != fecha_pago
            or existente.observaciones != (observaciones or "")
        ):
            raise ValidationError("La clave de reintento ya fue utilizada con otro pago.")
        return existente, False

    if solicitud.estado not in {
        SolicitudPagoCompra.Estado.PENDIENTE,
        SolicitudPagoCompra.Estado.EN_VERIFICACION,
    }:
        raise ValidationError("La solicitud ya no admite nuevos pagos reportados.")
    importe = _importe_verificado(importe, "Importe del pago")
    acumulado = solicitud.pagos_reportados.exclude(
        estado=PagoExternoCompra.Estado.RECHAZADO,
    ).aggregate(total=Sum("importe"))["total"] or Decimal("0")
    if importe <= 0 or acumulado + importe > solicitud.importe or solicitud.moneda != solicitud.orden.moneda:
        raise ValidationError("El pago acumulado no puede exceder el importe solicitado.")
    if not comprobante:
        raise ValidationError("Adjunta el comprobante del sistema bancario externo.")
    if estado not in PagoExternoCompra.Estado.values:
        raise ValidationError("Estado del pago no válido.")
    pago = PagoExternoCompra.objects.create(
        clave_idempotencia=clave_idempotencia,
        solicitud_pago=solicitud, estado=estado, importe=importe, moneda=solicitud.moneda,
        fecha_pago=fecha_pago, referencia_operacion=(referencia or "").strip(),
        comprobante=comprobante, observaciones=observaciones, registrado_por=usuario,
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
    HistorialAdquisicionCompra.objects.create(
        orden=solicitud.orden, accion="TRANSFERENCIA_REPORTADA",
        descripcion="Dirección registró una operación efectuada externamente.", actor=usuario,
        metadatos={"importe": str(importe), "moneda": solicitud.moneda,
                   "adjudicacion_id": solicitud.orden.adjudicacion_id},
    )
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


AVISO_PEDIDO_ESPERADO_ALMACEN = "COMPRA_PEDIDO_ESPERADO_ALMACEN"


def avisar_pedido_confirmado_almacen(*, orden, confirmacion):
    """Preavisa de una compra confirmada; NO crea recepción ni existencias.

    Es idempotente por orden y funciona también para pedidos que ya estaban
    confirmados antes de incorporar esta integración.
    """
    if not confirmacion.pedido_confirmado or orden.estado == OrdenCompra.Estado.CANCELADA:
        return None, False
    fecha_estimada = confirmacion.entrega_estimada
    # El formulario HTML entrega una cadena ISO: Django la persiste como
    # DateField, pero la instancia en memoria conserva la cadena del POST.
    if isinstance(fecha_estimada, str):
        fecha_estimada = parse_date(fecha_estimada)
    fecha = fecha_estimada.strftime("%d/%m/%Y") if fecha_estimada else "por confirmar"
    partidas = list(orden.partidas.order_by("pk"))
    resumen = "; ".join(
        f"{partida.cantidad:g} {partida.unidad} de {partida.descripcion}"
        for partida in partidas[:4]
    )
    if len(partidas) > 4:
        resumen += "; y otras partidas"
    ids_almacen = {
        destino.get("almacen_id")
        for partida in partidas for destino in (partida.destino_snapshot or [])
        if isinstance(destino, dict) and destino.get("almacen_id")
    }
    if ids_almacen:
        from apps.almacen.models import AlmacenFisico
        destinos = ", ".join(sorted(
            str(a) for a in AlmacenFisico.objects.filter(pk__in=ids_almacen)
        ))
    else:
        destinos = "por confirmar"
    numero = (confirmacion.numero_pedido_externo or "").strip()
    referencia = f" Pedido del proveedor: {numero}." if numero else ""
    despachos = list(orden.envios.filter(estado__in=[
        EnvioOrdenCompra.Estado.ENVIADO, EnvioOrdenCompra.Estado.ENTREGA_REPORTADA,
    ]).order_by('pk').values_list('guia', flat=True))
    seguimiento = (f" Envíos reportados: {len(despachos)}." if despachos else "")
    return notificar_evento_flujo(
        evento=AVISO_PEDIDO_ESPERADO_ALMACEN,
        referencia_id=orden.pk,
        titulo=f"Mercancía próxima a llegar · {orden.folio}",
        mensaje=(
            f"Compras confirmó el pedido de {orden.proveedor.nombre}. "
            f"Entrega estimada: {fecha}.{referencia}{seguimiento} "
            f"Destino previsto: {destinos or 'por confirmar'}. "
            f"Material esperado: {resumen or 'ver orden de compra'}. "
            "Almacén debe estar atento. Todavía NO es una recepción física ni una entrada a inventario."
        ),
        modulo_origen="COMPRAS",
        modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        url_destino=reverse("almacen:paqueteria") + "?embed=1#proximas-entregas",
        tab_id="almacen-paqueteria",
        tab_title="Paquetería · Próximas entregas",
        tab_icon="bi-box-seam",
        reactivar_si_resuelta=True,
    )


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
    confirmado_antes = confirmacion.pedido_confirmado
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
    if pedido_resultante:
        # Crear/actualizar en la misma transacción, nunca antes de guardar el pedido.
        # Reintentos no duplican el aviso. También cubre confirmaciones previas
        # que todavía no tenían prealerta.
        avisar_pedido_confirmado_almacen(orden=orden, confirmacion=confirmacion)
    elif confirmado_antes:
        resolver_evento_flujo(
            evento=AVISO_PEDIDO_ESPERADO_ALMACEN,
            referencia_id=orden.pk,
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        )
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
def confirmar_compra_y_despacho(*, orden_id, usuario, despachado, cantidades=None,
                                  saldos_vistos=None, numero_pedido=None,
                                  entrega_estimada=None, paqueteria='', guia='',
                                  enlace_rastreo='', observaciones='', evidencia=None):
    """Una operación de Compras; no reporta transferencias ni recepciones físicas.

    La orden se bloquea antes de comparar saldos. Una pestaña desactualizada o
    una repetición del POST no puede convertir un envío parcial en dos envíos.
    Se conservan los límites acumulados del servicio de logística existente.
    """
    if not usuario_tiene_permiso(usuario, 'COMPRAS', 'editar'):
        raise PermissionDenied
    orden = OrdenCompra.objects.select_for_update().get(pk=orden_id)
    if orden.estado == OrdenCompra.Estado.CANCELADA:
        raise ValidationError('La orden está cancelada.')
    if not PagoExternoCompra.objects.filter(solicitud_pago__orden=orden,
            estado__in=[PagoExternoCompra.Estado.REPORTADO,
                        PagoExternoCompra.Estado.EN_VERIFICACION]).exists():
        raise ValidationError('Dirección todavía no ha reportado el pago.')
    confirmacion = ConfirmacionProveedorCompra.objects.filter(orden=orden).first()
    if not despachado and (orden.envios.exists() or (confirmacion and confirmacion.pedido_confirmado)):
        raise ValidationError('El pedido ya está confirmado. No se vuelve a registrar esa etapa.')
    fecha = forms.DateField(required=False, input_formats=['%Y-%m-%d']).clean(entrega_estimada)
    numero = forms.CharField(required=False, max_length=180).clean(numero_pedido)
    paqueteria = forms.CharField(required=False, max_length=120).clean(paqueteria)
    guia = forms.CharField(required=False, max_length=180).clean(guia)
    enlace = forms.URLField(required=False, max_length=200).clean(enlace_rastreo)
    if enlace and not enlace.lower().startswith(('https://','http://')):
        raise ValidationError('El enlace de rastreo debe ser HTTP o HTTPS.')
    if evidencia:
        validar_documento_cotizacion_proveedor(evidencia)
    partidas_envio = []
    if despachado:
        pendientes = {}
        for partida in orden.partidas.order_by('pk'):
            enviada = partida.partidas_envio.aggregate(total=Sum('cantidad_enviada'))['total'] or Decimal('0')
            saldo = partida.cantidad - enviada
            if saldo > 0:
                pendientes[partida.pk] = (partida, saldo)
        if not pendientes or set(cantidades or {}) != set(pendientes) or set(saldos_vistos or {}) != set(pendientes):
            raise ValidationError('Las partidas pendientes cambiaron. Actualiza la orden antes de registrar otro envío.')
        for pk, (partida, saldo) in pendientes.items():
            visto = _cantidad_verificada(saldos_vistos[pk], 'Saldo mostrado')
            enviada = _cantidad_verificada(cantidades[pk], 'Cantidad enviada')
            if visto != saldo:
                raise ValidationError('Ya cambió el saldo de la orden. Revisa los envíos registrados; no se duplicó el envío.')
            if enviada > saldo:
                raise ValidationError('La cantidad enviada excede el saldo de la partida.')
            if enviada:
                partidas_envio.append((partida, enviada, Decimal('0')))
        if not partidas_envio:
            raise ValidationError('Indica al menos una cantidad efectivamente despachada.')
    # Una confirmación ya válida no se vuelve a registrar por cada paquete.
    # Solo actualizamos los datos del pedido si el usuario aporta cambios.
    confirmar = (not confirmacion or not confirmacion.pago_reconocido
                 or not confirmacion.pedido_confirmado
                 or (numero and numero != confirmacion.numero_pedido_externo)
                 or (fecha and fecha != confirmacion.entrega_estimada))
    if confirmar:
        confirmacion = confirmar_proveedor(
            orden_id=orden.pk, usuario=usuario, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido=numero or None,
            entrega_estimada=fecha if fecha else None,
            incidencia=observaciones if not despachado and observaciones else None,
            evidencia=evidencia if not despachado else None,
        )
    if not despachado:
        return confirmacion, None
    envio = registrar_envio(orden_id=orden.pk, usuario=usuario,
        estado=EnvioOrdenCompra.Estado.ENVIADO, partidas=partidas_envio,
        paqueteria=paqueteria, guia=guia, enlace_rastreo=enlace,
        entrega_estimada=fecha, observaciones=observaciones,
        evidencia=evidencia if evidencia else '')
    # El preaviso existente se actualiza en la misma transacción.
    avisar_pedido_confirmado_almacen(orden=orden, confirmacion=confirmacion)
    return confirmacion, envio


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
