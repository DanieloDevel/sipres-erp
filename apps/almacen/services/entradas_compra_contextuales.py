from decimal import Decimal
import uuid

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.compras.models import PartidaRecepcionCompra, PartidaSolicitudCompra

from ..models import MovimientoInventarioAlmacen, ValidacionRequisicionAlmacen
from .entradas_inventario import (
    ErrorEntradaInventario,
    registrar_entrada_manual,
    usuario_puede_registrar_entrada_manual,
)


DECISIONES_COMPRA = {
    ValidacionRequisicionAlmacen.DecisionProyectos.USAR_PARCIAL_Y_COMPRAR,
    ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_TODO,
    ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_SOLICITADO,
    ValidacionRequisicionAlmacen.DecisionProyectos.ENVIAR_A_COMPRAS,
    ValidacionRequisicionAlmacen.DecisionProyectos.RECHAZAR_ALTERNATIVA,
}


def referencia_base(validacion_id):
    return f"COMPRA_REQUISICION:VALIDACION:{validacion_id}"


def cantidad_autorizada(validacion):
    if validacion.decision_proyectos not in DECISIONES_COMPRA:
        return Decimal("0.00")
    if (
        validacion.decision_proyectos
        == ValidacionRequisicionAlmacen.DecisionProyectos.USAR_PARCIAL_Y_COMPRAR
    ):
        return validacion.cantidad_a_comprar or Decimal("0.00")
    return (
        validacion.cantidad_requerida
        or validacion.detalle_requisicion.cantidad_requerida
        or Decimal("0.00")
    )


def recepciones_elegibles(validacion):
    return PartidaRecepcionCompra.objects.filter(
        partida_envio__partida_orden__partida_solicitud__validacion_origen=validacion,
        cantidad_aceptada__gt=0,
    ).select_related(
        "recepcion", "partida_envio__partida_orden__orden__proveedor"
    )


@transaction.atomic
def registrar_alta_contextual_compra(
    *, validacion_id, producto_id, ubicacion_id, cantidad, motivo, usuario,
    clave_idempotencia, evidencia=None, partida_recepcion_id=None,
):
    if not usuario_puede_registrar_entrada_manual(usuario):
        raise PermissionDenied("No tienes facultad para registrar entradas manuales.")

    validacion = (
        ValidacionRequisicionAlmacen.objects.select_for_update()
        .select_related("requisicion", "detalle_requisicion")
        .get(pk=validacion_id)
    )
    if not validacion.requisicion.proyectos_reviso_resultado_almacen:
        raise ErrorEntradaInventario("Proyectos todavía no ha confirmado esta partida.")
    autorizada = cantidad_autorizada(validacion)
    if autorizada <= 0:
        raise ErrorEntradaInventario("La partida no tiene una cantidad autorizada para compra.")

    try:
        clave = clave_idempotencia if isinstance(clave_idempotencia, uuid.UUID) else uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ErrorEntradaInventario("La clave de la operación no es válida.") from exc

    existente = (
        MovimientoInventarioAlmacen.objects.select_for_update()
        .filter(clave_idempotencia=clave)
        .first()
    )
    base = referencia_base(validacion.pk)
    if existente and not existente.referencia_origen.startswith(base):
        raise ErrorEntradaInventario("La clave de esta operación pertenece a otra partida.")

    movimientos = list(
        MovimientoInventarioAlmacen.objects.select_for_update().filter(
            referencia_origen__startswith=base
        )
    )
    acumulada = sum((item.cantidad for item in movimientos), Decimal("0.00"))
    cantidad_decimal = Decimal(str(cantidad))
    if not existente and acumulada + cantidad_decimal > autorizada:
        raise ErrorEntradaInventario(
            f"La entrada supera el saldo pendiente de {autorizada - acumulada:.2f}."
        )

    if validacion.producto_exacto_id and validacion.producto_exacto_id != producto_id:
        raise ErrorEntradaInventario("El producto no coincide con el ya vinculado a la partida.")
    if not validacion.producto_exacto_id:
        validacion.producto_exacto_id = producto_id
        validacion.producto_requiere_alta = False
        validacion.save(update_fields=["producto_exacto", "producto_requiere_alta", "actualizado_en"])
        PartidaSolicitudCompra.objects.filter(
            validacion_origen=validacion, producto__isnull=True
        ).update(producto_id=producto_id)

    recepcion = None
    if partida_recepcion_id:
        recepcion = recepciones_elegibles(validacion).select_for_update().filter(
            pk=partida_recepcion_id
        ).first()
        if recepcion is None:
            raise ErrorEntradaInventario("La recepción seleccionada no corresponde a esta partida.")

    referencia = base
    if recepcion:
        referencia += f":RECEPCION:{recepcion.pk}"
    return registrar_entrada_manual(
        producto_id=producto_id,
        ubicacion_id=ubicacion_id,
        cantidad=cantidad,
        motivo=motivo,
        usuario=usuario,
        clave_idempotencia=clave,
        evidencia=evidencia,
        referencia_origen=referencia,
        referencias_auditoria={
            "requisicion_id": validacion.requisicion_id,
            "detalle_requisicion_id": validacion.detalle_requisicion_id,
            "validacion_id": validacion.pk,
            "partida_recepcion_id": recepcion.pk if recepcion else None,
        },
    )


def resumen_alta_contextual(validacion):
    base = referencia_base(validacion.pk)
    ingresada = sum(
        MovimientoInventarioAlmacen.objects.filter(
            referencia_origen__startswith=base
        ).values_list("cantidad", flat=True),
        Decimal("0.00"),
    )
    autorizada = cantidad_autorizada(validacion)
    return {
        "cantidad_autorizada": autorizada,
        "cantidad_ingresada": ingresada,
        "cantidad_pendiente": max(autorizada - ingresada, Decimal("0.00")),
    }
