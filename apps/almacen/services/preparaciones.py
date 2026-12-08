from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from apps.sistema.services.auditoria_servicios import registrar_evento_servicio
from django.utils import timezone

from apps.almacen.models import (
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ReservaLongitudinalAlmacen,
    ReservaMaterialAlmacen,
)


CERO = Decimal("0.00")


class ErrorCierrePreparacion(ValueError):
    """Error funcional que impide cerrar una preparación incompleta."""


@dataclass(frozen=True)
class ResultadoCierrePreparacion:
    preparacion_id: int
    total_partidas: int
    total_reservado: Decimal
    sin_cambios: bool = False



class ErrorSolicitudPreparacion(ValueError):
    """Error funcional al solicitar una visita para preparación."""


def preparacion_enviada_almacen(preparacion):
    """Distingue el borrador de Proyectos de una visita autorizada para Almacén."""
    if preparacion.numero_visita == 1:
        from apps.ventas.models import RequisicionMaterialVenta

        return (
            preparacion.requisicion.estado
            != RequisicionMaterialVenta.EstadoRequisicion.GENERADA
        )
    return preparacion.fecha_solicitud is not None


def asegurar_preparacion_enviada_almacen(preparacion):
    if not preparacion_enviada_almacen(preparacion):
        raise ErrorSolicitudPreparacion(
            "La visita todavía no fue enviada a Almacén."
        )


@transaction.atomic
def enviar_visita_sucesiva_almacen(preparacion_id, usuario):
    """Autoriza expresamente a Almacén una visita N ya definida y programada."""
    from apps.recursos_humanos.services.instaladores_service import (
        persona_puede_ser_responsable_tecnico,
        responsables_tecnicos_servicio_activos,
    )

    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion__expediente")
        .prefetch_related("instaladores_programados", "instaladores_operativos")
        .get(pk=preparacion_id)
    )
    if preparacion.numero_visita <= 1:
        raise ErrorSolicitudPreparacion(
            "Esta operación corresponde únicamente a visitas sucesivas."
        )
    if preparacion.fecha_solicitud:
        return preparacion, False
    if preparacion.requisicion.expediente.estado == "CERRADO":
        raise ErrorSolicitudPreparacion("El servicio ya está cerrado.")
    if not preparacion.fecha_programada:
        raise ErrorSolicitudPreparacion(
            "Programa la fecha del servicio antes de enviarla a Almacén."
        )
    personas_programadas = list(preparacion.instaladores_operativos.all())
    trabajadores_legacy = list(
        preparacion.instaladores_programados.filter(identidad_operativa__isnull=True)
    )
    personas_validas = all(
        persona_puede_ser_responsable_tecnico(persona)
        for persona in personas_programadas
    )
    ids_legacy = {item.pk for item in trabajadores_legacy}
    ids_legacy_vigentes = set(
        responsables_tecnicos_servicio_activos()
        .filter(pk__in=ids_legacy)
        .values_list("pk", flat=True)
    )
    if (
        not personas_programadas and not ids_legacy
    ) or not personas_validas or ids_legacy != ids_legacy_vigentes:
        raise ErrorSolicitudPreparacion(
            "La visita debe tener al menos un técnico activo válido."
        )
    preparacion.estado = PreparacionServicioAlmacen.Estado.EN_PREPARACION
    preparacion.solicitada_por = usuario
    preparacion.fecha_solicitud = timezone.now()
    preparacion.iniciada_por = usuario
    preparacion.fecha_inicio = timezone.now()
    preparacion.save(
        update_fields=[
            "estado", "solicitada_por", "fecha_solicitud", "iniciada_por",
            "fecha_inicio", "actualizado_en",
        ]
    )

    return preparacion, True


@transaction.atomic
def crear_borrador_visita_inicial(requisicion_id, usuario):
    """Crea la visita 1 únicamente para programarla antes del envío a Almacén."""
    from apps.ventas.models import RequisicionMaterialVenta

    requisicion = RequisicionMaterialVenta.objects.select_for_update().get(
        pk=requisicion_id,
        activo=True,
    )
    if requisicion.estado != RequisicionMaterialVenta.EstadoRequisicion.GENERADA:
        raise ErrorSolicitudPreparacion(
            "Solo una requisición generada puede preparar su programación inicial."
        )

    preparacion, creada = PreparacionServicioAlmacen.objects.get_or_create(
        requisicion=requisicion,
        numero_visita=1,
        defaults={"estado": PreparacionServicioAlmacen.Estado.PENDIENTE},
    )
    return preparacion, creada


@transaction.atomic
def solicitar_visita_inicial(requisicion_id, usuario):
    """
    Crea o recupera la visita inicial solicitada por Proyectos.

    No inicia la preparación física.
    Esa acción corresponde posteriormente a Almacén.
    """
    from apps.ventas.models import (
        ExpedienteServicio,
        RequisicionMaterialVenta,
    )

    requisicion = (
        RequisicionMaterialVenta.objects
        .select_for_update()
        .select_related("expediente")
        .get(
            pk=requisicion_id,
            activo=True,
        )
    )

    if (
        requisicion.expediente.estado
        == ExpedienteServicio.EstadoExpediente.CERRADO
    ):
        raise ErrorSolicitudPreparacion(
            "El servicio ya está cerrado."
        )

    if not requisicion.resultado_almacen_enviado:
        raise ErrorSolicitudPreparacion(
            "Almacén todavía no ha enviado el resultado de la revisión."
        )

    if not requisicion.proyectos_reviso_resultado_almacen:
        raise ErrorSolicitudPreparacion(
            "Proyectos todavía no ha confirmado sus decisiones."
        )

    estados_permitidos = {
        RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
        RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
    }

    if requisicion.estado not in estados_permitidos:
        raise ErrorSolicitudPreparacion(
            "La requisición todavía no está lista para solicitar preparación."
        )

    preparacion, creada = (
        PreparacionServicioAlmacen.objects.get_or_create(
            requisicion=requisicion,
            numero_visita=1,
            defaults={
                "estado": PreparacionServicioAlmacen.Estado.PENDIENTE,
                "solicitada_por": usuario,
                "fecha_solicitud": timezone.now(),
            },
        )
    )

    # Compatibilidad con registros creados previamente sin
    # información formal de solicitud.
    campos_actualizados = []

    if preparacion.solicitada_por_id is None:
        preparacion.solicitada_por = usuario
        campos_actualizados.append("solicitada_por")

    if preparacion.fecha_solicitud is None:
        preparacion.fecha_solicitud = timezone.now()
        campos_actualizados.append("fecha_solicitud")

    if campos_actualizados:
        campos_actualizados.append("actualizado_en")
        preparacion.save(update_fields=campos_actualizados)

    return preparacion, creada

@transaction.atomic
def cerrar_preparacion_para_entrega(preparacion_id, usuario=None):
    """Valida y bloquea una preparación antes de su entrega física."""

    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion")
        .get(pk=preparacion_id)
    )
    from apps.ventas.models import RequisicionMaterialVenta

    try:
        asegurar_preparacion_enviada_almacen(preparacion)
    except ErrorSolicitudPreparacion as exc:
        raise ErrorCierrePreparacion(str(exc)) from exc

    if (
        preparacion.requisicion.estado
        == RequisicionMaterialVenta.EstadoRequisicion.GENERADA
    ):
        raise ErrorCierrePreparacion(
            "La requisición todavía no fue enviada a Almacén."
        )

    if preparacion.estado == PreparacionServicioAlmacen.Estado.LISTA_ENTREGA:
        return ResultadoCierrePreparacion(
            preparacion_id=preparacion.pk,
            total_partidas=preparacion.detalles.exclude(
                estado=PreparacionServicioDetalle.Estado.OMITIDO
            ).count(),
            total_reservado=sum(
                preparacion.detalles.filter(
                    reservas__estado=ReservaMaterialAlmacen.Estado.ACTIVA
                ).values_list("reservas__cantidad", flat=True),
                CERO,
            ) + sum(
                preparacion.detalles.filter(
                    reservas_longitudinales__estado=(
                        ReservaLongitudinalAlmacen.Estado.ACTIVA
                    )
                ).values_list(
                    "reservas_longitudinales__metraje_aplicado", flat=True
                ),
                CERO,
            ),
            sin_cambios=True,
        )

    if preparacion.estado in {
        PreparacionServicioAlmacen.Estado.ENTREGADA,
        PreparacionServicioAlmacen.Estado.CANCELADA,
    }:
        raise ErrorCierrePreparacion(
            "La preparación ya fue entregada o cancelada y no puede cerrarse."
        )

    if preparacion.estado not in {
        PreparacionServicioAlmacen.Estado.PENDIENTE,
        PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL,
    }:
        raise ErrorCierrePreparacion(
            "El estado actual de la preparación no permite cerrarla."
        )

    detalles = list(
        PreparacionServicioDetalle.objects.select_for_update()
        .select_related("detalle_requisicion", "producto")
        .filter(preparacion=preparacion)
        .order_by("pk")
    )
    detalles_operativos = [
        detalle
        for detalle in detalles
        if detalle.estado != PreparacionServicioDetalle.Estado.OMITIDO
    ]

    if not detalles_operativos:
        raise ErrorCierrePreparacion(
            "La preparación no contiene partidas para entregar."
        )

    reservas = list(
        ReservaMaterialAlmacen.objects.select_for_update()
        .filter(
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by("detalle_preparacion_id", "existencia_id", "pk")
    )
    reservado_por_detalle = {}

    for reserva in reservas:
        reservado_por_detalle.setdefault(reserva.detalle_preparacion_id, CERO)
        reservado_por_detalle[reserva.detalle_preparacion_id] += reserva.cantidad

    reservas_longitudinales = list(
        ReservaLongitudinalAlmacen.objects.select_for_update()
        .filter(
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaLongitudinalAlmacen.Estado.ACTIVA,
        )
        .order_by("detalle_preparacion_id", "unidad_id", "pk")
    )
    reservado_longitudinal_por_detalle = {}
    for reserva in reservas_longitudinales:
        reservado_longitudinal_por_detalle.setdefault(
            reserva.detalle_preparacion_id, CERO
        )
        reservado_longitudinal_por_detalle[
            reserva.detalle_preparacion_id
        ] += reserva.metraje_aplicado

    detalles_omitidos_ids = {
        detalle.pk
        for detalle in detalles
        if detalle.estado == PreparacionServicioDetalle.Estado.OMITIDO
    }
    if any(
        reservado_por_detalle.get(detalle_id, CERO) > CERO
        or reservado_longitudinal_por_detalle.get(detalle_id, CERO) > CERO
        for detalle_id in detalles_omitidos_ids
    ):
        raise ErrorCierrePreparacion(
            "Hay reservas activas vinculadas con partidas omitidas."
        )

    partidas_incompletas = []
    total_reservado = CERO

    for detalle in detalles_operativos:
        objetivo = detalle.cantidad_objetivo or CERO
        if detalle.producto_id and detalle.producto.control_longitudinal:
            reservado = reservado_longitudinal_por_detalle.get(detalle.pk, CERO)
        else:
            reservado = reservado_por_detalle.get(detalle.pk, CERO)
        total_reservado += reservado

        if (
            objetivo <= CERO
            or reservado != objetivo
            or detalle.estado != PreparacionServicioDetalle.Estado.APARTADO
        ):
            partidas_incompletas.append(detalle)

    if partidas_incompletas:
        referencias = ", ".join(
            str(
                detalle.detalle_requisicion.partida
                if detalle.detalle_requisicion_id
                else detalle.pk
            )
            for detalle in partidas_incompletas[:8]
        )
        sufijo = "…" if len(partidas_incompletas) > 8 else ""
        raise ErrorCierrePreparacion(
            (
                f"Hay {len(partidas_incompletas)} partida(s) sin apartado "
                f"completo: {referencias}{sufijo}."
            )
        )

    if total_reservado <= CERO:
        raise ErrorCierrePreparacion(
            "La preparación no tiene material reservado para entregar."
        )

    preparacion.estado = PreparacionServicioAlmacen.Estado.LISTA_ENTREGA
    preparacion.lista_entrega_por = usuario
    preparacion.fecha_lista_entrega = timezone.now()
    preparacion.save(
        update_fields=[
            "estado",
            "lista_entrega_por",
            "fecha_lista_entrega",
            "actualizado_en",
        ]
    )

    registrar_evento_servicio(
        modulo="ALMACEN", accion="PREPARACION_LISTA_ENTREGA",
        descripcion=f"La preparación {preparacion.pk} quedó lista para entrega.",
        entidad_tipo="almacen.PreparacionServicioAlmacen", entidad_id=preparacion.pk,
        entidad_etiqueta=f"Preparación {preparacion.pk}", actor=usuario,
        expediente=preparacion.requisicion.expediente,
        despues={"estado": {"codigo": preparacion.estado}},
        referencias={"preparacion_id": preparacion.pk, "requisicion_id": preparacion.requisicion_id},
        metadatos={"total_partidas": len(detalles_operativos), "cantidad": str(total_reservado)},
        clave_deduplicacion=f"servicio:preparacion-lista:{preparacion.pk}",
    )

    return ResultadoCierrePreparacion(
        preparacion_id=preparacion.pk,
        total_partidas=len(detalles_operativos),
        total_reservado=total_reservado,
    )
