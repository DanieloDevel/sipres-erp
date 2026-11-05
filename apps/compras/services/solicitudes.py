from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.almacen.models import ValidacionRequisicionAlmacen
from apps.sistema.models import EventoOperativo, NotificacionSistema
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo
from apps.ventas.models import RequisicionMaterialVenta

from ..models import DestinoSolicitudCompra, PartidaSolicitudCompra, SolicitudCompra


registrar_politica_evento(
    "SOLICITUD_SERVICIO_RECIBIDA",
    referencias=("solicitud_id", "requisicion_id"),
    metadatos=("origen", "partidas"),
)
registrar_politica_evento(
    "SOLICITUD_REABASTECIMIENTO_RECIBIDA",
    referencias=("solicitud_id", "almacen_id"),
    metadatos=("origen", "partidas", "productos_catalogados"),
)
registrar_politica_evento(
    "PARTIDA_SOLICITUD_COMPRA_REVISADA",
    referencias=("solicitud_id", "partida_id"),
    metadatos=("decision_anterior", "decision_nueva"),
)


class ErrorSolicitudCompra(ValidationError):
    pass


DECISIONES_COMPRA = {
    ValidacionRequisicionAlmacen.DecisionProyectos.USAR_PARCIAL_Y_COMPRAR,
    ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_TODO,
    ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_SOLICITADO,
    ValidacionRequisicionAlmacen.DecisionProyectos.ENVIAR_A_COMPRAS,
    ValidacionRequisicionAlmacen.DecisionProyectos.RECHAZAR_ALTERNATIVA,
}


def _cantidad_compra(validacion):
    D = ValidacionRequisicionAlmacen.DecisionProyectos
    if validacion.decision_proyectos == D.USAR_PARCIAL_Y_COMPRAR:
        return validacion.cantidad_a_comprar or Decimal("0")
    return validacion.cantidad_requerida or validacion.detalle_requisicion.cantidad_requerida


@transaction.atomic
def crear_solicitud_desde_requisicion(*, requisicion_id, usuario):
    requisicion = RequisicionMaterialVenta.objects.select_for_update().select_related(
        "expediente", "cliente"
    ).get(pk=requisicion_id)
    if not requisicion.proyectos_reviso_resultado_almacen:
        raise ErrorSolicitudCompra("Proyectos todavía no ha confirmado sus decisiones.")
    if requisicion.estado != RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS:
        raise ErrorSolicitudCompra("La requisición no está lista para Compras.")

    validaciones = list(
        ValidacionRequisicionAlmacen.objects.select_for_update()
        .select_related("detalle_requisicion", "producto_exacto__unidad")
        .filter(
            requisicion=requisicion,
            detalle_requisicion__activo=True,
            decision_proyectos__in=DECISIONES_COMPRA,
        )
        .order_by("detalle_requisicion__partida", "pk")
    )
    partidas_validas = [(item, _cantidad_compra(item)) for item in validaciones]
    partidas_validas = [(item, cantidad) for item, cantidad in partidas_validas if cantidad > 0]
    if not partidas_validas:
        raise ErrorSolicitudCompra("La requisición no contiene cantidades confirmadas para comprar.")

    solicitud, creada = SolicitudCompra.objects.get_or_create(
        requisicion_origen=requisicion,
        defaults={
            "origen": SolicitudCompra.Origen.SERVICIO,
            "flujo_comercial_version": SolicitudCompra.FlujoComercial.ALCANCE_V1,
            "prioridad": SolicitudCompra.Prioridad.NORMAL,
            "motivo": f"Faltantes confirmados de {requisicion.folio}.",
            "solicitada_por": usuario,
        },
    )
    for orden, (validacion, cantidad) in enumerate(partidas_validas, start=1):
        detalle = validacion.detalle_requisicion
        producto = validacion.producto_exacto
        partida, _ = PartidaSolicitudCompra.objects.get_or_create(
            validacion_origen=validacion,
            defaults={
                "solicitud": solicitud,
                "producto": producto,
                "unidad": producto.unidad if producto else None,
                "descripcion_snapshot": detalle.descripcion,
                "unidad_snapshot": detalle.unidad or (producto.unidad.clave if producto else "Sin unidad"),
                "cantidad_solicitada": cantidad,
                "producto_requiere_alta": validacion.producto_requiere_alta,
                "observaciones": validacion.observaciones_proyectos or "",
                "orden": orden,
            },
        )
        if partida.solicitud_id != solicitud.pk:
            raise ErrorSolicitudCompra("Una validación ya pertenece a otra solicitud de compra.")
        DestinoSolicitudCompra.objects.get_or_create(
            partida=partida,
            detalle_requisicion=detalle,
            defaults={
                "tipo": DestinoSolicitudCompra.Tipo.SERVICIO,
                "cantidad_asignada": partida.cantidad_solicitada,
            },
        )
        total_destinos = partida.destinos.aggregate(total=Sum("cantidad_asignada"))["total"] or Decimal("0")
        if total_destinos != partida.cantidad_solicitada:
            raise ErrorSolicitudCompra("La asignación de destinos no coincide con la cantidad solicitada.")

    if creada:
        registrar_evento_operativo(
            modulo="COMPRAS", accion="SOLICITUD_SERVICIO_RECIBIDA",
            resultado=EventoOperativo.Resultado.EXITOSO,
            descripcion="Se recibió una solicitud de compra originada por un servicio.",
            entidad_tipo="compras.SolicitudCompra", entidad_id=solicitud.pk,
            entidad_etiqueta=solicitud.folio, actor=usuario,
            expediente_id=requisicion.expediente_id,
            documento_referencia=requisicion.folio,
            referencias={"solicitud_id": solicitud.pk, "requisicion_id": requisicion.pk},
            metadatos={"origen": solicitud.origen, "partidas": len(partidas_validas)},
            clave_deduplicacion=f"compras:solicitud:requisicion:{requisicion.pk}",
            origen=EventoOperativo.Origen.WEB,
        )
        notificar_evento_flujo(
            evento="SOLICITUD_COMPRA_SERVICIO_CREADA", referencia_id=solicitud.pk,
            titulo="Nueva solicitud de compra",
            mensaje=f"{solicitud.folio} requiere atención de Compras.",
            modulo_origen="PROYECTOS", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
            tipo=NotificacionSistema.TipoNotificacion.ALERTA,
            url_destino=f"/compras/solicitudes/{solicitud.pk}/?embed=1",
            tab_id=f"compras-solicitud-{solicitud.pk}",
            tab_title=f"Compras - {solicitud.folio}", tab_icon="bi-cart-check",
        )
    return solicitud, creada


def _existencia_disponible(*, producto, almacen):
    return producto.existencias.filter(
        activo=True, ubicacion__activo=True, ubicacion__almacen=almacen,
    ).aggregate(total=Sum("cantidad_disponible"))["total"] or Decimal("0")


@transaction.atomic
def crear_solicitud_reabastecimiento(*, usuario, partidas, almacen, motivo, prioridad,
                                      clave_idempotencia):
    if not partidas:
        raise ErrorSolicitudCompra("Agrega al menos una partida.")
    if not almacen.activo:
        raise ErrorSolicitudCompra("El almacén seleccionado no está activo.")
    almacen = type(almacen).objects.select_for_update().get(pk=almacen.pk)

    solicitud, creada = SolicitudCompra.objects.get_or_create(
        clave_idempotencia=clave_idempotencia,
        defaults={
            "origen": SolicitudCompra.Origen.REABASTECIMIENTO,
            "flujo_comercial_version": SolicitudCompra.FlujoComercial.ALCANCE_V1,
            "prioridad": prioridad, "almacen_solicitante": almacen,
            "motivo": (motivo or "").strip(), "solicitada_por": usuario,
        },
    )
    if not creada:
        if solicitud.origen != SolicitudCompra.Origen.REABASTECIMIENTO:
            raise ErrorSolicitudCompra("La clave de reintento pertenece a otra operación.")
        return solicitud, False
    productos_catalogados = 0
    for datos in partidas:
        producto = datos.get("producto")
        unidad = producto.unidad if producto else datos.get("unidad")
        cantidad = Decimal(str(datos.get("cantidad")))
        descripcion = (datos.get("descripcion") or "").strip()
        if cantidad <= 0 or not unidad or (not producto and not descripcion):
            raise ErrorSolicitudCompra("Una partida contiene datos incompletos o una cantidad inválida.")
        if producto:
            descripcion = descripcion or producto.nombre
            productos_catalogados += 1
        partida = PartidaSolicitudCompra.objects.create(
            solicitud=solicitud, producto=producto, unidad=unidad,
            descripcion_snapshot=descripcion, unidad_snapshot=unidad.clave,
            cantidad_solicitada=cantidad, producto_requiere_alta=producto is None,
            observaciones=datos.get("observaciones") or "", orden=datos.get("orden") or 1,
            existencia_disponible_snapshot=(
                _existencia_disponible(producto=producto, almacen=almacen) if producto else None
            ),
        )
        DestinoSolicitudCompra.objects.create(
            partida=partida, tipo=DestinoSolicitudCompra.Tipo.STOCK,
            almacen_destino=almacen, cantidad_asignada=cantidad,
        )
        total_destinos = partida.destinos.aggregate(total=Sum("cantidad_asignada"))["total"] or Decimal("0")
        if total_destinos != partida.cantidad_solicitada:
            raise ErrorSolicitudCompra("La asignación de destinos no coincide con la cantidad solicitada.")
    registrar_evento_operativo(
        modulo="COMPRAS", accion="SOLICITUD_REABASTECIMIENTO_RECIBIDA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se recibió una solicitud manual de reabastecimiento.",
        entidad_tipo="compras.SolicitudCompra", entidad_id=solicitud.pk,
        entidad_etiqueta=solicitud.folio, actor=usuario,
        referencias={"solicitud_id": solicitud.pk, "almacen_id": almacen.pk},
        metadatos={"origen": solicitud.origen, "partidas": len(partidas),
                   "productos_catalogados": productos_catalogados},
        clave_deduplicacion=f"compras:solicitud:reabastecimiento:{solicitud.uuid}",
        origen=EventoOperativo.Origen.WEB,
    )
    notificar_evento_flujo(
        evento="SOLICITUD_REABASTECIMIENTO_CREADA", referencia_id=solicitud.pk,
        titulo="Solicitud de reabastecimiento",
        mensaje=f"{solicitud.folio} requiere atención de Compras.",
        modulo_origen="ALMACEN", modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        url_destino=f"/compras/solicitudes/{solicitud.pk}/?embed=1",
        tab_id=f"compras-solicitud-{solicitud.pk}",
        tab_title=f"Compras - {solicitud.folio}", tab_icon="bi-cart-check",
    )
    return solicitud, True


def _estado_global_revision(solicitud):
    estados = list(solicitud.partidas.values_list("estado_revision", flat=True))
    if not estados or all(e == PartidaSolicitudCompra.EstadoRevision.PENDIENTE for e in estados):
        return SolicitudCompra.Estado.RECIBIDA
    if any(e == PartidaSolicitudCompra.EstadoRevision.PENDIENTE for e in estados):
        return SolicitudCompra.Estado.REVISION_PARCIAL
    if all(e == PartidaSolicitudCompra.EstadoRevision.NO_PROCEDE for e in estados):
        return SolicitudCompra.Estado.NO_PROCEDE
    return SolicitudCompra.Estado.REVISADA


@transaction.atomic
def revisar_partida_solicitud(*, partida_id, usuario, decision, observaciones=""):
    partida = PartidaSolicitudCompra.objects.select_for_update().select_related(
        "solicitud__requisicion_origen", "solicitud__almacen_solicitante"
    ).get(pk=partida_id, solicitud__activo=True)
    if decision not in PartidaSolicitudCompra.EstadoRevision.values:
        raise ErrorSolicitudCompra("La decisión de revisión no es válida.")
    observaciones = (observaciones or "").strip()
    if decision == PartidaSolicitudCompra.EstadoRevision.NO_PROCEDE and not observaciones:
        raise ErrorSolicitudCompra("Indica el motivo por el que la partida no procede.")
    anterior = partida.estado_revision
    partida.estado_revision = decision
    partida.revision_observaciones = observaciones
    partida.revisada_por = usuario
    partida.fecha_revision = timezone.now()
    partida.save(update_fields=[
        "estado_revision", "revision_observaciones", "revisada_por", "fecha_revision",
    ])
    solicitud = SolicitudCompra.objects.select_for_update().get(pk=partida.solicitud_id)
    nuevo_estado = _estado_global_revision(solicitud)
    if solicitud.estado != nuevo_estado:
        solicitud.estado = nuevo_estado
        solicitud.save(update_fields=["estado", "actualizado_en"])
    registrar_evento_operativo(
        modulo="COMPRAS", accion="PARTIDA_SOLICITUD_COMPRA_REVISADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Compras registró la revisión de una partida de solicitud.",
        entidad_tipo="compras.PartidaSolicitudCompra", entidad_id=partida.pk,
        entidad_etiqueta=solicitud.folio, actor=usuario,
        referencias={"solicitud_id": solicitud.pk, "partida_id": partida.pk},
        metadatos={"decision_anterior": anterior, "decision_nueva": decision},
        origen=EventoOperativo.Origen.WEB,
    )
    if decision == PartidaSolicitudCompra.EstadoRevision.NO_PROCEDE:
        destino = (NotificacionSistema.ModuloDestino.PROYECTOS
                   if solicitud.origen == SolicitudCompra.Origen.SERVICIO
                   else NotificacionSistema.ModuloDestino.ALMACEN)
        notificar_evento_flujo(
            evento="PARTIDA_SOLICITUD_COMPRA_NO_PROCEDE", referencia_id=partida.pk,
            titulo="Partida de compra no procede",
            mensaje=f"Compras marcó una partida de {solicitud.folio} como no procedente.",
            modulo_origen="COMPRAS", modulo_destino=destino,
            tipo=NotificacionSistema.TipoNotificacion.ALERTA,
            url_destino=f"/compras/solicitudes/{solicitud.pk}/?embed=1",
            tab_id=f"compras-solicitud-{solicitud.pk}",
            tab_title=f"Compras - {solicitud.folio}", tab_icon="bi-cart-check",
            reactivar_si_resuelta=True,
        )
    return partida, solicitud
