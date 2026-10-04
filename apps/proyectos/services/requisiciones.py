from django.db import transaction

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
