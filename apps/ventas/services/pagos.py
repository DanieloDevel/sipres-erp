from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.ventas.models import (
    Cliente,
    ControlAnticipoCotizacion,
    Cotizacion,
    ExpedienteServicio,
    PagoCotizacion,
)
from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_ventas import (
    decimal_seguro,
    registrar_evento_ventas,
)


class ErrorPagoCotizacion(ValueError):
    pass


FORMAS_PAGO_PERMITIDAS = (
    "Transferencia",
    "Efectivo",
    "Cheque",
    "Depósito",
    "Tarjeta",
    "Otro",
)
FORMAS_PAGO_CON_REFERENCIA = {
    "Transferencia",
    "Cheque",
    "Depósito",
    "Tarjeta",
    "Otro",
}


def _normalizar_clave_idempotencia(valor):
    if not valor:
        return None
    try:
        return str(UUID(str(valor)))
    except (TypeError, ValueError, AttributeError) as error:
        raise ErrorPagoCotizacion("La solicitud de pago no es válida; recarga la pantalla.") from error


def _crear_control(cotizacion, usuario):
    es_cliente_nuevo = (
        cotizacion.cliente
        and cotizacion.cliente.tipo_cliente == Cliente.TipoCliente.NUEVO
    )
    # La promoción automática NO cambia condiciones pactadas antes de ella.
    from apps.sistema.models import EventoOperativo

    promocion = EventoOperativo.objects.filter(
        accion='CLIENTE_PROMOVIDO_FRECUENTE',
        entidad_tipo='ventas.Cliente',
        entidad_id=str(cotizacion.cliente_id),
    ).order_by('-ocurrido_en', '-pk').first()
    fue_cotizada_antes_de_promocion = bool(
        promocion and cotizacion.creado_en
        and cotizacion.creado_en < promocion.ocurrido_en
    )
    requiere_70 = (
        es_cliente_nuevo
        or cotizacion.condicion_pago == Cotizacion.CondicionPago.ANTICIPO_70
        or fue_cotizada_antes_de_promocion
    )
    # Solo una cotización NUEVA con el texto de cobro al finalizar puede
    # generar automáticamente un control NO_REQUIERE.
    condicion_al_terminar = 'Pago del 100% al finalizar la instalación y concluir el servicio.'
    frecuente_al_final = (
        cotizacion.cliente.tipo_cliente == Cliente.TipoCliente.FRECUENTE
        and cotizacion.condicion_pago == Cotizacion.CondicionPago.CONTADO
        and condicion_al_terminar in (cotizacion.condiciones_comerciales or '')
        and not fue_cotizada_antes_de_promocion
    )
    porcentaje = Decimal("70.00") if requiere_70 else Decimal("0.00")
    if requiere_70:
        estado_inicial = ControlAnticipoCotizacion.EstadoAnticipo.SOLICITADO
    elif frecuente_al_final:
        estado_inicial = ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE
    else:
        estado_inicial = ControlAnticipoCotizacion.EstadoAnticipo.PENDIENTE_CONFIGURAR
    control = ControlAnticipoCotizacion.objects.create(
        cotizacion=cotizacion,
        porcentaje_requerido=porcentaje,
        solicitado_por=usuario,
        fecha_solicitud=timezone.localdate() if requiere_70 else None,
        estado=estado_inicial,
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
    clave_idempotencia=None,
):
    cotizacion = Cotizacion.objects.select_for_update().select_related("cliente").get(
        pk=cotizacion_id
    )
    if (
        cotizacion.expediente_id
        and cotizacion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO
    ):
        raise ErrorPagoCotizacion("No se pueden registrar pagos en un expediente cerrado.")
    control = ControlAnticipoCotizacion.objects.select_for_update().filter(
        cotizacion=cotizacion
    ).first()
    if not control:
        control = _crear_control(cotizacion, usuario)

    clave_idempotencia = _normalizar_clave_idempotencia(clave_idempotencia)
    clave_evento = (
        f"ventas:pago:{cotizacion.pk}:solicitud:{clave_idempotencia}"
        if clave_idempotencia
        else None
    )
    if clave_evento:
        evento_existente = EventoOperativo.objects.filter(
            clave_deduplicacion=clave_evento
        ).first()
        if evento_existente:
            pago_id = (evento_existente.referencias or {}).get("pago_id")
            pago_existente = PagoCotizacion.objects.filter(
                pk=pago_id,
                cotizacion=cotizacion,
            ).first()
            if not pago_existente:
                raise ErrorPagoCotizacion(
                    "La solicitud repetida no coincide con un pago vigente."
                )
            try:
                monto_repetido = Decimal(monto or "0.00")
            except (InvalidOperation, TypeError, ValueError) as error:
                raise ErrorPagoCotizacion("El importe del pago no es válido.") from error
            forma_repetida = (forma_pago or "").strip()
            referencia_repetida = (
                ""
                if forma_repetida == "Efectivo"
                else (referencia_pago or "").strip()
            )
            if any(
                (
                    pago_existente.monto != monto_repetido,
                    pago_existente.fecha_pago != (fecha_pago or timezone.localdate()),
                    pago_existente.forma_pago != forma_repetida,
                    (pago_existente.referencia_pago or "")
                    != referencia_repetida,
                    (pago_existente.observaciones or "")
                    != (observaciones or "").strip(),
                )
            ):
                raise ErrorPagoCotizacion(
                    "La clave de la solicitud ya fue utilizada con datos diferentes."
                )
            return pago_existente, control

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
    if forma_pago not in FORMAS_PAGO_PERMITIDAS:
        raise ErrorPagoCotizacion("Selecciona la forma de pago.")
    referencia_pago = (referencia_pago or "").strip()
    if forma_pago == "Efectivo":
        referencia_pago = ""
    if forma_pago in FORMAS_PAGO_CON_REFERENCIA and not referencia_pago:
        raise ErrorPagoCotizacion(
            f"Captura una referencia verificable para el pago por {forma_pago.lower()}."
        )

    estado_control_anterior = control.estado
    recibido_anterior = control.monto_recibido
    pago = PagoCotizacion.objects.create(
        cotizacion=cotizacion,
        monto=monto,
        fecha_pago=fecha_pago or timezone.localdate(),
        forma_pago=forma_pago,
        referencia_pago=referencia_pago or None,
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
    # Se evalúa dentro de la misma transacción: el bloqueo sobre Cotizacion
    # hace idempotente la activación ante pagos concurrentes.
    from apps.ventas.services.activacion_operativa import evaluar_activacion_por_pago

    evaluar_activacion_por_pago(cotizacion.pk, usuario)
    registrar_evento_ventas(
        accion='PAGO_COTIZACION_REGISTRADO',
        descripcion=f'Se registró un pago para {cotizacion.folio}.',
        entidad_tipo='ventas.PagoCotizacion', entidad_id=pago.pk,
        entidad_etiqueta=f'Pago {pago.pk} · {cotizacion.folio}',
        actor=usuario, cotizacion=cotizacion,
        antes={'atributos': {
            'estado_control': estado_control_anterior,
            'monto_recibido': decimal_seguro(recibido_anterior),
        }},
        despues={'atributos': {
            'estado_control': control.estado,
            'monto_recibido': decimal_seguro(control.monto_recibido),
        }},
        referencias={'pago_id': pago.pk, 'control_anticipo_id': control.pk},
        metadatos={
            'importe': decimal_seguro(pago.monto),
            'medio': pago.forma_pago,
            'porcentaje_requerido': decimal_seguro(control.porcentaje_requerido),
        },
        clave_deduplicacion=(clave_evento or f'ventas:pago:{pago.pk}:registrado'),
    )
    return pago, control
