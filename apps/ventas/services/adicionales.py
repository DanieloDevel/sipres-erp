from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo

from apps.almacen.models import (
    CompraExternaServicio,
    DevolucionAlmacenDetalle,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ValeSalidaAlmacenDetalle,
)
from apps.almacen.services.conciliacion_materiales import obtener_conciliacion_visita
from apps.ventas.models import (
    ConceptoAdicionalServicio,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    ImportacionAdicionalCotizacion,
    ProductoCotizable,
)
from apps.sistema.services.auditoria_ventas import (
    decimal_seguro,
    registrar_evento_ventas,
)

CERO = Decimal("0.00")


def _cotizacion_origen(preparacion):
    return preparacion.requisicion.cotizacion


@transaction.atomic
def sincronizar_adicionales_conciliados(preparacion_id):
    """Materializa fuentes comerciales solo desde hechos físicos conciliados."""
    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion__cotizacion__expediente")
        .get(pk=preparacion_id)
    )
    if not obtener_conciliacion_visita(preparacion)["conciliada"]:
        raise ValidationError("La visita debe estar completamente conciliada.")
    original = _cotizacion_origen(preparacion)
    creados = []
    detalles = ValeSalidaAlmacenDetalle.objects.filter(
        vale__preparacion=preparacion,
        vale__estado__in=["ENTREGADO", "VISITA_TERMINADA"],
        origen_preparacion=PreparacionServicioDetalle.Origen.EXTRA,
    ).select_related("producto")
    for detalle in detalles:
        # Herramientas/retornables no se convierten automáticamente en cobro.
        if detalle.tipo_control != ProductoAlmacen.TipoControl.CONSUMIBLE:
            continue
        consumido = (
            DevolucionAlmacenDetalle.objects.filter(
                detalle_vale=detalle,
                condicion=DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
                anulada=False,
            ).aggregate(total=Sum("cantidad"))["total"]
            or CERO
        )
        if consumido <= CERO:
            continue
        concepto, creado = ConceptoAdicionalServicio.objects.update_or_create(
            detalle_vale=detalle,
            defaults={
                "expediente": original.expediente,
                "cotizacion_original": original.cotizacion_original or original,
                "preparacion": preparacion,
                "tipo": ConceptoAdicionalServicio.Tipo.MATERIAL_EXTRA,
                "producto_almacen": detalle.producto,
                "descripcion": detalle.producto_nombre,
                "cantidad": consumido,
                "unidad": detalle.unidad or "PZA",
            },
        )
        creados.append(concepto)
        if creado:
            registrar_evento_ventas(
                accion='ADICIONAL_OPERATIVO_GENERADO',
                descripcion='Se generó un concepto comercial desde material EXTRA consumido.',
                entidad_tipo='ventas.ConceptoAdicionalServicio', entidad_id=concepto.pk,
                entidad_etiqueta=concepto.descripcion, expediente=concepto.expediente,
                cotizacion=concepto.cotizacion_original,
                despues={'atributos': {
                    'tipo': concepto.tipo, 'cantidad': decimal_seguro(concepto.cantidad),
                    'unidad': concepto.unidad,
                }},
                referencias={
                    'concepto_adicional_id': concepto.pk,
                    'preparacion_id': preparacion.pk,
                }, metadatos={
                    'cantidad': decimal_seguro(concepto.cantidad), 'unidad': concepto.unidad,
                }, actor_tipo='SISTEMA', actor_identificador='Conciliación de Almacén',
                clave_deduplicacion=f'ventas:adicional:{concepto.pk}:generado',
            )
    for compra in preparacion.compras_externas.filter(
        estado=CompraExternaServicio.Estado.CONCILIADA,
        cantidad_utilizada__gt=0,
    ).select_related("producto"):
        concepto, creado = ConceptoAdicionalServicio.objects.update_or_create(
            compra_externa=compra,
            defaults={
                "expediente": original.expediente,
                "cotizacion_original": original.cotizacion_original or original,
                "preparacion": preparacion,
                "tipo": ConceptoAdicionalServicio.Tipo.COMPRA_EXTERNA,
                "producto_almacen": compra.producto,
                "descripcion": compra.descripcion,
                "cantidad": compra.cantidad_utilizada,
                "unidad": compra.unidad,
                "costo_unitario_referencia": compra.costo_unitario,
            },
        )
        creados.append(concepto)
        if creado:
            registrar_evento_ventas(
                accion='ADICIONAL_OPERATIVO_GENERADO',
                descripcion='Se generó un concepto comercial desde una compra externa conciliada.',
                entidad_tipo='ventas.ConceptoAdicionalServicio', entidad_id=concepto.pk,
                entidad_etiqueta=concepto.descripcion, expediente=concepto.expediente,
                cotizacion=concepto.cotizacion_original,
                despues={'atributos': {
                    'tipo': concepto.tipo, 'cantidad': decimal_seguro(concepto.cantidad),
                    'unidad': concepto.unidad,
                }}, referencias={
                    'concepto_adicional_id': concepto.pk,
                    'preparacion_id': preparacion.pk,
                }, metadatos={
                    'cantidad': decimal_seguro(concepto.cantidad), 'unidad': concepto.unidad,
                }, actor_tipo='SISTEMA', actor_identificador='Conciliación de Almacén',
                clave_deduplicacion=f'ventas:adicional:{concepto.pk}:generado',
            )
    return creados


@transaction.atomic
def registrar_servicio_adicional(*, preparacion_id, descripcion, cantidad, unidad, usuario):
    preparacion = PreparacionServicioAlmacen.objects.select_for_update().select_related(
        "requisicion__cotizacion__expediente"
    ).get(pk=preparacion_id)
    if (
        preparacion.requisicion.cotizacion.expediente.estado
        == ExpedienteServicio.EstadoExpediente.CERRADO
    ):
        raise ValidationError(
            "No se pueden registrar servicios adicionales en un expediente cerrado."
        )
    cantidad = Decimal(str(cantidad))
    if cantidad <= CERO or not str(descripcion).strip() or not str(unidad).strip():
        raise ValidationError("Descripción, cantidad positiva y unidad son obligatorias.")
    original = _cotizacion_origen(preparacion)
    concepto = ConceptoAdicionalServicio.objects.create(
        expediente=original.expediente,
        cotizacion_original=original.cotizacion_original or original,
        preparacion=preparacion,
        tipo=ConceptoAdicionalServicio.Tipo.SERVICIO,
        descripcion=str(descripcion).strip(), cantidad=cantidad,
        unidad=str(unidad).strip(), responsable_reporte=usuario,
    )
    registrar_evento_ventas(
        accion='ADICIONAL_OPERATIVO_GENERADO',
        descripcion='Se registró un servicio adicional operativo.',
        entidad_tipo='ventas.ConceptoAdicionalServicio', entidad_id=concepto.pk,
        entidad_etiqueta=concepto.descripcion, actor=usuario,
        expediente=concepto.expediente, cotizacion=concepto.cotizacion_original,
        despues={'atributos': {
            'tipo': concepto.tipo, 'cantidad': decimal_seguro(concepto.cantidad),
            'unidad': concepto.unidad,
        }}, referencias={
            'concepto_adicional_id': concepto.pk, 'preparacion_id': preparacion.pk,
        }, metadatos={'cantidad': decimal_seguro(cantidad), 'unidad': concepto.unidad},
        clave_deduplicacion=f'ventas:adicional:{concepto.pk}:generado',
    )
    return concepto


def cantidad_importada_global(concepto):
    return (
        concepto.importaciones.filter(
            estado=ImportacionAdicionalCotizacion.Estado.INCORPORADA,
            detalle__activo=True,
        ).exclude(cotizacion__estado=Cotizacion.EstadoCotizacion.CANCELADA)
        .aggregate(total=Sum("cantidad"))["total"] or CERO
    )


def saldo_concepto(concepto):
    return max(CERO, (concepto.cantidad or CERO) - cantidad_importada_global(concepto))


@transaction.atomic
def importar_concepto_adicional(*, cotizacion_id, concepto_id, cantidad, usuario,
                                producto_cotizable_id=None, sin_costo=False):
    cotizacion = Cotizacion.objects.select_for_update().get(pk=cotizacion_id, activo=True)
    concepto = ConceptoAdicionalServicio.objects.select_for_update().select_related(
        "producto_almacen"
    ).get(pk=concepto_id)
    if cotizacion.tipo_cotizacion != Cotizacion.TipoCotizacion.ADICIONAL:
        raise ValidationError("La importación solo está disponible en cotizaciones adicionales.")
    if cotizacion.estado not in {Cotizacion.EstadoCotizacion.BORRADOR,
                                 Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA}:
        raise ValidationError("La cotización ya no es editable.")
    if cotizacion.cotizacion_original_id != concepto.cotizacion_original_id:
        raise ValidationError("El concepto no pertenece a la cotización original vinculada.")
    if concepto.estado_proyectos != ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS:
        raise ValidationError("Proyectos no ha enviado este concepto a Ventas.")
    cantidad = Decimal(str(cantidad))
    disponible = saldo_concepto(concepto)
    if cantidad <= CERO or cantidad > disponible:
        raise ValidationError(f"Cantidad inválida; saldo disponible: {disponible}.")
    if sin_costo and concepto.tipo != ConceptoAdicionalServicio.Tipo.SERVICIO:
        raise ValidationError("Los materiales y compras externas no pueden marcarse sin costo.")
    producto = None
    if producto_cotizable_id:
        producto = ProductoCotizable.objects.get(pk=producto_cotizable_id, activo=True)
        if concepto.producto_almacen_id and producto.producto_almacen_relacionado_id != concepto.producto_almacen_id:
            raise ValidationError("El producto elegido no corresponde a la fuente física.")
    elif concepto.producto_almacen_id:
        candidatos = list(ProductoCotizable.objects.filter(
            activo=True, producto_almacen_relacionado_id=concepto.producto_almacen_id
        )[:2])
        if len(candidatos) == 1:
            producto = candidatos[0]
    tipo = CotizacionDetalle.TipoConcepto.SERVICIO if concepto.tipo == ConceptoAdicionalServicio.Tipo.SERVICIO else CotizacionDetalle.TipoConcepto.MATERIAL
    partida = (cotizacion.detalles.aggregate(maximo=Max("partida"))["maximo"] or 0) + 1
    detalle = CotizacionDetalle.objects.create(
        cotizacion=cotizacion, producto_cotizable=producto, partida=partida,
        tipo=tipo, cantidad=cantidad, unidad=concepto.unidad,
        nombre_concepto=(producto.nombre if producto else concepto.descripcion)[:180],
        descripcion=(producto.descripcion_cotizacion if producto else concepto.descripcion),
        costo_unitario=(concepto.costo_unitario_referencia or (producto.costo_vigente if producto else CERO)),
        precio_unitario=(CERO if sin_costo else (producto.precio_unitario_vigente if producto else CERO)),
        importe=(CERO if sin_costo else ((producto.precio_unitario_vigente if producto else CERO) * cantidad)),
        sin_costo_adicional=bool(sin_costo),
        observaciones=f"Adicional operativo #{concepto.pk}",
    )
    importacion = ImportacionAdicionalCotizacion.objects.create(
        concepto=concepto, cotizacion=cotizacion, detalle=detalle,
        cantidad=cantidad, importada_por=usuario,
    )
    registrar_evento_ventas(
        accion='ADICIONAL_COTIZACION_IMPORTADO',
        descripcion=f'Se importó un adicional en {cotizacion.folio}.',
        entidad_tipo='ventas.ImportacionAdicionalCotizacion', entidad_id=importacion.pk,
        entidad_etiqueta=detalle.nombre_concepto, actor=usuario,
        cotizacion=cotizacion,
        despues={'atributos': {
            'cantidad': decimal_seguro(cantidad), 'unidad': detalle.unidad,
            'sin_costo': bool(sin_costo),
        }}, referencias={
            'concepto_adicional_id': concepto.pk, 'detalle_id': detalle.pk,
            'cotizacion_origen_id': concepto.cotizacion_original_id,
        }, metadatos={'cantidad': decimal_seguro(cantidad), 'unidad': detalle.unidad},
        clave_deduplicacion=f'ventas:importacion-adicional:{importacion.pk}',
    )
    return detalle


@transaction.atomic
def revisar_concepto_proyectos(*, concepto_id, enviar_ventas, justificacion, usuario):
    concepto = ConceptoAdicionalServicio.objects.select_for_update().get(pk=concepto_id)
    estado_anterior = concepto.estado_proyectos
    concepto.estado_proyectos = (
        ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS
        if enviar_ventas else ConceptoAdicionalServicio.EstadoProyecto.NO_FACTURABLE
    )
    concepto.justificacion_proyectos = str(justificacion or "").strip()
    concepto.revisado_por = usuario
    concepto.revisado_en = timezone.now()
    concepto.save(update_fields=["estado_proyectos", "justificacion_proyectos", "revisado_por", "revisado_en", "actualizado_en"])
    if estado_anterior != concepto.estado_proyectos:
        registrar_evento_ventas(
            accion='ADICIONAL_PROYECTOS_REVISADO',
            descripcion='Proyectos revisó un concepto adicional operativo.',
            entidad_tipo='ventas.ConceptoAdicionalServicio', entidad_id=concepto.pk,
            entidad_etiqueta=concepto.descripcion, actor=usuario,
            expediente=concepto.expediente, cotizacion=concepto.cotizacion_original,
            antes={'estado': {'codigo': estado_anterior}},
            despues={'estado': {'codigo': concepto.estado_proyectos}},
            referencias={'concepto_adicional_id': concepto.pk},
            metadatos={'decision': concepto.estado_proyectos},
        )
    if enviar_ventas:
        notificar_evento_flujo(
            evento="ADICIONAL_SERVICIO_PENDIENTE_VENTAS",
            referencia_id=concepto.pk,
            titulo="Adicional por cotizar",
            mensaje=f"{concepto.expediente.folio}: {concepto.descripcion}",
            modulo_origen="PROYECTOS",
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
            url_destino="/ventas/adicionales/?embed=1",
            tab_id="ventas-adicionales",
            tab_title="Ventas - Adicionales por cotizar",
            tab_icon="bi-plus-square",
        )
    return concepto
