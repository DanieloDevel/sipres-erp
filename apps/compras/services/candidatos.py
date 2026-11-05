import hashlib
import json
import uuid
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import EventoOperativo, NotificacionSistema
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    AdjudicacionCompra,
    CandidatoOfertaCompra,
    ComparativoCompra,
    EvidenciaPresentacionCandidatosCompra,
    HistorialCandidatoOfertaCompra,
    HistorialAdjudicacionCompra,
    HistorialPresentacionCandidatosCompra,
    PartidaCotizacionProveedor,
    PresentacionCandidatosCompra,
    SolicitudCompra,
)
from .alcances import cantidades_autorizadas, validacion_alcance_vigente


registrar_politica_evento(
    "CANDIDATO_OFERTA_COMPRA_ACTUALIZADO",
    referencias=("solicitud_id", "comparativo_id", "candidato_id", "oferta_id"),
    metadatos=("accion", "partida_id"),
)
registrar_politica_evento(
    "CANDIDATOS_COMPRA_PRESENTADOS",
    referencias=("solicitud_id", "comparativo_id", "presentacion_id", "alcance_id"),
    metadatos=("version", "huella", "candidatos"),
)
registrar_politica_evento(
    "CANDIDATOS_COMPRA_DEVUELTOS",
    referencias=("solicitud_id", "comparativo_id", "presentacion_id"),
    metadatos=("version",),
)


def _huella(snapshot):
    contenido = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(contenido.encode("utf-8")).hexdigest()


def _serializar(valor):
    if isinstance(valor, Decimal):
        return str(valor)
    if hasattr(valor, "isoformat"):
        return valor.isoformat()
    return valor


def _contexto_alcance(solicitud):
    if solicitud.flujo_comercial_version != SolicitudCompra.FlujoComercial.ALCANCE_V1:
        raise ValidationError("La preselección múltiple solo corresponde al flujo ALCANCE_V1.")
    alcance = validacion_alcance_vigente(solicitud)
    limites = cantidades_autorizadas(solicitud)
    if not alcance or not limites:
        raise ValidationError("Dirección debe autorizar un alcance vigente antes de preseleccionar candidatos.")
    return alcance, limites


@transaction.atomic
def guardar_candidato(*, solicitud_id, oferta_id, usuario, justificacion, activo=True):
    if not usuario_tiene_permiso(usuario, "COMPRAS", "editar"):
        raise PermissionDenied
    solicitud = SolicitudCompra.objects.select_for_update().get(pk=solicitud_id, activo=True)
    alcance, limites = _contexto_alcance(solicitud)
    oferta = PartidaCotizacionProveedor.objects.select_for_update().select_related(
        "partida_solicitud", "cotizacion__solicitud", "cotizacion__proveedor",
    ).get(pk=oferta_id, cotizacion__solicitud=solicitud)
    cantidad_objetivo = limites.get(oferta.partida_solicitud_id, Decimal("0"))
    if cantidad_objetivo <= 0:
        raise ValidationError("La partida fue excluida del alcance autorizado.")
    if oferta.cantidad_ofertada < cantidad_objetivo:
        raise ValidationError(
            f"La oferta de {oferta.cotizacion.proveedor.nombre} no cubre la cantidad autorizada."
        )
    comparativo, _ = ComparativoCompra.objects.select_for_update().get_or_create(
        solicitud=solicitud,
    )
    if comparativo.estado == ComparativoCompra.Estado.CANDIDATOS_PRESENTADOS:
        raise ValidationError("La presentación está en Dirección y no puede modificarse silenciosamente.")
    if comparativo.presentaciones_candidatos.filter(
        estado=PresentacionCandidatosCompra.Estado.PRESENTADA,
    ).exists():
        raise ValidationError("Existe una presentación de candidatos pendiente en Dirección.")
    justificacion = (justificacion or "").strip()
    candidato = CandidatoOfertaCompra.objects.select_for_update().filter(
        comparativo=comparativo, validacion_alcance=alcance, oferta=oferta,
    ).first()
    if candidato:
        if candidato.activo == activo and (
            not activo or candidato.justificacion == justificacion
        ):
            if activo:
                candidato.full_clean()
            return candidato, False
        candidato.activo = activo
        if activo:
            candidato.justificacion = justificacion
            candidato.propuesto_por = usuario
        candidato.save()
        accion = (
            HistorialCandidatoOfertaCompra.Accion.ACTUALIZADO
            if activo else HistorialCandidatoOfertaCompra.Accion.RETIRADO
        )
    else:
        if not activo:
            raise ValidationError("La oferta no está marcada como candidata.")
        candidato = CandidatoOfertaCompra.objects.create(
            comparativo=comparativo,
            validacion_alcance=alcance,
            partida_solicitud=oferta.partida_solicitud,
            oferta=oferta,
            justificacion=justificacion,
            propuesto_por=usuario,
        )
        accion = HistorialCandidatoOfertaCompra.Accion.AGREGADO
    HistorialCandidatoOfertaCompra.objects.create(
        candidato=candidato, accion=accion, actor=usuario,
        justificacion=candidato.justificacion,
        metadatos={"activo": candidato.activo},
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="CANDIDATO_OFERTA_COMPRA_ACTUALIZADO",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Compras actualizó la preselección de proveedores candidatos.",
        entidad_tipo="compras.CandidatoOfertaCompra", entidad_id=candidato.pk,
        entidad_etiqueta=solicitud.folio, actor=usuario,
        referencias={
            "solicitud_id": solicitud.pk, "comparativo_id": comparativo.pk,
            "candidato_id": candidato.pk, "oferta_id": oferta.pk,
        },
        metadatos={"accion": accion, "partida_id": oferta.partida_solicitud_id},
        origen=EventoOperativo.Origen.WEB,
    )
    return candidato, True


def construir_snapshot_candidatos(comparativo, alcance):
    limites = dict(alcance.decisiones.filter(
        cantidad_autorizada__gt=0,
    ).values_list("partida_id", "cantidad_autorizada"))
    candidatos = list(
        comparativo.candidatos.filter(
            activo=True, validacion_alcance=alcance,
        ).select_related(
            "partida_solicitud", "oferta__cotizacion__proveedor", "propuesto_por",
        ).prefetch_related("oferta__cotizacion__documentos", "oferta__cotizacion__partidas")
        .order_by("partida_solicitud__orden", "oferta__cotizacion__proveedor__nombre", "pk")
    )
    por_partida = {}
    documentos = {}
    lineas = []
    for candidato in candidatos:
        candidato.full_clean()
        oferta = candidato.oferta
        objetivo = limites.get(candidato.partida_solicitud_id)
        if objetivo is None:
            raise ValidationError("Un candidato corresponde a una partida excluida o a otro alcance.")
        if oferta.cantidad_ofertada < objetivo:
            raise ValidationError(
                f"La oferta de {oferta.cotizacion.proveedor.nombre} para la partida "
                f"{candidato.partida_solicitud.orden} no cubre {objetivo}."
            )
        por_partida.setdefault(candidato.partida_solicitud_id, []).append(candidato.pk)
        cotizacion = oferta.cotizacion
        for documento in cotizacion.documentos.all():
            documentos[documento.pk] = {
                "id": documento.pk,
                "nombre": documento.nombre or documento.archivo.name.rsplit("/", 1)[-1],
            }
        lineas.append({
            "candidato_id": candidato.pk,
            "partida_solicitud_id": candidato.partida_solicitud_id,
            "orden": candidato.partida_solicitud.orden,
            "descripcion_solicitada": candidato.partida_solicitud.descripcion_snapshot,
            "cantidad_autorizada": _serializar(objetivo),
            "oferta_id": oferta.pk,
            "cotizacion_id": cotizacion.pk,
            "cotizacion_version": cotizacion.version_edicion,
            "proveedor_id": cotizacion.proveedor_id,
            "proveedor": cotizacion.proveedor.nombre,
            "descripcion_ofertada": oferta.descripcion_ofertada,
            "cantidad_ofertada": _serializar(oferta.cantidad_ofertada),
            "precio_unitario": _serializar(oferta.precio_unitario),
            "subtotal_partida": _serializar(oferta.subtotal),
            "moneda": cotizacion.moneda,
            "tratamiento_iva": cotizacion.tratamiento_iva,
            "tasa_iva": _serializar(cotizacion.tasa_iva),
            "descuento_global": _serializar(cotizacion.descuento),
            "envio_global": _serializar(cotizacion.costo_envio),
            "tratamiento_iva_envio": cotizacion.tratamiento_iva_envio,
            "otros_costos_globales": _serializar(cotizacion.otros_costos),
            "tratamiento_iva_otros": cotizacion.tratamiento_iva_otros,
            "total_propuesta_completa": _serializar(cotizacion.total_final),
            "vigencia_hasta": _serializar(cotizacion.vigencia_hasta),
            "condiciones_comerciales": cotizacion.condiciones_comerciales,
            "tiempo_entrega_partida": oferta.tiempo_entrega,
            "tiempo_entrega_general": cotizacion.tiempo_entrega,
            "es_alternativa": oferta.es_alternativa,
            "estado_tecnico": oferta.estado_tecnico,
            "justificacion_compras": candidato.justificacion,
        })
    faltantes = sorted(set(limites) - set(por_partida))
    if faltantes:
        ordenes = list(
            comparativo.solicitud.partidas.filter(pk__in=faltantes)
            .order_by("orden").values_list("orden", flat=True)
        )
        raise ValidationError(
            "Cada partida autorizada requiere al menos un candidato válido. Faltan: "
            + ", ".join(str(item) for item in ordenes)
        )
    if not lineas:
        raise ValidationError("Selecciona al menos un proveedor candidato.")
    snapshot = {
        "solicitud_id": comparativo.solicitud_id,
        "folio_solicitud": comparativo.solicitud.folio,
        "comparativo_id": comparativo.pk,
        "alcance_id": alcance.pk,
        "alcance_folio": alcance.folio,
        "alcance_version": alcance.version,
        "candidatos": lineas,
        "evidencias": sorted(documentos.values(), key=lambda item: item["id"]),
    }
    return snapshot, _huella(snapshot)


@transaction.atomic
def presentar_candidatos(*, solicitud_id, usuario, observaciones, clave_idempotencia):
    if not usuario_tiene_permiso(usuario, "COMPRAS", "editar"):
        raise PermissionDenied
    try:
        clave_idempotencia = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError):
        raise ValidationError("La clave de reintento no es válida.")
    solicitud = SolicitudCompra.objects.select_for_update().get(pk=solicitud_id, activo=True)
    alcance, _ = _contexto_alcance(solicitud)
    comparativo, _ = ComparativoCompra.objects.select_for_update().get_or_create(solicitud=solicitud)
    existente = PresentacionCandidatosCompra.objects.filter(
        clave_idempotencia=clave_idempotencia,
    ).first()
    if existente:
        snapshot_actual, huella_actual = construir_snapshot_candidatos(comparativo, alcance)
        if (
            existente.comparativo_id != comparativo.pk
            or existente.validacion_alcance_id != alcance.pk
            or existente.enviada_por_id != usuario.pk
            or existente.observaciones_compras != (observaciones or "").strip()
            or existente.huella_snapshot != huella_actual
            or existente.snapshot_candidatos != snapshot_actual
        ):
            raise ValidationError("La clave de reintento corresponde a otra presentación.")
        return existente, False
    if comparativo.presentaciones_candidatos.filter(
        estado=PresentacionCandidatosCompra.Estado.PRESENTADA,
    ).exists():
        raise ValidationError("Ya existe una presentación pendiente en Dirección.")
    snapshot, huella = construir_snapshot_candidatos(comparativo, alcance)
    anterior = comparativo.presentaciones_candidatos.filter(
        estado=PresentacionCandidatosCompra.Estado.DEVUELTA,
    ).order_by("-version", "-pk").first()
    version = (comparativo.presentaciones_candidatos.aggregate(m=Max("version"))["m"] or 0) + 1
    presentacion = PresentacionCandidatosCompra.objects.create(
        comparativo=comparativo, validacion_alcance=alcance, version=version,
        clave_idempotencia=clave_idempotencia, snapshot_candidatos=snapshot,
        huella_snapshot=huella, observaciones_compras=(observaciones or "").strip(),
        enviada_por=usuario,
    )
    EvidenciaPresentacionCandidatosCompra.objects.bulk_create([
        EvidenciaPresentacionCandidatosCompra(
            presentacion=presentacion, documento_id=documento["id"],
        )
        for documento in snapshot["evidencias"]
    ])
    if anterior:
        anterior.estado = PresentacionCandidatosCompra.Estado.SUSTITUIDA
        anterior.save(update_fields=["estado", "actualizado_en"])
        HistorialPresentacionCandidatosCompra.objects.create(
            presentacion=anterior,
            accion=HistorialPresentacionCandidatosCompra.Accion.SUSTITUIDA,
            actor=usuario,
            observaciones=f"Sustituida por la versión {version}.",
        )
    comparativo.estado = ComparativoCompra.Estado.CANDIDATOS_PRESENTADOS
    comparativo.preparado_por = usuario
    comparativo.preparado_en = timezone.now()
    comparativo.save(update_fields=["estado", "preparado_por", "preparado_en", "actualizado_en"])
    HistorialPresentacionCandidatosCompra.objects.create(
        presentacion=presentacion,
        accion=HistorialPresentacionCandidatosCompra.Accion.PRESENTADA,
        actor=usuario,
        observaciones=presentacion.observaciones_compras,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="CANDIDATOS_COMPRA_PRESENTADOS",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Compras presentó proveedores candidatos a Dirección.",
        entidad_tipo="compras.PresentacionCandidatosCompra", entidad_id=presentacion.pk,
        entidad_etiqueta=presentacion.folio, actor=usuario,
        referencias={
            "solicitud_id": solicitud.pk, "comparativo_id": comparativo.pk,
            "presentacion_id": presentacion.pk, "alcance_id": alcance.pk,
        },
        metadatos={
            "version": version, "huella": huella,
            "candidatos": len(snapshot["candidatos"]),
        },
        clave_deduplicacion=f"compras:candidatos:presentacion:{presentacion.pk}",
        origen=EventoOperativo.Origen.WEB,
    )
    notificar_evento_flujo(
        evento="CANDIDATOS_COMPRA_PRESENTADOS",
        referencia_id=presentacion.pk,
        titulo="Proveedores candidatos por revisar",
        mensaje=f"Compras presentó candidatos para {solicitud.folio}.",
        modulo_origen="COMPRAS",
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino=reverse("direccion:presentacion_candidatos_detalle", args=[presentacion.pk]) + "?embed=1",
        tab_id=f"direccion-candidatos-{presentacion.pk}",
        tab_title=f"Candidatos - {solicitud.folio}",
        tab_icon="bi-people",
    )
    return presentacion, True


@transaction.atomic
def devolver_presentacion_candidatos(*, presentacion_id, usuario, motivo, clave_idempotencia):
    if not usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        raise PermissionDenied
    try:
        clave_idempotencia = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError):
        raise ValidationError("La clave de reintento no es válida.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Indica qué debe corregir Compras.")
    presentacion = PresentacionCandidatosCompra.objects.select_for_update().select_related(
        "comparativo__solicitud"
    ).get(pk=presentacion_id)
    if presentacion.clave_devolucion_idempotencia == clave_idempotencia:
        if presentacion.devuelta_por_id != usuario.pk or presentacion.motivo_devolucion != motivo:
            raise ValidationError("La clave de reintento corresponde a otra devolución.")
        return presentacion, False
    if presentacion.estado != PresentacionCandidatosCompra.Estado.PRESENTADA:
        raise ValidationError("La presentación ya no está pendiente en Dirección.")
    presentacion.estado = PresentacionCandidatosCompra.Estado.DEVUELTA
    presentacion.devuelta_por = usuario
    presentacion.devuelta_en = timezone.now()
    presentacion.motivo_devolucion = motivo
    presentacion.clave_devolucion_idempotencia = clave_idempotencia
    presentacion.save(update_fields=[
        "estado", "devuelta_por", "devuelta_en", "motivo_devolucion",
        "clave_devolucion_idempotencia", "actualizado_en",
    ])
    comparativo = ComparativoCompra.objects.select_for_update().get(pk=presentacion.comparativo_id)
    comparativo.estado = ComparativoCompra.Estado.EN_PREPARACION
    comparativo.preparado_por = None
    comparativo.preparado_en = None
    comparativo.save(update_fields=["estado", "preparado_por", "preparado_en", "actualizado_en"])
    adjudicacion = AdjudicacionCompra.objects.select_for_update().filter(
        presentacion=presentacion,
        estado=AdjudicacionCompra.Estado.EN_PREPARACION,
    ).first()
    if adjudicacion:
        adjudicacion.estado = AdjudicacionCompra.Estado.DEVUELTA
        adjudicacion.save(update_fields=["estado", "actualizado_en"])
        HistorialAdjudicacionCompra.objects.create(
            adjudicacion=adjudicacion,
            accion=HistorialAdjudicacionCompra.Accion.DEVUELTA,
            actor=usuario, observaciones=motivo,
        )
    HistorialPresentacionCandidatosCompra.objects.create(
        presentacion=presentacion,
        accion=HistorialPresentacionCandidatosCompra.Accion.DEVUELTA,
        actor=usuario, observaciones=motivo,
    )
    resolver_evento_flujo(
        evento="CANDIDATOS_COMPRA_PRESENTADOS", referencia_id=presentacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    notificar_evento_flujo(
        evento="CANDIDATOS_COMPRA_DEVUELTOS", referencia_id=presentacion.pk,
        titulo="Dirección devolvió los candidatos",
        mensaje=f"{presentacion.comparativo.solicitud.folio} requiere correcciones: {motivo}",
        modulo_origen="DIRECCION",
        modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        url_destino=reverse("compras:comparativo", args=[presentacion.comparativo.solicitud_id]) + "?embed=1",
        tab_id=f"compras-comparativo-{presentacion.comparativo.solicitud_id}",
        tab_title=f"Comparativo - {presentacion.comparativo.solicitud.folio}",
        tab_icon="bi-arrow-return-left",
    )
    return presentacion, True


def invalidar_candidatos_por_cotizacion(*, cotizacion, usuario, motivo):
    candidatos = list(
        CandidatoOfertaCompra.objects.select_for_update().filter(
            oferta__cotizacion=cotizacion, activo=True,
        ).select_related("comparativo")
    )
    if any(candidato.comparativo.estado == ComparativoCompra.Estado.CANDIDATOS_PRESENTADOS for candidato in candidatos):
        raise ValidationError("Dirección está revisando esta oferta; solicita primero la devolución del comparativo.")
    for candidato in candidatos:
        candidato.activo = False
        candidato.save(update_fields=["activo", "actualizado_en"])
        HistorialCandidatoOfertaCompra.objects.create(
            candidato=candidato,
            accion=HistorialCandidatoOfertaCompra.Accion.INVALIDADO,
            actor=usuario, justificacion=motivo,
            metadatos={"cotizacion_version": cotizacion.version_edicion},
        )
    return len(candidatos)
