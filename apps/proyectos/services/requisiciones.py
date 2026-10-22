from django.db import transaction
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo
from apps.sistema.services.auditoria_ventas import registrar_evento_ventas

from apps.ventas.models import (
    Cotizacion,
    CotizacionDetalle,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
)


def cotizacion_detalle_es_material(detalle):
    return detalle.tipo in [
        CotizacionDetalle.TipoConcepto.MATERIAL,
        CotizacionDetalle.TipoConcepto.EQUIPO,
        CotizacionDetalle.TipoConcepto.OTRO,
    ]


@transaction.atomic
def generar_requisicion_material_desde_cotizacion(cotizacion, usuario=None):
    cotizacion = Cotizacion.objects.select_for_update().get(pk=cotizacion.pk)
    if cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
        raise ValueError("Una cotización adicional posterior al servicio no genera logística.")

    requisicion, creada = RequisicionMaterialVenta.objects.get_or_create(
        cotizacion=cotizacion,
        defaults={
            "expediente": cotizacion.expediente,
            "cliente": cotizacion.cliente,
            "estado": RequisicionMaterialVenta.EstadoRequisicion.GENERADA,
            "generada_por": usuario,
            "observaciones": (
                f"Requisición generada automáticamente desde la cotización {cotizacion.folio}."
            ),
        },
    )

    if not creada:
        return requisicion, False

    detalles_materiales = cotizacion.detalles.filter(activo=True).order_by(
        "partida", "id"
    )

    partida_requisicion = 1

    for detalle in detalles_materiales:
        if not cotizacion_detalle_es_material(detalle):
            continue

        RequisicionMaterialVentaDetalle.objects.create(
            requisicion=requisicion,
            cotizacion_detalle=detalle,
            producto_cotizable=detalle.producto_cotizable,
            partida=partida_requisicion,
            tipo=detalle.tipo,
            descripcion=detalle.descripcion,
            cantidad_requerida=detalle.cantidad,
            unidad=detalle.unidad,
            observaciones=detalle.observaciones,
        )

        partida_requisicion += 1

    return requisicion, True


@transaction.atomic
def generar_y_enviar_requisicion_inicial(cotizacion_id, usuario=None):
    """Genera y entrega una sola requisición a Almacén sin reservar stock."""
    from apps.almacen.services.preparaciones import crear_borrador_visita_inicial
    from apps.ventas.models import ExpedienteServicio

    cotizacion = Cotizacion.objects.select_for_update().select_related(
        "expediente", "cliente"
    ).get(pk=cotizacion_id, activo=True)
    if cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
        raise ValueError("Una cotización adicional posterior al servicio no genera requisición.")
    ExpedienteServicio.objects.select_for_update().get(pk=cotizacion.expediente_id)
    requisicion = (
        RequisicionMaterialVenta.objects.select_for_update()
        .filter(expediente_id=cotizacion.expediente_id, activo=True)
        .exclude(estado=RequisicionMaterialVenta.EstadoRequisicion.CANCELADA)
        .order_by("pk").first()
    )
    creada = False
    if requisicion is None:
        requisicion, creada = generar_requisicion_material_desde_cotizacion(
            cotizacion, usuario=usuario
        )
    preparacion = requisicion.preparaciones_almacen.select_for_update().filter(
        numero_visita=1
    ).first()
    if preparacion is None:
        if requisicion.estado != RequisicionMaterialVenta.EstadoRequisicion.GENERADA:
            raise ValueError("La requisición operativa no tiene su preparación inicial.")
        preparacion, _ = crear_borrador_visita_inicial(requisicion.pk, usuario)
    enviada = False
    if requisicion.estado == RequisicionMaterialVenta.EstadoRequisicion.GENERADA:
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN
        requisicion.fecha_envio_almacen = timezone.now()
        requisicion.save(update_fields=["estado", "fecha_envio_almacen", "actualizado_en"])
        enviada = True
    if creada:
        registrar_evento_ventas(
            accion="REQUISICION_INICIAL_GENERADA",
            descripcion=f"Se generó y envió la requisición inicial {requisicion.folio}.",
            actor=usuario, cotizacion=cotizacion,
            entidad_tipo="ventas.RequisicionMaterialVenta", entidad_id=requisicion.pk,
            entidad_etiqueta=requisicion.folio,
            despues={"estado": {"codigo": requisicion.estado}},
            referencias={"requisicion_id": requisicion.pk},
            metadatos={"causa": "ACTIVACION_OPERATIVA"},
            clave_deduplicacion=f"ventas:requisicion-inicial:{requisicion.pk}",
        )
    notificar_evento_flujo(
        evento="REQUISICION_ENVIADA_ALMACEN", referencia_id=requisicion.pk,
        titulo="Nueva requisición de material",
        mensaje=f"{requisicion.folio} · {requisicion.cliente.nombre_comercial}",
        modulo_origen="VENTAS", modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        url_destino="/almacen/requisiciones/?embed=1", tab_id="almacen-requisiciones",
        tab_title="Almacén - Requisiciones", tab_icon="bi-box-seam",
    )
    notificar_evento_flujo(
        evento="VISITA_PENDIENTE_PROGRAMACION_DIRECCION", referencia_id=preparacion.pk,
        titulo="Servicio listo para programar",
        mensaje=f"Dirección debe programar la visita inicial de {requisicion.folio}.",
        modulo_origen="VENTAS", modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino=f"/direccion/servicios/requisiciones/{requisicion.pk}/visitas/{preparacion.pk}/programar/?embed=1",
        tab_id=f"direccion-programar-servicio-{preparacion.pk}",
        tab_title="Dirección - Programar servicio", tab_icon="bi-calendar-check",
    )
    return requisicion, preparacion, creada, enviada
