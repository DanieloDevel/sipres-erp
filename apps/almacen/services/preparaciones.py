from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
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


@transaction.atomic
def cerrar_preparacion_para_entrega(preparacion_id, usuario=None):
    """Valida y bloquea una preparación antes de su entrega física."""

    preparacion = PreparacionServicioAlmacen.objects.select_for_update().get(
        pk=preparacion_id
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
        .select_related("detalle_requisicion")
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

    detalles_omitidos_ids = {
        detalle.pk
        for detalle in detalles
        if detalle.estado == PreparacionServicioDetalle.Estado.OMITIDO
    }
    if any(
        reservado_por_detalle.get(detalle_id, CERO) > CERO
        for detalle_id in detalles_omitidos_ids
    ):
        raise ErrorCierrePreparacion(
            "Hay reservas activas vinculadas con partidas omitidas."
        )

    partidas_incompletas = []
    total_reservado = CERO

    for detalle in detalles_operativos:
        objetivo = detalle.cantidad_objetivo or CERO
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

    return ResultadoCierrePreparacion(
        preparacion_id=preparacion.pk,
        total_partidas=len(detalles_operativos),
        total_reservado=total_reservado,
    )
