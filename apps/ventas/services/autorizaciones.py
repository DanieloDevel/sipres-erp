from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.ventas.models import CorreccionCotizacion, Cotizacion, RevisionCotizacion
from apps.sistema.services.auditoria_ventas import (
    estado_cotizacion,
    registrar_evento_ventas,
)


def _decimal(valor):
    return format(Decimal(valor or "0.00"), "f")


def snapshot_cotizacion(cotizacion):
    """Representación inmutable y serializable; no depende de consultas futuras."""
    detalles = []
    for detalle in cotizacion.detalles.select_related("producto_cotizable").filter(
        activo=True
    ).order_by("partida", "pk"):
        detalles.append(
            {
                "id": detalle.pk,
                "partida": detalle.partida,
                "producto_cotizable_id": detalle.producto_cotizable_id,
                "producto": detalle.nombre_concepto
                or getattr(detalle.producto_cotizable, "nombre", "")
                or detalle.descripcion,
                "descripcion": detalle.descripcion,
                "tipo": detalle.tipo,
                "cantidad": _decimal(detalle.cantidad),
                "unidad": detalle.unidad,
                "clave_sat": detalle.clave_sat or "",
                "unidad_sat": detalle.unidad_sat or "",
                "costo_unitario": _decimal(detalle.costo_unitario),
                "porcentaje_ganancia": _decimal(detalle.porcentaje_ganancia),
                "precio_unitario": _decimal(detalle.precio_unitario),
                "importe": _decimal(detalle.importe),
                "sin_costo_adicional": detalle.sin_costo_adicional,
                "observaciones": detalle.observaciones or "",
            }
        )
    return {
        "cotizacion_id": cotizacion.pk,
        "folio": cotizacion.folio,
        "version": cotizacion.version,
        "estado": cotizacion.estado,
        "cliente": {
            "id": cotizacion.cliente_id,
            "nombre": cotizacion.cliente.nombre_comercial,
        },
        "expediente": {
            "id": cotizacion.expediente_id,
            "folio": cotizacion.expediente.folio,
        },
        "asunto": cotizacion.asunto,
        "tipo_formato": cotizacion.tipo_formato,
        "condicion_pago": cotizacion.condicion_pago,
        "porcentaje_ganancia": _decimal(cotizacion.porcentaje_ganancia),
        "iva_porcentaje": _decimal(cotizacion.iva_porcentaje),
        "subtotal": _decimal(cotizacion.subtotal),
        "iva": _decimal(cotizacion.iva),
        "total": _decimal(cotizacion.total),
        "costo_total": _decimal(cotizacion.costo_total),
        "ganancia_total": _decimal(cotizacion.ganancia_total),
        "vigencia_dias_habiles": cotizacion.vigencia_dias_habiles,
        "tiempo_entrega": cotizacion.tiempo_entrega or "",
        "condiciones_comerciales": cotizacion.condiciones_comerciales or "",
        "observaciones_internas": cotizacion.observaciones_internas or "",
        "partidas": detalles,
    }


def _ciclo_actual(cotizacion):
    max_revision = (
        cotizacion.revisiones_autorizacion.aggregate(maximo=Max("ciclo"))["maximo"]
        or 1
    )
    ultima_correccion = cotizacion.correcciones.order_by("-numero").first()
    if (
        ultima_correccion
        and ultima_correccion.estado == CorreccionCotizacion.Estado.ATENDIDA
        and max_revision <= ultima_correccion.ciclo
    ):
        return ultima_correccion.ciclo + 1
    return max_revision


@transaction.atomic
def aprobar_revision(cotizacion_id, etapa, usuario, observaciones=""):
    cotizacion = Cotizacion.objects.select_for_update().select_related(
        "cliente", "expediente"
    ).get(pk=cotizacion_id, activo=True)
    transiciones = {
        RevisionCotizacion.Etapa.VENTAS: (
            Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
            Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
        ),
        RevisionCotizacion.Etapa.PROYECTOS: (
            Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
        ),
        RevisionCotizacion.Etapa.DIRECCION: (
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
            Cotizacion.EstadoCotizacion.APROBADA,
        ),
    }
    if etapa not in transiciones:
        raise ValidationError("Etapa de revisión inválida.")
    esperado, siguiente = transiciones[etapa]
    if cotizacion.estado != esperado:
        raise ValidationError("La cotización no está disponible para esta etapa.")
    if etapa == RevisionCotizacion.Etapa.PROYECTOS and not cotizacion.revisiones_autorizacion.filter(
        etapa=RevisionCotizacion.Etapa.VENTAS,
        decision=RevisionCotizacion.Decision.APROBADA,
    ).exists():
        raise ValidationError("Ventas debe aprobar la cotización antes que Proyectos.")
    if etapa == RevisionCotizacion.Etapa.DIRECCION:
        revisiones = cotizacion.revisiones_autorizacion
        # Las cotizaciones históricas que ya estaban en Dirección no tienen
        # revisiones por etapa. Cuando existe la nueva trazabilidad, ambas
        # aprobaciones previas son obligatorias.
        if revisiones.exists() and not all(
            revisiones.filter(etapa=etapa_previa, decision=RevisionCotizacion.Decision.APROBADA).exists()
            for etapa_previa in (RevisionCotizacion.Etapa.VENTAS, RevisionCotizacion.Etapa.PROYECTOS)
        ):
            raise ValidationError("Ventas y Proyectos deben aprobar antes que Dirección.")

    estado_anterior = estado_cotizacion(cotizacion)
    revision = RevisionCotizacion.objects.create(
        cotizacion=cotizacion,
        etapa=etapa,
        decision=RevisionCotizacion.Decision.APROBADA,
        ciclo=_ciclo_actual(cotizacion),
        usuario=usuario,
        observaciones=(observaciones or "").strip(),
    )
    cotizacion.estado = siguiente
    campos = ["estado", "actualizado_en"]
    if etapa == RevisionCotizacion.Etapa.DIRECCION:
        cotizacion.aprobada_por = usuario
        cotizacion.fecha_aprobacion = timezone.now()
        cotizacion.observaciones_direccion = (observaciones or "").strip()
        campos += ["aprobada_por", "fecha_aprobacion", "observaciones_direccion"]
    cotizacion.save(update_fields=campos)
    registrar_evento_ventas(
        accion='COTIZACION_REVISION_APROBADA',
        descripcion=f'{revision.get_etapa_display()} aprobó la cotización {cotizacion.folio}.',
        entidad_tipo='ventas.RevisionCotizacion', entidad_id=revision.pk,
        entidad_etiqueta=f'{cotizacion.folio} · {revision.get_etapa_display()}',
        actor=usuario, cotizacion=cotizacion,
        antes={'estado': estado_anterior},
        despues={'estado': estado_cotizacion(cotizacion)},
        referencias={'revision_id': revision.pk},
        metadatos={'etapa': etapa, 'decision': revision.decision},
        clave_deduplicacion=f'ventas:revision:{revision.pk}:aprobada',
    )
    return cotizacion


@transaction.atomic
def solicitar_correccion(cotizacion_id, etapa, usuario, motivo):
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Debes indicar el motivo de la corrección.")
    cotizacion = Cotizacion.objects.select_for_update().select_related(
        "cliente", "expediente", "expediente__cotizador_responsable"
    ).get(pk=cotizacion_id, activo=True)
    estados = {
        RevisionCotizacion.Etapa.VENTAS: Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        RevisionCotizacion.Etapa.PROYECTOS: Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
        RevisionCotizacion.Etapa.DIRECCION: Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
    }
    if cotizacion.estado != estados.get(etapa):
        raise ValidationError("La cotización no está disponible para esta etapa.")
    numero = (
        cotizacion.correcciones.aggregate(maximo=Max("numero"))["maximo"] or 0
    ) + 1
    ciclo = _ciclo_actual(cotizacion)
    estado_anterior = estado_cotizacion(cotizacion)
    correccion = CorreccionCotizacion.objects.create(
        cotizacion=cotizacion,
        numero=numero,
        ciclo=ciclo,
        etapa_origen=etapa,
        solicitada_por=usuario,
        motivo=motivo,
        snapshot_antes=snapshot_cotizacion(cotizacion),
    )
    revision = RevisionCotizacion.objects.create(
        cotizacion=cotizacion,
        etapa=etapa,
        decision=RevisionCotizacion.Decision.CORRECCION_SOLICITADA,
        ciclo=ciclo,
        usuario=usuario,
        observaciones=motivo,
    )
    cotizacion.estado = Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA
    if etapa == RevisionCotizacion.Etapa.DIRECCION:
        cotizacion.observaciones_direccion = motivo
        cotizacion.aprobada_por = None
        cotizacion.fecha_aprobacion = None
    cotizacion.save()
    registrar_evento_ventas(
        accion='COTIZACION_CORRECCION_SOLICITADA',
        descripcion=f'Se solicitó la corrección #{correccion.numero} de {cotizacion.folio}.',
        entidad_tipo='ventas.CorreccionCotizacion', entidad_id=correccion.pk,
        entidad_etiqueta=f'{cotizacion.folio} · corrección {correccion.numero}',
        actor=usuario, cotizacion=cotizacion,
        antes={'estado': estado_anterior},
        despues={'estado': estado_cotizacion(cotizacion)},
        referencias={'correccion_id': correccion.pk, 'revision_id': revision.pk},
        metadatos={'etapa': etapa, 'decision': revision.decision},
        clave_deduplicacion=f'ventas:correccion:{correccion.pk}:solicitada',
    )
    return cotizacion, correccion


@transaction.atomic
def cerrar_correcciones_pendientes(cotizacion_id, usuario):
    """Captura DESPUÉS. La transición de reingreso se decide por separado."""
    cotizacion = Cotizacion.objects.select_for_update().select_related(
        "cliente", "expediente"
    ).get(pk=cotizacion_id, activo=True)
    pendientes = list(
        cotizacion.correcciones.select_for_update().filter(
            estado=CorreccionCotizacion.Estado.PENDIENTE
        )
    )
    snapshot = snapshot_cotizacion(cotizacion)
    ahora = timezone.now()
    for correccion in pendientes:
        correccion.snapshot_despues = snapshot
        correccion.atendida_por = usuario
        correccion.atendida_en = ahora
        correccion.estado = CorreccionCotizacion.Estado.ATENDIDA
    if pendientes:
        CorreccionCotizacion.objects.bulk_update(
            pendientes,
            ["snapshot_despues", "atendida_por", "atendida_en", "estado"],
        )
    return pendientes


@transaction.atomic
def reenviar_cotizacion_corregida(cotizacion_id, usuario):
    """Cierra la corrección pendiente y retorna a su etapa de origen."""
    cotizacion = Cotizacion.objects.select_for_update().select_related(
        "cliente", "expediente", "expediente__cotizador_responsable"
    ).get(pk=cotizacion_id, activo=True)
    if cotizacion.estado != Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA:
        raise ValidationError("La cotización no tiene una corrección pendiente.")
    responsable = cotizacion.expediente.cotizador_responsable
    if usuario != responsable and not usuario_tiene_permiso(usuario, "VENTAS", "editar"):
        raise ValidationError("No tienes autorización para atender esta corrección.")

    pendientes = list(
        cotizacion.correcciones.select_for_update().filter(
            estado=CorreccionCotizacion.Estado.PENDIENTE
        )
    )
    if len(pendientes) != 1:
        raise ValidationError("La cotización debe tener exactamente una corrección pendiente.")
    correccion = pendientes[0]
    estados_retorno = {
        RevisionCotizacion.Etapa.VENTAS: Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        RevisionCotizacion.Etapa.PROYECTOS: Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
        RevisionCotizacion.Etapa.DIRECCION: Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
    }
    estado_retorno = estados_retorno.get(correccion.etapa_origen)
    if not estado_retorno:
        raise ValidationError("La etapa de origen de la corrección no es válida.")

    estado_anterior = estado_cotizacion(cotizacion)
    correccion.snapshot_despues = snapshot_cotizacion(cotizacion)
    correccion.atendida_por = usuario
    correccion.atendida_en = timezone.now()
    correccion.estado = CorreccionCotizacion.Estado.ATENDIDA
    correccion.save(
        update_fields=["snapshot_despues", "atendida_por", "atendida_en", "estado"]
    )
    cotizacion.estado = estado_retorno
    cotizacion.save(update_fields=["estado", "actualizado_en"])
    registrar_evento_ventas(
        accion='COTIZACION_CORRECCION_ATENDIDA',
        descripcion=f'Se atendió la corrección #{correccion.numero} de {cotizacion.folio}.',
        entidad_tipo='ventas.CorreccionCotizacion', entidad_id=correccion.pk,
        entidad_etiqueta=f'{cotizacion.folio} · corrección {correccion.numero}',
        actor=usuario, cotizacion=cotizacion,
        antes={'estado': estado_anterior},
        despues={'estado': estado_cotizacion(cotizacion)},
        referencias={'correccion_id': correccion.pk},
        metadatos={'etapa': correccion.etapa_origen, 'decision': 'ATENDIDA'},
        clave_deduplicacion=f'ventas:correccion:{correccion.pk}:atendida',
    )
    return cotizacion, correccion


def notificar_correccion(correccion):
    cotizacion = correccion.cotizacion
    cotizador = cotizacion.expediente.cotizador_responsable
    base = {
        "referencia_id": correccion.pk,
        "titulo": f"Corrección solicitada · {cotizacion.folio}",
        "mensaje": correccion.motivo,
        "url_destino": f"/ventas/cotizaciones/{cotizacion.pk}/?embed=1",
        "tab_id": f"ventas-cotizacion-{cotizacion.pk}",
        "tab_title": "Ventas - Corregir cotización",
        "tab_icon": "bi-exclamation-triangle",
        "reactivar_si_resuelta": True,
    }
    if cotizador:
        notificar_evento_flujo(
            evento="CORRECCION_COTIZACION_COTIZADOR",
            modulo_origen=correccion.etapa_origen,
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
            usuario_destino=cotizador,
            **base,
        )
    destinos = []
    if correccion.etapa_origen == RevisionCotizacion.Etapa.PROYECTOS:
        destinos = [("VENTAS", NotificacionSistema.ModuloDestino.VENTAS)]
    elif correccion.etapa_origen == RevisionCotizacion.Etapa.DIRECCION:
        destinos = [
            ("VENTAS", NotificacionSistema.ModuloDestino.VENTAS),
            ("PROYECTOS", NotificacionSistema.ModuloDestino.PROYECTOS),
        ]
    for sufijo, destino in destinos:
        notificar_evento_flujo(
            evento=f"CORRECCION_COTIZACION_{sufijo}",
            modulo_origen=correccion.etapa_origen,
            modulo_destino=destino,
            **base,
        )


def notificar_revision_pendiente(cotizacion, etapa):
    destinos = {
        RevisionCotizacion.Etapa.VENTAS: (
            NotificacionSistema.ModuloDestino.VENTAS,
            "Ventas - Revisar cotización",
            f"/ventas/cotizaciones/revision/{cotizacion.pk}/?embed=1",
        ),
        RevisionCotizacion.Etapa.PROYECTOS: (
            NotificacionSistema.ModuloDestino.PROYECTOS,
            "Proyectos - Revisar cotización",
            f"/proyectos/cotizaciones-revision/{cotizacion.pk}/?embed=1",
        ),
        RevisionCotizacion.Etapa.DIRECCION: (
            NotificacionSistema.ModuloDestino.DIRECCION,
            "Dirección - Autorizar cotización",
            f"/direccion/autorizaciones/cotizaciones/{cotizacion.pk}/?embed=1",
        ),
    }
    destino, titulo_tab, url = destinos[etapa]
    return notificar_evento_flujo(
        evento=f"COTIZACION_REVISION_{etapa}",
        referencia_id=cotizacion.pk,
        titulo=f"Cotización pendiente de revisión de {etapa.title()}",
        mensaje=f"{cotizacion.folio} · {cotizacion.cliente.nombre_comercial}",
        modulo_origen="VENTAS" if etapa != RevisionCotizacion.Etapa.DIRECCION else "PROYECTOS",
        modulo_destino=destino,
        url_destino=url,
        tab_id=f"revision-cotizacion-{etapa.lower()}-{cotizacion.pk}",
        tab_title=titulo_tab,
        tab_icon="bi-clipboard-check",
        reactivar_si_resuelta=True,
    )
