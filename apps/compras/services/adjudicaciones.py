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
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    AdjudicacionCompra, AdjudicacionOfertaCompra, CandidatoOfertaCompra,
    ComparativoCompra, CotizacionProveedor, DelegacionAdjudicacionCompra,
    HistorialAdjudicacionCompra, PresentacionCandidatosCompra, redondear_moneda,
)


registrar_politica_evento(
    "ADJUDICACION_COMPRA_GUARDADA",
    referencias=("solicitud_id", "presentacion_id", "adjudicacion_id"),
    metadatos=("version", "ganadores"),
)
registrar_politica_evento(
    "ADJUDICACION_COMPRA_RECHAZADA",
    referencias=("solicitud_id", "presentacion_id", "adjudicacion_id"),
    metadatos=("version",),
)
registrar_politica_evento(
    "ADJUDICACION_COMPRA_DELEGADA",
    referencias=("adjudicacion_id", "delegado_id"),
    metadatos=("vence_en",),
)
registrar_politica_evento(
    "ADJUDICACION_COMPRA_AUTORIZADA",
    referencias=("solicitud_id", "presentacion_id", "adjudicacion_id", "delegacion_id"),
    metadatos=("version", "huella"),
)


def _huella(valor):
    serializado = json.dumps(valor, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serializado.encode("utf-8")).hexdigest()


def _uuid(valor):
    try:
        return uuid.UUID(str(valor))
    except (TypeError, ValueError, AttributeError):
        raise ValidationError("La clave de reintento no es válida.")


def _delegacion_vigente(adjudicacion, usuario):
    delegacion = adjudicacion.delegaciones.select_for_update().filter(
        delegado=usuario, estado=DelegacionAdjudicacionCompra.Estado.ACTIVA,
    ).order_by("-pk").first()
    if delegacion and delegacion.vence_en and delegacion.vence_en <= timezone.now():
        delegacion.estado = DelegacionAdjudicacionCompra.Estado.VENCIDA
        delegacion.save(update_fields=["estado"])
        return None
    return delegacion


def _autorizar_actor(adjudicacion, usuario):
    if usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        return None
    if adjudicacion.presentacion.comparativo.solicitud.flujo_comercial_version == "ALCANCE_V1":
        raise PermissionDenied
    delegacion = _delegacion_vigente(adjudicacion, usuario)
    if not delegacion or not usuario_tiene_permiso(usuario, "COMPRAS", "autorizar"):
        raise PermissionDenied
    return delegacion


def puede_decidir_adjudicacion(adjudicacion, usuario):
    if usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        return True
    if adjudicacion.presentacion.comparativo.solicitud.flujo_comercial_version == "ALCANCE_V1":
        return False
    return usuario_tiene_permiso(usuario, "COMPRAS", "autorizar") and adjudicacion.delegaciones.filter(
        delegado=usuario,
        estado=DelegacionAdjudicacionCompra.Estado.ACTIVA,
    ).filter(vence_en__isnull=True).exists() or (
        usuario_tiene_permiso(usuario, "COMPRAS", "autorizar")
        and adjudicacion.delegaciones.filter(
            delegado=usuario, estado=DelegacionAdjudicacionCompra.Estado.ACTIVA,
            vence_en__gt=timezone.now(),
        ).exists()
    )


def _contexto_presentacion(presentacion):
    solicitud = presentacion.comparativo.solicitud
    if solicitud.flujo_comercial_version != "ALCANCE_V1":
        raise ValidationError("La adjudicación nueva solo corresponde al flujo ALCANCE_V1.")
    if presentacion.estado != PresentacionCandidatosCompra.Estado.PRESENTADA:
        raise ValidationError("La presentación ya no está vigente para adjudicación.")
    if presentacion.validacion_alcance.estado != presentacion.validacion_alcance.Estado.AUTORIZADA:
        raise ValidationError("La versión de alcance presentada ya no está vigente.")
    return solicitud


def _lineas_presentadas(presentacion):
    return {
        int(linea["candidato_id"]): linea
        for linea in presentacion.snapshot_candidatos.get("candidatos", [])
    }


def _normalizar_decisiones(presentacion, decisiones, usuario):
    presentadas = _lineas_presentadas(presentacion)
    ids = []
    normalizadas = []
    partidas = set()
    for item in decisiones or []:
        try:
            candidato_id = int(item.get("candidato_id"))
        except (TypeError, ValueError):
            raise ValidationError("Selecciona un candidato válido.")
        linea = presentadas.get(candidato_id)
        if not linea:
            raise ValidationError("Solo puede adjudicarse una oferta incluida en la presentación vigente.")
        partida_id = int(linea["partida_solicitud_id"])
        if partida_id in partidas:
            raise ValidationError("Cada partida admite un solo proveedor ganador.")
        justificacion = (item.get("justificacion") or "").strip()
        if not justificacion:
            raise ValidationError(f"Justifica la adjudicación de la partida {linea['orden']}.")
        partidas.add(partida_id)
        ids.append(candidato_id)
        normalizadas.append((candidato_id, partida_id, linea, justificacion))

    candidatos = {
        candidato.pk: candidato
        for candidato in CandidatoOfertaCompra.objects.select_for_update().filter(
            pk__in=ids, activo=True,
            comparativo=presentacion.comparativo,
            validacion_alcance=presentacion.validacion_alcance,
        ).select_related("oferta__cotizacion__proveedor", "partida_solicitud")
    }
    if set(ids) != set(candidatos):
        raise ValidationError("Uno de los candidatos dejó de estar vigente.")
    resultado = []
    for candidato_id, partida_id, linea, justificacion in normalizadas:
        candidato = candidatos[candidato_id]
        candidato.full_clean()
        if candidato.oferta.cotizacion.version_edicion != linea["cotizacion_version"]:
            raise ValidationError("Una cotización cambió después de ser presentada; debe volver a Compras.")
        cantidad = Decimal(str(linea["cantidad_autorizada"]))
        if cantidad <= 0 or cantidad != Decimal(str(linea["cantidad_autorizada"])):
            raise ValidationError("La cantidad adjudicada debe coincidir con el alcance autorizado.")
        resultado.append((candidato, linea, cantidad, justificacion))
    return resultado


def _reintento(adjudicacion, clave, accion, usuario, huella_operacion):
    historial = HistorialAdjudicacionCompra.objects.filter(clave_idempotencia=clave).first()
    if not historial:
        return None
    if (
        historial.adjudicacion_id != adjudicacion.pk
        or historial.accion != accion
        or historial.actor_id != usuario.pk
        or historial.huella_operacion != huella_operacion
    ):
        raise ValidationError("La clave de reintento corresponde a otra operación.")
    return historial


@transaction.atomic
def guardar_adjudicacion(*, presentacion_id, usuario, decisiones, observaciones, clave_idempotencia):
    clave = _uuid(clave_idempotencia)
    presentacion = PresentacionCandidatosCompra.objects.select_for_update().select_related(
        "comparativo__solicitud", "validacion_alcance",
    ).get(pk=presentacion_id)
    _contexto_presentacion(presentacion)
    adjudicacion, _ = AdjudicacionCompra.objects.select_for_update().get_or_create(
        presentacion=presentacion,
        defaults={
            "validacion_alcance": presentacion.validacion_alcance,
            "version": presentacion.version,
            "preparada_por": usuario,
        },
    )
    _autorizar_actor(adjudicacion, usuario)
    if adjudicacion.estado != AdjudicacionCompra.Estado.EN_PREPARACION:
        raise ValidationError("La adjudicación ya no puede modificarse.")
    normalizadas = _normalizar_decisiones(presentacion, decisiones, usuario)
    payload = {
        "observaciones": (observaciones or "").strip(),
        "decisiones": sorted([
            {"candidato_id": c.pk, "justificacion": j} for c, _, _, j in normalizadas
        ], key=lambda item: item["candidato_id"]),
    }
    huella_operacion = _huella(payload)
    if _reintento(adjudicacion, clave, HistorialAdjudicacionCompra.Accion.BORRADOR, usuario, huella_operacion):
        return adjudicacion, False

    adjudicacion.ganadores.all().delete()
    for candidato, linea, cantidad, justificacion in normalizadas:
        AdjudicacionOfertaCompra.objects.create(
            adjudicacion=adjudicacion,
            partida_solicitud_id=linea["partida_solicitud_id"],
            candidato=candidato, oferta=candidato.oferta,
            proveedor=candidato.oferta.cotizacion.proveedor,
            cantidad=cantidad, precio_unitario=candidato.oferta.precio_unitario,
            moneda=candidato.oferta.cotizacion.moneda,
            justificacion=justificacion, decidida_por=usuario,
        )
    adjudicacion.observaciones_direccion = payload["observaciones"]
    adjudicacion.preparada_por = usuario
    adjudicacion.save(update_fields=["observaciones_direccion", "preparada_por", "actualizado_en"])
    historial = HistorialAdjudicacionCompra.objects.create(
        adjudicacion=adjudicacion, accion=HistorialAdjudicacionCompra.Accion.BORRADOR,
        actor=usuario, observaciones=adjudicacion.observaciones_direccion,
        clave_idempotencia=clave, huella_operacion=huella_operacion,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="ADJUDICACION_COMPRA_GUARDADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Dirección guardó una decisión de adjudicación en preparación.",
        entidad_tipo="compras.AdjudicacionCompra", entidad_id=adjudicacion.pk,
        entidad_etiqueta=adjudicacion.folio, actor=usuario,
        referencias={
            "solicitud_id": presentacion.comparativo.solicitud_id,
            "presentacion_id": presentacion.pk, "adjudicacion_id": adjudicacion.pk,
        },
        metadatos={"version": adjudicacion.version, "ganadores": len(normalizadas)},
        clave_deduplicacion=f"compras:adjudicacion:borrador:{historial.pk}",
        origen=EventoOperativo.Origen.WEB,
    )
    return adjudicacion, True


def construir_snapshot_adjudicacion(adjudicacion):
    presentacion = adjudicacion.presentacion
    _contexto_presentacion(presentacion)
    presentadas = _lineas_presentadas(presentacion)
    ganadores = list(adjudicacion.ganadores.select_related(
        "partida_solicitud", "candidato__oferta__cotizacion__proveedor",
    ).order_by("partida_solicitud__orden", "pk"))
    partidas_requeridas = {
        int(linea["partida_solicitud_id"])
        for linea in presentadas.values()
    }
    if {ganador.partida_solicitud_id for ganador in ganadores} != partidas_requeridas:
        raise ValidationError("Todas las partidas autorizadas deben tener un proveedor ganador.")

    por_cotizacion = defaultdict(list)
    lineas = []
    for ganador in ganadores:
        presentada = presentadas.get(ganador.candidato_id)
        if not presentada:
            raise ValidationError("Un ganador no pertenece a la presentación vigente.")
        candidato = ganador.candidato
        candidato.full_clean()
        oferta = candidato.oferta
        cotizacion = oferta.cotizacion
        cantidad = Decimal(str(presentada["cantidad_autorizada"]))
        if ganador.cantidad != cantidad:
            raise ValidationError("La cantidad ganadora no coincide con el alcance autorizado.")
        if cotizacion.version_edicion != presentada["cotizacion_version"]:
            raise ValidationError("Una oferta cambió después de la presentación.")
        if cotizacion.vigencia_hasta and cotizacion.vigencia_hasta < timezone.localdate():
            raise ValidationError(f"La oferta de {cotizacion.proveedor.nombre} perdió vigencia.")
        por_cotizacion[cotizacion.pk].append((ganador, presentada))
        lineas.append({
            "partida_solicitud_id": ganador.partida_solicitud_id,
            "orden": presentada["orden"],
            "descripcion_solicitada": presentada["descripcion_solicitada"],
            "cantidad_original": str(ganador.partida_solicitud.cantidad_solicitada),
            "cantidad_autorizada": str(cantidad),
            "candidato_id": ganador.candidato_id,
            "oferta_id": ganador.oferta_id,
            "cotizacion_id": cotizacion.pk,
            "proveedor_id": ganador.proveedor_id,
            "proveedor": cotizacion.proveedor.nombre,
            "precio_unitario": str(ganador.precio_unitario),
            "moneda": ganador.moneda,
            "justificacion_direccion": ganador.justificacion,
        })

    totales = defaultdict(lambda: Decimal("0"))
    propuestas = []
    for seleccionadas in por_cotizacion.values():
        cotizacion = seleccionadas[0][0].oferta.cotizacion
        ids_seleccionados = {ganador.oferta_id for ganador, _ in seleccionadas}
        ids_propuesta = set(cotizacion.partidas.values_list("pk", flat=True))
        cantidades_exactas = all(
            ganador.cantidad == Decimal(str(linea["cantidad_ofertada"]))
            for ganador, linea in seleccionadas
        )
        propuesta_completa = ids_seleccionados == ids_propuesta and cantidades_exactas
        if propuesta_completa:
            total = cotizacion.total_final
        else:
            if cotizacion.tiene_ajustes_globales:
                raise ValidationError(
                    f"La combinación de {cotizacion.proveedor.nombre} usa solo parte de una "
                    "propuesta con descuento, envío u otros costos globales. Compras debe "
                    "presentar una oferta verificable para el subconjunto adjudicado."
                )
            subtotal = sum(
                (ganador.cantidad * ganador.precio_unitario for ganador, _ in seleccionadas),
                Decimal("0"),
            )
            total = subtotal
            if cotizacion.tratamiento_iva == CotizacionProveedor.TratamientoIVA.ADICIONAL:
                total += redondear_moneda(subtotal * cotizacion.tasa_iva / Decimal("100"))
            total = redondear_moneda(total)
        totales[cotizacion.moneda] += total
        propuestas.append({
            "cotizacion_id": cotizacion.pk,
            "proveedor_id": cotizacion.proveedor_id,
            "proveedor": cotizacion.proveedor.nombre,
            "moneda": cotizacion.moneda,
            "tratamiento_iva": cotizacion.tratamiento_iva,
            "tasa_iva": str(cotizacion.tasa_iva),
            "descuento": str(cotizacion.descuento),
            "envio": str(cotizacion.costo_envio),
            "otros_costos": str(cotizacion.otros_costos),
            "propuesta_completa": propuesta_completa,
            "total_autorizado": str(redondear_moneda(total)),
        })
    snapshot = {
        "adjudicacion_id": adjudicacion.pk,
        "folio": adjudicacion.folio,
        "solicitud_id": presentacion.comparativo.solicitud_id,
        "presentacion_id": presentacion.pk,
        "presentacion_folio": presentacion.folio,
        "presentacion_huella": presentacion.huella_snapshot,
        "alcance_id": presentacion.validacion_alcance_id,
        "alcance_folio": presentacion.validacion_alcance.folio,
        "lineas": lineas,
        "propuestas": propuestas,
        "totales_por_moneda": {
            moneda: str(redondear_moneda(total)) for moneda, total in sorted(totales.items())
        },
    }
    return snapshot, _huella(snapshot)


@transaction.atomic
def autorizar_adjudicacion(*, adjudicacion_id, usuario, observaciones, clave_idempotencia):
    clave = _uuid(clave_idempotencia)
    adjudicacion = AdjudicacionCompra.objects.select_for_update().select_related(
        "presentacion__comparativo__solicitud", "presentacion__validacion_alcance",
    ).get(pk=adjudicacion_id)
    delegacion = _autorizar_actor(adjudicacion, usuario)
    snapshot, huella = construir_snapshot_adjudicacion(adjudicacion)
    payload = {"snapshot": snapshot, "observaciones": (observaciones or "").strip()}
    huella_operacion = _huella(payload)
    if _reintento(adjudicacion, clave, HistorialAdjudicacionCompra.Accion.AUTORIZADA, usuario, huella_operacion):
        return adjudicacion, False
    if adjudicacion.estado != AdjudicacionCompra.Estado.EN_PREPARACION:
        raise ValidationError("La adjudicación ya fue resuelta.")
    adjudicacion.estado = AdjudicacionCompra.Estado.AUTORIZADA
    adjudicacion.snapshot_economico = snapshot
    adjudicacion.huella_snapshot = huella
    adjudicacion.totales_por_moneda = snapshot["totales_por_moneda"]
    adjudicacion.observaciones_direccion = payload["observaciones"]
    adjudicacion.autorizada_por = usuario
    adjudicacion.autorizada_en = timezone.now()
    adjudicacion.save(update_fields=[
        "estado", "snapshot_economico", "huella_snapshot", "totales_por_moneda",
        "observaciones_direccion", "autorizada_por", "autorizada_en", "actualizado_en",
    ])
    if delegacion:
        delegacion.estado = DelegacionAdjudicacionCompra.Estado.UTILIZADA
        delegacion.save(update_fields=["estado"])
    HistorialAdjudicacionCompra.objects.create(
        adjudicacion=adjudicacion, accion=HistorialAdjudicacionCompra.Accion.AUTORIZADA,
        actor=usuario, observaciones=payload["observaciones"],
        clave_idempotencia=clave, huella_operacion=huella_operacion,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="ADJUDICACION_COMPRA_AUTORIZADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Dirección adjudicó proveedores y autorizó el gasto definitivo.",
        entidad_tipo="compras.AdjudicacionCompra", entidad_id=adjudicacion.pk,
        entidad_etiqueta=adjudicacion.folio, actor=usuario,
        referencias={
            "solicitud_id": adjudicacion.presentacion.comparativo.solicitud_id,
            "presentacion_id": adjudicacion.presentacion_id,
            "adjudicacion_id": adjudicacion.pk,
            "delegacion_id": delegacion.pk if delegacion else None,
        },
        metadatos={"version": adjudicacion.version, "huella": huella},
        clave_deduplicacion=f"compras:adjudicacion:autorizar:{adjudicacion.pk}",
        origen=EventoOperativo.Origen.WEB,
    )
    resolver_evento_flujo(
        evento="CANDIDATOS_COMPRA_PRESENTADOS",
        referencia_id=adjudicacion.presentacion_id,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    notificar_evento_flujo(
        evento="ADJUDICACION_COMPRA_AUTORIZADA", referencia_id=adjudicacion.pk,
        titulo="Dirección autorizó la adjudicación",
        mensaje=f"{adjudicacion.folio} contiene los proveedores ganadores autorizados.",
        modulo_origen="DIRECCION", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        url_destino=reverse("compras:adjudicacion_detalle", args=[adjudicacion.pk]) + "?embed=1",
        tab_id=f"compras-adjudicacion-{adjudicacion.pk}",
        tab_title=f"Adjudicación {adjudicacion.folio}", tab_icon="bi-award",
    )
    return adjudicacion, True


@transaction.atomic
def rechazar_adjudicacion(*, adjudicacion_id, usuario, motivo, clave_idempotencia):
    clave = _uuid(clave_idempotencia)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica el motivo del rechazo.")
    adjudicacion = AdjudicacionCompra.objects.select_for_update().select_related(
        "presentacion__comparativo__solicitud",
    ).get(pk=adjudicacion_id)
    _autorizar_actor(adjudicacion, usuario)
    huella_operacion = _huella({"motivo": motivo})
    if _reintento(adjudicacion, clave, HistorialAdjudicacionCompra.Accion.RECHAZADA, usuario, huella_operacion):
        return adjudicacion, False
    if adjudicacion.estado != AdjudicacionCompra.Estado.EN_PREPARACION:
        raise ValidationError("La adjudicación ya fue resuelta.")
    adjudicacion.estado = AdjudicacionCompra.Estado.RECHAZADA
    adjudicacion.observaciones_direccion = motivo
    adjudicacion.autorizada_por = usuario
    adjudicacion.autorizada_en = timezone.now()
    adjudicacion.save(update_fields=[
        "estado", "observaciones_direccion", "autorizada_por", "autorizada_en",
        "actualizado_en",
    ])
    presentacion = adjudicacion.presentacion
    presentacion.estado = PresentacionCandidatosCompra.Estado.RECHAZADA
    presentacion.save(update_fields=["estado", "actualizado_en"])
    HistorialAdjudicacionCompra.objects.create(
        adjudicacion=adjudicacion, accion=HistorialAdjudicacionCompra.Accion.RECHAZADA,
        actor=usuario, observaciones=motivo,
        clave_idempotencia=clave, huella_operacion=huella_operacion,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="ADJUDICACION_COMPRA_RECHAZADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Dirección rechazó la adjudicación económica presentada.",
        entidad_tipo="compras.AdjudicacionCompra", entidad_id=adjudicacion.pk,
        entidad_etiqueta=adjudicacion.folio, actor=usuario,
        referencias={
            "solicitud_id": presentacion.comparativo.solicitud_id,
            "presentacion_id": presentacion.pk, "adjudicacion_id": adjudicacion.pk,
        },
        metadatos={"version": adjudicacion.version},
        clave_deduplicacion=f"compras:adjudicacion:rechazar:{adjudicacion.pk}",
        origen=EventoOperativo.Origen.WEB,
    )
    resolver_evento_flujo(
        evento="CANDIDATOS_COMPRA_PRESENTADOS", referencia_id=presentacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    notificar_evento_flujo(
        evento="ADJUDICACION_COMPRA_RECHAZADA", referencia_id=adjudicacion.pk,
        titulo="Dirección rechazó la adjudicación",
        mensaje=f"{adjudicacion.folio}: {motivo}", modulo_origen="DIRECCION",
        modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        url_destino=reverse("compras:adjudicacion_detalle", args=[adjudicacion.pk]) + "?embed=1",
        tab_id=f"compras-adjudicacion-{adjudicacion.pk}",
        tab_title=f"Adjudicación {adjudicacion.folio}", tab_icon="bi-x-circle",
    )
    return adjudicacion, True


@transaction.atomic
def delegar_adjudicacion(*, adjudicacion_id, usuario, delegado, alcance, vence_en=None):
    if not usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        raise PermissionDenied
    if not usuario_tiene_permiso(delegado, "COMPRAS", "autorizar"):
        raise ValidationError("El delegado requiere la facultad COMPRAS/autorizar.")
    adjudicacion = AdjudicacionCompra.objects.select_for_update().get(pk=adjudicacion_id)
    if adjudicacion.presentacion.comparativo.solicitud.flujo_comercial_version == "ALCANCE_V1":
        raise ValidationError(
            "La adjudicación de ALCANCE_V1 no admite delegación; requiere DIRECCION/autorizar."
        )
    if delegado.pk == usuario.pk:
        raise ValidationError("Dirección no puede delegarse esta decisión a sí misma.")
    if adjudicacion.estado != AdjudicacionCompra.Estado.EN_PREPARACION:
        raise ValidationError("Solo puede delegarse una adjudicación en preparación.")
    if vence_en and vence_en <= timezone.now():
        raise ValidationError("El vencimiento debe ser posterior al momento actual.")
    adjudicacion.delegaciones.filter(estado=DelegacionAdjudicacionCompra.Estado.ACTIVA).update(
        estado=DelegacionAdjudicacionCompra.Estado.REVOCADA,
        revocada_por=usuario, revocada_en=timezone.now(),
    )
    delegacion = DelegacionAdjudicacionCompra.objects.create(
        adjudicacion=adjudicacion, delegante=usuario, delegado=delegado,
        alcance=(alcance or "").strip(), vence_en=vence_en,
    )
    HistorialAdjudicacionCompra.objects.create(
        adjudicacion=adjudicacion, accion=HistorialAdjudicacionCompra.Accion.DELEGADA,
        actor=usuario, observaciones=delegacion.alcance,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="ADJUDICACION_COMPRA_DELEGADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Dirección delegó una adjudicación económica específica.",
        entidad_tipo="compras.DelegacionAdjudicacionCompra", entidad_id=delegacion.pk,
        entidad_etiqueta=adjudicacion.folio, actor=usuario,
        referencias={"adjudicacion_id": adjudicacion.pk, "delegado_id": delegado.pk},
        metadatos={"vence_en": vence_en.isoformat() if vence_en else None},
        clave_deduplicacion=f"compras:adjudicacion:delegar:{delegacion.pk}",
        origen=EventoOperativo.Origen.WEB,
    )
    return delegacion


@transaction.atomic
def revocar_delegacion_adjudicacion(*, delegacion_id, usuario):
    if not usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        raise PermissionDenied
    delegacion = DelegacionAdjudicacionCompra.objects.select_for_update().select_related(
        "adjudicacion",
    ).get(pk=delegacion_id)
    if delegacion.estado != DelegacionAdjudicacionCompra.Estado.ACTIVA:
        raise ValidationError("La delegación ya no está activa.")
    delegacion.estado = DelegacionAdjudicacionCompra.Estado.REVOCADA
    delegacion.revocada_por = usuario
    delegacion.revocada_en = timezone.now()
    delegacion.save(update_fields=["estado", "revocada_por", "revocada_en"])
    HistorialAdjudicacionCompra.objects.create(
        adjudicacion=delegacion.adjudicacion,
        accion=HistorialAdjudicacionCompra.Accion.DELEGACION_REVOCADA,
        actor=usuario, observaciones=f"Delegación a {delegacion.delegado} revocada.",
    )
    return delegacion
