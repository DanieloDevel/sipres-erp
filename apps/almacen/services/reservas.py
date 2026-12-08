from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    AlmacenFisico,
    ExistenciaAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ReservaMaterialAlmacen,
)
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario


CERO = Decimal("0.00")


class ErrorReservaMaterial(ValueError):
    """Error funcional que no debe dejar cambios parciales de inventario."""


@dataclass(frozen=True)
class ResultadoReservaMaterial:
    cantidad_modificada: Decimal
    cantidad_reservada: Decimal
    cantidad_pendiente: Decimal
    completa: bool
    sin_cambios: bool = False


def _validar_preparacion_modificable(
    detalle, para_reservar=True, permitir_longitudinal=False
):
    from .preparaciones import (
        ErrorSolicitudPreparacion,
        asegurar_preparacion_enviada_almacen,
    )
    from apps.ventas.models import RequisicionMaterialVenta

    if (
        detalle.preparacion.requisicion.estado
        == RequisicionMaterialVenta.EstadoRequisicion.GENERADA
    ):
        raise ErrorReservaMaterial(
            "La requisición todavía no fue enviada a Almacén."
        )
    try:
        asegurar_preparacion_enviada_almacen(detalle.preparacion)
    except ErrorSolicitudPreparacion as exc:
        raise ErrorReservaMaterial(str(exc)) from exc

    estados_modificables = {
        PreparacionServicioAlmacen.Estado.PENDIENTE,
        PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL,
    }

    if detalle.preparacion.estado not in estados_modificables:
        raise ErrorReservaMaterial(
            "La preparación ya no admite cambios de material reservado."
        )

    if not para_reservar:
        return

    if detalle.estado == PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL:
        raise ErrorReservaMaterial(
            "La partida espera material adquirido; no puede apartarse la existencia actual."
        )

    if detalle.estado == PreparacionServicioDetalle.Estado.OMITIDO:
        raise ErrorReservaMaterial("La partida está omitida de la preparación.")

    if not detalle.producto_id:
        raise ErrorReservaMaterial(
            "La partida no tiene un producto de Almacén relacionado."
        )

    if not detalle.producto.activo:
        raise ErrorReservaMaterial("El producto de la partida está inactivo.")

    if detalle.producto.es_longitudinal and not detalle.producto.control_longitudinal:
        raise ErrorReservaMaterial("Regulariza las presentaciones físicas del producto antes de apartarlo.")
    if detalle.producto.control_longitudinal and not permitir_longitudinal:
        raise ErrorReservaMaterial(
            "Este producto se aparta seleccionando unidades físicas longitudinales."
        )


def _estado_por_cantidades(cantidad_objetivo, cantidad_reservada):
    if cantidad_objetivo > CERO and cantidad_reservada >= cantidad_objetivo:
        return PreparacionServicioDetalle.Estado.APARTADO

    if cantidad_reservada > CERO:
        return PreparacionServicioDetalle.Estado.PARCIAL

    return PreparacionServicioDetalle.Estado.PENDIENTE


def _actualizar_estado_detalle(detalle, cantidad_reservada):
    estado = _estado_por_cantidades(
        detalle.cantidad_objetivo or CERO,
        cantidad_reservada,
    )

    if detalle.estado != estado:
        detalle.estado = estado
        detalle.save(update_fields=["estado", "actualizado_en"])

    return estado


def _resultado(cantidad_modificada, cantidad_objetivo, cantidad_reservada, **kwargs):
    pendiente = max(cantidad_objetivo - cantidad_reservada, CERO)
    return ResultadoReservaMaterial(
        cantidad_modificada=cantidad_modificada,
        cantidad_reservada=cantidad_reservada,
        cantidad_pendiente=pendiente,
        completa=cantidad_objetivo > CERO and pendiente == CERO,
        **kwargs,
    )


@transaction.atomic
def reservar_material_detalle(detalle_id, usuario=None):
    """
    Reserva el faltante posible de una partida en ubicaciones concretas.

    La partida serializa reintentos del mismo detalle y las existencias se
    bloquean por llave primaria para evitar sobreapartados y reducir bloqueos
    cruzados. La ubicación predeterminada se consume primero cuando tiene stock.
    """

    detalle = (
        PreparacionServicioDetalle.objects.select_for_update()
        .select_related(
            "preparacion",
            "producto",
            "producto__ubicacion_predeterminada",
        )
        .get(pk=detalle_id)
    )
    _validar_preparacion_modificable(detalle)

    cantidad_objetivo = detalle.cantidad_objetivo or CERO
    if cantidad_objetivo <= CERO:
        raise ErrorReservaMaterial(
            "La partida no tiene una cantidad objetivo mayor que cero."
        )

    reservas_activas = list(
        ReservaMaterialAlmacen.objects.select_for_update()
        .filter(
            detalle_preparacion=detalle,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by("existencia_id", "pk")
    )

    cantidad_reservada = sum(
        (reserva.cantidad for reserva in reservas_activas),
        CERO,
    )

    if cantidad_reservada > cantidad_objetivo:
        raise ErrorReservaMaterial(
            "La partida tiene más material reservado que su cantidad objetivo."
        )

    pendiente = max(cantidad_objetivo - cantidad_reservada, CERO)

    if pendiente == CERO:
        _actualizar_estado_detalle(detalle, cantidad_reservada)
        return _resultado(
            CERO,
            cantidad_objetivo,
            cantidad_reservada,
            sin_cambios=True,
        )

    existencias = list(
        ExistenciaAlmacen.objects.select_for_update()
        .filter(
            producto_id=detalle.producto_id,
            activo=True,
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        .order_by("pk")
    )

    existencias_ids = {existencia.pk for existencia in existencias}
    if any(
        reserva.existencia_id not in existencias_ids for reserva in reservas_activas
    ):
        raise ErrorReservaMaterial(
            "Existe una reserva activa asociada a otra existencia o producto."
        )

    ubicacion_preferida_id = detalle.producto.ubicacion_predeterminada_id
    existencias.sort(
        key=lambda existencia: (
            existencia.ubicacion_id != ubicacion_preferida_id,
            existencia.pk,
        )
    )

    disponible_total = sum(
        (existencia.cantidad_disponible or CERO for existencia in existencias),
        CERO,
    )
    cantidad_a_reservar = min(pendiente, disponible_total)

    if cantidad_a_reservar <= CERO:
        if cantidad_reservada > CERO:
            _actualizar_estado_detalle(detalle, cantidad_reservada)
            return _resultado(
                CERO,
                cantidad_objetivo,
                cantidad_reservada,
                sin_cambios=True,
            )

        raise ErrorReservaMaterial(
            f"No hay existencia disponible de {detalle.producto.nombre}."
        )

    restante = cantidad_a_reservar
    reservas_creadas = []

    for existencia in existencias:
        disponible = existencia.cantidad_disponible or CERO
        if disponible <= CERO:
            continue

        asignada = min(disponible, restante)
        if asignada <= CERO:
            break

        reserva = ReservaMaterialAlmacen.objects.create(
            detalle_preparacion=detalle,
            existencia=existencia,
            cantidad=asignada,
            reservada_por=usuario,
        )
        reservas_creadas.append(reserva)

        existencia.cantidad_reservada += asignada
        existencia.save(
            update_fields=[
                "cantidad_reservada",
                "cantidad_disponible",
                "actualizado_en",
            ]
        )
        restante -= asignada

        if restante <= CERO:
            break

    cantidad_reservada += cantidad_a_reservar
    _actualizar_estado_detalle(detalle, cantidad_reservada)
    expediente = detalle.preparacion.requisicion.expediente
    registrar_evento_inventario(
        accion="RESERVA_MATERIAL_REGISTRADA",
        descripcion="Se registró una reserva de material para una preparación.",
        entidad_tipo="PreparacionServicioDetalle", entidad_id=detalle.pk,
        entidad_etiqueta=str(detalle.producto), actor=usuario,
        antes={"saldos": {"reservado": cantidad_reservada - cantidad_a_reservar}},
        despues={"saldos": {"reservado": cantidad_reservada}},
        referencias={
            "producto_id": detalle.producto_id,
            "detalle_preparacion_id": detalle.pk,
            "preparacion_id": detalle.preparacion_id,
            "requisicion_id": detalle.preparacion.requisicion_id,
            "expediente_id": expediente.pk,
            "reserva_ids": [reserva.pk for reserva in reservas_creadas],
            "existencia_ids": [reserva.existencia_id for reserva in reservas_creadas],
        },
        metadatos={
            "cantidad": cantidad_a_reservar,
            "cantidad_objetivo": cantidad_objetivo,
            "cantidad_reservada": cantidad_reservada,
            "cantidad_pendiente": max(cantidad_objetivo - cantidad_reservada, CERO),
            "total_reservas": len(reservas_creadas),
        },
        documento_referencia=getattr(detalle.preparacion.requisicion, "folio", ""),
        expediente_id=expediente.pk,
        clave_deduplicacion=(
            "almacen:reserva-material:" + ",".join(str(reserva.pk) for reserva in reservas_creadas)
        ),
    )

    return _resultado(
        cantidad_a_reservar,
        cantidad_objetivo,
        cantidad_reservada,
    )


@transaction.atomic
def liberar_reservas_detalle(detalle_id, usuario=None):
    """Libera de forma idempotente todas las reservas activas de una partida."""

    detalle = (
        PreparacionServicioDetalle.objects.select_for_update()
        .select_related("preparacion", "producto")
        .get(pk=detalle_id)
    )
    _validar_preparacion_modificable(detalle, para_reservar=False)

    reservas = list(
        ReservaMaterialAlmacen.objects.select_for_update()
        .filter(
            detalle_preparacion=detalle,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by("existencia_id", "pk")
    )

    reservas_protegidas_ids = set(
        ReservaMaterialAlmacen.objects.select_for_update()
        .filter(
            pk__in=[reserva.pk for reserva in reservas],
            origen_compra_protegida__isnull=False,
        )
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    if reservas_protegidas_ids:
        raise ErrorReservaMaterial(
            "El material adquirido para este servicio tiene una reserva "
            "protegida y no puede liberarse desde la preparación general."
        )

    cantidad_objetivo = detalle.cantidad_objetivo or CERO

    if not reservas:
        if detalle.estado in {
            PreparacionServicioDetalle.Estado.APARTADO,
            PreparacionServicioDetalle.Estado.PARCIAL,
        }:
            _actualizar_estado_detalle(detalle, CERO)

        return _resultado(
            CERO,
            cantidad_objetivo,
            CERO,
            sin_cambios=True,
        )

    existencias = {
        existencia.pk: existencia
        for existencia in ExistenciaAlmacen.objects.select_for_update()
        .filter(pk__in={reserva.existencia_id for reserva in reservas})
        .order_by("pk")
    }
    cantidad_liberada = CERO
    ahora = timezone.now()

    for reserva in reservas:
        existencia = existencias.get(reserva.existencia_id)
        if not existencia:
            raise ErrorReservaMaterial(
                "No se encontró la existencia vinculada con una reserva activa."
            )

        if existencia.cantidad_reservada < reserva.cantidad:
            raise ErrorReservaMaterial(
                "La existencia reservada no coincide con el historial de reservas."
            )

        existencia.cantidad_reservada -= reserva.cantidad
        existencia.save(
            update_fields=[
                "cantidad_reservada",
                "cantidad_disponible",
                "actualizado_en",
            ]
        )

        reserva.estado = ReservaMaterialAlmacen.Estado.LIBERADA
        reserva.liberada_por = usuario
        reserva.fecha_liberacion = ahora
        reserva.save(
            update_fields=[
                "estado",
                "liberada_por",
                "fecha_liberacion",
                "actualizado_en",
            ]
        )
        cantidad_liberada += reserva.cantidad

    _actualizar_estado_detalle(detalle, CERO)
    expediente = detalle.preparacion.requisicion.expediente
    registrar_evento_inventario(
        accion="RESERVA_MATERIAL_LIBERADA",
        descripcion="Se liberaron reservas de material de una preparación.",
        entidad_tipo="PreparacionServicioDetalle", entidad_id=detalle.pk,
        entidad_etiqueta=str(detalle.producto), actor=usuario,
        antes={"saldos": {"reservado": cantidad_liberada}},
        despues={"saldos": {"reservado": CERO}},
        referencias={
            "producto_id": detalle.producto_id,
            "detalle_preparacion_id": detalle.pk,
            "preparacion_id": detalle.preparacion_id,
            "requisicion_id": detalle.preparacion.requisicion_id,
            "expediente_id": expediente.pk,
            "reserva_ids": [reserva.pk for reserva in reservas],
            "existencia_ids": [reserva.existencia_id for reserva in reservas],
        },
        metadatos={
            "cantidad": cantidad_liberada,
            "cantidad_objetivo": cantidad_objetivo,
            "cantidad_reservada": CERO,
            "cantidad_pendiente": cantidad_objetivo,
            "total_reservas": len(reservas),
        },
        documento_referencia=getattr(detalle.preparacion.requisicion, "folio", ""),
        expediente_id=expediente.pk,
        clave_deduplicacion=(
            "almacen:liberacion-reserva:" + ",".join(str(reserva.pk) for reserva in reservas)
        ),
    )

    return _resultado(
        cantidad_liberada,
        cantidad_objetivo,
        CERO,
    )
