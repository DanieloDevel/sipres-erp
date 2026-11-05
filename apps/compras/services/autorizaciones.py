import hashlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import EventoOperativo, NotificacionSistema
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo, registrar_politica_evento
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    ComparativoCompra, CotizacionProveedor, DelegacionAutorizacionCompra,
    EvidenciaAutorizacionCompra, HistorialAutorizacionCompra,
    PartidaCotizacionProveedor, PartidaSolicitudCompra,
    SeleccionPropuestaCompra, SolicitudAutorizacionCompra, redondear_moneda,
)


registrar_politica_evento(
    "AUTORIZACION_COMPRA_ENVIADA",
    referencias=("solicitud_id", "comparativo_id", "autorizacion_id"),
    metadatos=("version", "huella"),
)
registrar_politica_evento(
    "AUTORIZACION_COMPRA_DECIDIDA",
    referencias=("solicitud_id", "autorizacion_id", "delegacion_id"),
    metadatos=("decision", "version"),
)
registrar_politica_evento(
    "AUTORIZACION_COMPRA_DELEGADA",
    referencias=("autorizacion_id", "delegado_id"),
    metadatos=("monto_limite", "moneda_limite"),
)


def _decimal(valor):
    return str(redondear_moneda(valor))


def _huella(snapshot):
    contenido = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(contenido.encode("utf-8")).hexdigest()


def construir_snapshot_autorizacion(comparativo):
    from .alcances import cantidades_autorizadas

    selecciones = list(
        comparativo.selecciones.select_related(
            "partida_solicitud", "oferta__cotizacion__proveedor",
        ).prefetch_related("oferta__cotizacion__partidas", "oferta__cotizacion__documentos")
        .order_by("partida_solicitud__orden", "pk")
    )
    partidas = list(comparativo.solicitud.partidas.filter(
        estado_revision=PartidaSolicitudCompra.EstadoRevision.PROCEDE,
    ).order_by("orden", "pk"))
    limites = cantidades_autorizadas(comparativo.solicitud)
    if limites is not None:
        partidas = [partida for partida in partidas if limites.get(partida.pk, Decimal("0")) > 0]
    if not partidas or {s.partida_solicitud_id for s in selecciones} != {p.pk for p in partidas}:
        raise ValidationError("El comparativo no contiene una selección válida para cada partida que procede.")

    por_cotizacion = defaultdict(list)
    for seleccion in selecciones:
        oferta = seleccion.oferta
        cotizacion = oferta.cotizacion
        seleccion.full_clean()
        cantidad_objetivo = (
            limites[seleccion.partida_solicitud_id]
            if limites is not None else seleccion.partida_solicitud.cantidad_solicitada
        )
        if seleccion.cantidad != cantidad_objetivo:
            raise ValidationError(
                f"La partida {seleccion.partida_solicitud.orden} "
                f"({seleccion.partida_solicitud.descripcion_snapshot}) no cubre "
                "la cantidad requerida."
            )
        if not oferta.seleccionable or not cotizacion.comparabilidad_completa:
            raise ValidationError(
                f"La oferta de {cotizacion.proveedor.nombre} para la partida "
                f"{seleccion.partida_solicitud.orden} no tiene costos confirmados "
                "o conserva una validación técnica pendiente."
            )
        por_cotizacion[cotizacion.pk].append(seleccion)

    totales = defaultdict(lambda: Decimal("0"))
    grupos, lineas, documentos = [], [], {}
    for selecciones_cotizacion in por_cotizacion.values():
        cotizacion = selecciones_cotizacion[0].oferta.cotizacion
        ids_seleccionados = {s.oferta_id for s in selecciones_cotizacion}
        ids_cotizacion = set(cotizacion.partidas.values_list("pk", flat=True))
        seleccion_completa = ids_seleccionados == ids_cotizacion
        if seleccion_completa:
            total_grupo = cotizacion.total_final
        else:
            if cotizacion.tiene_ajustes_globales:
                ajustes = []
                if cotizacion.descuento:
                    ajustes.append("descuento")
                if cotizacion.costo_envio:
                    ajustes.append("envío")
                if cotizacion.otros_costos:
                    ajustes.append("otros costos")
                referencia = cotizacion.referencia or f"cotización #{cotizacion.pk}"
                raise ValidationError(
                    f"La propuesta {referencia} de {cotizacion.proveedor.nombre} "
                    f"se seleccionó parcialmente y contiene ajustes globales: "
                    f"{', '.join(ajustes)}. Solicita al proveedor una propuesta para el "
                    "subconjunto elegido o registra una distribución documentada "
                    "y autorizada antes de continuar."
                )
            subtotal = sum(
                (s.cantidad * s.oferta.precio_unitario for s in selecciones_cotizacion),
                Decimal("0"),
            )
            total_grupo = subtotal
            if cotizacion.tratamiento_iva == CotizacionProveedor.TratamientoIVA.ADICIONAL:
                total_grupo += redondear_moneda(subtotal * cotizacion.tasa_iva / Decimal("100"))
            total_grupo = redondear_moneda(total_grupo)
        totales[cotizacion.moneda] += total_grupo
        grupos.append({
            "cotizacion_id": cotizacion.pk,
            "proveedor_id": cotizacion.proveedor_id,
            "proveedor": cotizacion.proveedor.nombre,
            "referencia": cotizacion.referencia,
            "moneda": cotizacion.moneda,
            "tratamiento_iva": cotizacion.tratamiento_iva,
            "tasa_iva": str(cotizacion.tasa_iva),
            "descuento": _decimal(cotizacion.descuento),
            "envio": _decimal(cotizacion.costo_envio),
            "tratamiento_iva_envio": cotizacion.tratamiento_iva_envio,
            "otros_costos": _decimal(cotizacion.otros_costos),
            "tratamiento_iva_otros": cotizacion.tratamiento_iva_otros,
            "total_presentado": _decimal(total_grupo),
            "seleccion_completa": seleccion_completa,
            "condiciones_comerciales": cotizacion.condiciones_comerciales,
            "version_edicion": cotizacion.version_edicion,
        })
        for documento in cotizacion.documentos.all():
            documentos[documento.pk] = {
                "id": documento.pk, "nombre": documento.nombre or documento.archivo.name.rsplit("/", 1)[-1],
            }
        for seleccion in selecciones_cotizacion:
            oferta = seleccion.oferta
            lineas.append({
                "seleccion_id": seleccion.pk,
                "cotizacion_id": cotizacion.pk,
                "partida_solicitud_id": seleccion.partida_solicitud_id,
                "orden": seleccion.partida_solicitud.orden,
                "descripcion_solicitada": seleccion.partida_solicitud.descripcion_snapshot,
                "descripcion_ofertada": oferta.descripcion_ofertada,
                "proveedor": cotizacion.proveedor.nombre,
                "cantidad": str(seleccion.cantidad),
                "unidad": seleccion.partida_solicitud.unidad_snapshot,
                "precio_unitario": str(oferta.precio_unitario),
                "subtotal": _decimal(seleccion.cantidad * oferta.precio_unitario),
                "moneda": cotizacion.moneda,
                "es_alternativa": oferta.es_alternativa,
                "estado_tecnico": oferta.estado_tecnico,
                "justificacion": seleccion.justificacion,
            })
    snapshot = {
        "solicitud_id": comparativo.solicitud_id,
        "folio_solicitud": comparativo.solicitud.folio,
        "comparativo_id": comparativo.pk,
        "selecciones": lineas,
        "propuestas": sorted(grupos, key=lambda item: item["cotizacion_id"]),
        "evidencias": sorted(documentos.values(), key=lambda item: item["id"]),
        "totales_por_moneda": {moneda: _decimal(total) for moneda, total in sorted(totales.items())},
    }
    return snapshot, _huella(snapshot), documentos


def snapshot_vigente(autorizacion):
    if autorizacion.comparativo.estado != ComparativoCompra.Estado.PREPARADO:
        return False
    try:
        _, huella, _ = construir_snapshot_autorizacion(autorizacion.comparativo)
    except ValidationError:
        return False
    return huella == autorizacion.huella_snapshot


@transaction.atomic
def enviar_autorizacion(*, comparativo_id, usuario, observaciones, clave_idempotencia):
    comparativo = ComparativoCompra.objects.select_for_update().select_related("solicitud").get(pk=comparativo_id)
    if comparativo.solicitud.flujo_comercial_version == "ALCANCE_V1":
        raise ValidationError(
            "La autorización económica de ALCANCE_V1 requiere adjudicación previa de Dirección."
        )
    if comparativo.estado != ComparativoCompra.Estado.PREPARADO:
        raise ValidationError("El comparativo debe estar preparado antes de solicitar autorización.")
    existente = SolicitudAutorizacionCompra.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        if existente.comparativo_id != comparativo.pk or existente.solicitada_por_id != usuario.pk:
            raise ValidationError("La referencia del envío ya corresponde a otra operación.")
        return existente, False
    if comparativo.autorizaciones.filter(estado=SolicitudAutorizacionCompra.Estado.PENDIENTE).exists():
        raise ValidationError("Este comparativo ya tiene una autorización pendiente.")
    snapshot, huella, documentos = construir_snapshot_autorizacion(comparativo)
    if comparativo.autorizaciones.filter(huella_snapshot=huella).exists():
        raise ValidationError("Esta versión económica ya fue presentada a Dirección.")
    version = (comparativo.autorizaciones.aggregate(maximo=Max("version"))["maximo"] or 0) + 1
    autorizacion = SolicitudAutorizacionCompra.objects.create(
        comparativo=comparativo, version=version, clave_idempotencia=clave_idempotencia,
        snapshot_economico=snapshot, huella_snapshot=huella,
        totales_por_moneda=snapshot["totales_por_moneda"],
        observaciones_solicitud=(observaciones or "").strip(), solicitada_por=usuario,
    )
    EvidenciaAutorizacionCompra.objects.bulk_create([
        EvidenciaAutorizacionCompra(autorizacion=autorizacion, documento_id=documento_id)
        for documento_id in documentos
    ])
    HistorialAutorizacionCompra.objects.create(
        autorizacion=autorizacion, accion=HistorialAutorizacionCompra.Accion.ENVIADA,
        estado_anterior="", estado_nuevo=autorizacion.estado, actor=usuario,
        observaciones=autorizacion.observaciones_solicitud, huella_snapshot=huella,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="AUTORIZACION_COMPRA_ENVIADA", resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se presentó un comparativo de compra para autorización económica.",
        entidad_tipo="compras.SolicitudAutorizacionCompra", entidad_id=autorizacion.pk,
        entidad_etiqueta=autorizacion.folio, actor=usuario,
        referencias={"solicitud_id": comparativo.solicitud_id, "comparativo_id": comparativo.pk, "autorizacion_id": autorizacion.pk},
        metadatos={"version": version, "huella": huella}, origen=EventoOperativo.Origen.WEB,
    )
    transaction.on_commit(lambda: crear_notificacion_sistema(
        titulo="Autorización de compra pendiente",
        mensaje=f"{autorizacion.folio} requiere decisión de Dirección.",
        modulo_origen="COMPRAS", modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        url_destino=reverse("direccion:autorizacion_compra_detalle", args=[autorizacion.pk]) + "?embed=1",
        tab_id=f"direccion-autorizacion-compra-{autorizacion.pk}", tab_title=f"Dirección - {autorizacion.folio}",
        tab_icon="bi-cash-coin", referencia_modelo="compras.SolicitudAutorizacionCompra",
        referencia_id=autorizacion.pk,
    ))
    return autorizacion, True


def _delegacion_vigente(autorizacion, usuario):
    delegacion = autorizacion.delegaciones.select_for_update().filter(
        delegado=usuario, estado=DelegacionAutorizacionCompra.Estado.ACTIVA,
    ).order_by("-pk").first()
    if delegacion and delegacion.vence_en and delegacion.vence_en <= timezone.now():
        delegacion.estado = DelegacionAutorizacionCompra.Estado.VENCIDA
        delegacion.save(update_fields=["estado"])
        return None
    return delegacion


@transaction.atomic
def decidir_autorizacion(*, autorizacion_id, usuario, decision, observaciones=""):
    autorizacion = SolicitudAutorizacionCompra.objects.select_for_update().select_related(
        "comparativo__solicitud", "solicitada_por",
    ).get(pk=autorizacion_id)
    if autorizacion.estado != SolicitudAutorizacionCompra.Estado.PENDIENTE:
        raise ValidationError("La solicitud ya no está pendiente de decisión.")
    es_direccion = usuario_tiene_permiso(usuario, "DIRECCION", "autorizar")
    delegacion = None if es_direccion else _delegacion_vigente(autorizacion, usuario)
    if not es_direccion and (
        not delegacion or not usuario_tiene_permiso(usuario, "COMPRAS", "autorizar")
    ):
        raise PermissionDenied("No existe una delegación vigente para esta autorización.")
    if not snapshot_vigente(autorizacion):
        raise ValidationError("La propuesta económica cambió desde su presentación y requiere una nueva autorización.")
    estados = {
        "AUTORIZAR": SolicitudAutorizacionCompra.Estado.AUTORIZADA,
        "RECHAZAR": SolicitudAutorizacionCompra.Estado.RECHAZADA,
        "DEVOLVER": SolicitudAutorizacionCompra.Estado.DEVUELTA,
    }
    if decision not in estados:
        raise ValidationError("La decisión no es válida.")
    observaciones = (observaciones or "").strip()
    if decision in {"RECHAZAR", "DEVOLVER"} and not observaciones:
        raise ValidationError("Indica el motivo de la decisión.")
    if delegacion and delegacion.monto_limite is not None:
        totales = autorizacion.totales_por_moneda
        if len(totales) != 1 or delegacion.moneda_limite not in totales:
            raise ValidationError("Los importes no corresponden a la moneda y alcance de la delegación.")
        if Decimal(totales[delegacion.moneda_limite]) > delegacion.monto_limite:
            raise ValidationError("El importe excede el límite de la delegación.")
    anterior = autorizacion.estado
    autorizacion.estado = estados[decision]
    autorizacion.decidida_por = usuario
    autorizacion.decidida_en = timezone.now()
    autorizacion.decision_observaciones = observaciones
    autorizacion.save(update_fields=["estado", "decidida_por", "decidida_en", "decision_observaciones", "actualizado_en"])
    if delegacion:
        delegacion.estado = DelegacionAutorizacionCompra.Estado.UTILIZADA
        delegacion.save(update_fields=["estado"])
    accion = {
        "AUTORIZAR": HistorialAutorizacionCompra.Accion.AUTORIZADA,
        "RECHAZAR": HistorialAutorizacionCompra.Accion.RECHAZADA,
        "DEVOLVER": HistorialAutorizacionCompra.Accion.DEVUELTA,
    }[decision]
    HistorialAutorizacionCompra.objects.create(
        autorizacion=autorizacion, accion=accion, estado_anterior=anterior,
        estado_nuevo=autorizacion.estado, actor=usuario, observaciones=observaciones,
        huella_snapshot=autorizacion.huella_snapshot,
    )
    registrar_evento_operativo(
        modulo="DIRECCION", accion="AUTORIZACION_COMPRA_DECIDIDA", resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se registró una decisión económica sobre una solicitud de compra.",
        entidad_tipo="compras.SolicitudAutorizacionCompra", entidad_id=autorizacion.pk,
        entidad_etiqueta=autorizacion.folio, actor=usuario,
        referencias={"solicitud_id": autorizacion.comparativo.solicitud_id, "autorizacion_id": autorizacion.pk, "delegacion_id": delegacion.pk if delegacion else None},
        metadatos={"decision": decision, "version": autorizacion.version}, origen=EventoOperativo.Origen.WEB,
    )
    nombre_actor = usuario.get_full_name().strip() or usuario.username
    verbo_decision = {
        "AUTORIZAR": "autorizó",
        "RECHAZAR": "rechazó",
        "DEVOLVER": "devolvió para ajustes",
    }[decision]
    via_delegacion = " mediante delegación específica de Dirección" if delegacion else ""
    mensaje_decision = (
        f"{nombre_actor} {verbo_decision} {autorizacion.folio}"
        f"{via_delegacion}."
    )
    transaction.on_commit(lambda: crear_notificacion_sistema(
        titulo=f"Autorización de compra {autorizacion.get_estado_display().lower()}",
        mensaje=mensaje_decision,
        modulo_origen="DIRECCION", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA, usuario_destino=autorizacion.solicitada_por,
        url_destino=reverse("compras:autorizacion_detalle", args=[autorizacion.pk]) + "?embed=1",
        tab_id=f"compras-autorizacion-{autorizacion.pk}", tab_title=f"Compras - {autorizacion.folio}",
        tab_icon="bi-patch-check", referencia_modelo="compras.SolicitudAutorizacionCompra",
        referencia_id=autorizacion.pk,
    ))
    return autorizacion


@transaction.atomic
def delegar_autorizacion(*, autorizacion_id, delegante, delegado, alcance, vence_en=None, monto_limite=None, moneda_limite=""):
    autorizacion = SolicitudAutorizacionCompra.objects.select_for_update().get(pk=autorizacion_id)
    if autorizacion.estado != SolicitudAutorizacionCompra.Estado.PENDIENTE:
        raise ValidationError("Solo se delegan solicitudes pendientes.")
    if not usuario_tiene_permiso(delegante, "DIRECCION", "autorizar"):
        raise PermissionDenied
    if not usuario_tiene_permiso(delegado, "COMPRAS", "autorizar"):
        raise ValidationError("El delegado debe tener autorización institucional de Compras activa.")
    if delegado.pk == delegante.pk:
        raise ValidationError("Dirección no necesita delegarse a sí misma esta decisión.")
    activas = autorizacion.delegaciones.select_for_update().filter(estado=DelegacionAutorizacionCompra.Estado.ACTIVA)
    if activas.exists():
        raise ValidationError("La operación ya tiene una delegación activa; revócala antes de sustituirla.")
    moneda_limite = (moneda_limite or "").strip().upper()
    if vence_en and vence_en <= timezone.now():
        raise ValidationError("El vencimiento de la delegación debe ser futuro.")
    if monto_limite is not None and (monto_limite < 0 or len(moneda_limite) != 3):
        raise ValidationError("Indica un límite no negativo y una moneda válida.")
    delegacion = DelegacionAutorizacionCompra.objects.create(
        autorizacion=autorizacion, delegante=delegante, delegado=delegado,
        alcance=(alcance or "").strip(), vence_en=vence_en,
        monto_limite=monto_limite, moneda_limite=moneda_limite,
    )
    HistorialAutorizacionCompra.objects.create(
        autorizacion=autorizacion, accion=HistorialAutorizacionCompra.Accion.DELEGADA,
        estado_anterior=autorizacion.estado, estado_nuevo=autorizacion.estado,
        actor=delegante, observaciones=delegacion.alcance,
        huella_snapshot=autorizacion.huella_snapshot,
    )
    crear_notificacion_sistema(
        titulo="Autorización de compra delegada",
        mensaje=f"Dirección delegó específicamente la decisión de {autorizacion.folio}.",
        modulo_origen="DIRECCION", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA, usuario_destino=delegado,
        url_destino=reverse("direccion:autorizacion_compra_detalle", args=[autorizacion.pk]) + "?embed=1",
        tab_id=f"direccion-autorizacion-compra-{autorizacion.pk}", tab_title=f"Autorización delegada - {autorizacion.folio}",
        tab_icon="bi-person-check", referencia_modelo="compras.DelegacionAutorizacionCompra",
        referencia_id=delegacion.pk,
    )
    return delegacion


@transaction.atomic
def revocar_delegacion(*, delegacion_id, autorizacion_id, usuario):
    delegacion = DelegacionAutorizacionCompra.objects.select_for_update().select_related("autorizacion").get(
        pk=delegacion_id, autorizacion_id=autorizacion_id,
    )
    if not usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        raise PermissionDenied
    if delegacion.estado != DelegacionAutorizacionCompra.Estado.ACTIVA:
        raise ValidationError("La delegación ya no está activa.")
    delegacion.estado = DelegacionAutorizacionCompra.Estado.REVOCADA
    delegacion.revocada_por = usuario
    delegacion.revocada_en = timezone.now()
    delegacion.save(update_fields=["estado", "revocada_por", "revocada_en"])
    HistorialAutorizacionCompra.objects.create(
        autorizacion=delegacion.autorizacion,
        accion=HistorialAutorizacionCompra.Accion.DELEGACION_REVOCADA,
        estado_anterior=delegacion.autorizacion.estado,
        estado_nuevo=delegacion.autorizacion.estado, actor=usuario,
        observaciones="Delegación revocada.", huella_snapshot=delegacion.autorizacion.huella_snapshot,
    )
    return delegacion


@transaction.atomic
def invalidar_autorizaciones_pendientes(*, comparativo, usuario, motivo):
    pendientes = list(comparativo.autorizaciones.select_for_update().filter(
        estado=SolicitudAutorizacionCompra.Estado.PENDIENTE,
    ))
    for autorizacion in pendientes:
        autorizacion.estado = SolicitudAutorizacionCompra.Estado.DEVUELTA
        autorizacion.decidida_por = usuario
        autorizacion.decidida_en = timezone.now()
        autorizacion.decision_observaciones = motivo
        autorizacion.save(update_fields=["estado", "decidida_por", "decidida_en", "decision_observaciones", "actualizado_en"])
        HistorialAutorizacionCompra.objects.create(
            autorizacion=autorizacion, accion=HistorialAutorizacionCompra.Accion.INVALIDADA,
            estado_anterior=SolicitudAutorizacionCompra.Estado.PENDIENTE,
            estado_nuevo=SolicitudAutorizacionCompra.Estado.DEVUELTA,
            actor=usuario, observaciones=motivo, huella_snapshot=autorizacion.huella_snapshot,
        )
    return len(pendientes)
