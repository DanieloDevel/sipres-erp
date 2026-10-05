from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.ventas.models import (
    Cliente,
    ControlAnticipoCotizacion,
    Cotizacion,
    PagoCotizacion,
)


class ErrorPagoCotizacion(ValueError):
    pass


def _crear_control(cotizacion, usuario):
    es_cliente_nuevo = (
        cotizacion.cliente
        and cotizacion.cliente.tipo_cliente == Cliente.TipoCliente.NUEVO
    )
    porcentaje = Decimal("70.00") if es_cliente_nuevo else Decimal("0.00")
    control = ControlAnticipoCotizacion.objects.create(
        cotizacion=cotizacion,
        porcentaje_requerido=porcentaje,
        solicitado_por=usuario,
        fecha_solicitud=timezone.localdate() if es_cliente_nuevo else None,
        estado=(
            ControlAnticipoCotizacion.EstadoAnticipo.SOLICITADO
            if es_cliente_nuevo
            else ControlAnticipoCotizacion.EstadoAnticipo.PENDIENTE_CONFIGURAR
        ),
    )
    control.monto_requerido = control.calcular_monto_requerido()
    control.save(update_fields=["monto_requerido", "actualizado_en"])
    return control


@transaction.atomic
def obtener_o_crear_control_anticipo(cotizacion_id, usuario=None):
    cotizacion = Cotizacion.objects.select_for_update().select_related("cliente").get(
        pk=cotizacion_id
    )
    control = ControlAnticipoCotizacion.objects.select_for_update().filter(
        cotizacion=cotizacion
    ).first()
    return control or _crear_control(cotizacion, usuario)


@transaction.atomic
def registrar_pago_cotizacion(
    cotizacion_id,
    usuario,
    monto,
    fecha_pago,
    forma_pago,
    referencia_pago="",
    observaciones="",
    porcentaje_requerido=None,
):
    cotizacion = Cotizacion.objects.select_for_update().select_related("cliente").get(
        pk=cotizacion_id
    )
    control = ControlAnticipoCotizacion.objects.select_for_update().filter(
        cotizacion=cotizacion
    ).first()
    if not control:
        control = _crear_control(cotizacion, usuario)

    monto = Decimal(monto or "0.00")
    if monto <= Decimal("0.00"):
        raise ErrorPagoCotizacion("El importe del nuevo pago debe ser mayor a cero.")

    if porcentaje_requerido is not None:
        porcentaje_requerido = Decimal(porcentaje_requerido)
        if porcentaje_requerido < Decimal("0.00") or porcentaje_requerido > Decimal("100.00"):
            raise ErrorPagoCotizacion("El porcentaje requerido no es válido.")
        control.porcentaje_requerido = porcentaje_requerido
        control.monto_requerido = control.calcular_monto_requerido()

    saldo = control.saldo_total_pendiente
    if saldo <= Decimal("0.00"):
        raise ErrorPagoCotizacion("La cotización ya está totalmente liquidada.")
    if monto > saldo:
        raise ErrorPagoCotizacion(
            f"El pago no puede ser mayor al saldo pendiente de ${saldo:.2f}."
        )
    forma_pago = (forma_pago or "").strip()
    if not forma_pago:
        raise ErrorPagoCotizacion("Selecciona la forma de pago.")

    pago = PagoCotizacion.objects.create(
        cotizacion=cotizacion,
        monto=monto,
        fecha_pago=fecha_pago or timezone.localdate(),
        forma_pago=forma_pago,
        referencia_pago=(referencia_pago or "").strip() or None,
        observaciones=(observaciones or "").strip() or None,
        registrado_por=usuario,
    )
    control.monto_recibido = (control.monto_recibido or Decimal("0.00")) + monto
    control.fecha_pago = pago.fecha_pago
    control.forma_pago = pago.forma_pago
    control.referencia_pago = pago.referencia_pago
    control.observaciones = pago.observaciones or control.observaciones
    control.registrado_por = usuario
    if (
        control.monto_requerido > Decimal("0.00")
        and control.monto_recibido >= control.monto_requerido
    ):
        control.estado = ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO
    elif control.monto_recibido > Decimal("0.00"):
        control.estado = ControlAnticipoCotizacion.EstadoAnticipo.PARCIAL
    elif control.porcentaje_requerido > Decimal("0.00"):
        control.estado = ControlAnticipoCotizacion.EstadoAnticipo.SOLICITADO
    else:
        control.estado = ControlAnticipoCotizacion.EstadoAnticipo.PENDIENTE_CONFIGURAR
    control.save()
    return pago, control
