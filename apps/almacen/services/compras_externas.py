from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from apps.core.validadores_archivos import validar_archivo_privado
from django.utils import timezone

from apps.almacen.models import (
    AlmacenFisico,
    CompraExternaServicio,
    ExistenciaAlmacen,
    PreparacionServicioAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
)
from apps.ventas.models import ExpedienteServicio
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario


class ErrorCompraExterna(ValueError):
    pass


def _decimal(valor, etiqueta):
    try:
        numero = Decimal(str(valor))
    except (TypeError, ValueError, ArithmeticError):
        raise ErrorCompraExterna(f"{etiqueta} no es válida.")
    if not numero.is_finite():
        raise ErrorCompraExterna(f"{etiqueta} no es válida.")
    return numero


def _normalizar_unidad(valor):
    return " ".join((valor or "").strip().casefold().split())


def _unidad_producto_compatible(compra, producto):
    unidad_compra = _normalizar_unidad(compra.unidad)
    candidatas = {
        _normalizar_unidad(producto.unidad.nombre),
        _normalizar_unidad(producto.unidad.clave),
    }
    return unidad_compra in candidatas


@transaction.atomic
def registrar_compra_externa_directa(
    preparacion_id, usuario, descripcion, unidad, cantidad, costo_unitario,
    motivo, comprobante, producto_id=None, proveedor=None,
):
    preparacion = PreparacionServicioAlmacen.objects.select_for_update().select_related(
        "requisicion__expediente"
    ).get(pk=preparacion_id)
    if preparacion.estado != PreparacionServicioAlmacen.Estado.ENTREGADA:
        raise ErrorCompraExterna("La visita debe estar en sitio.")
    if preparacion.requisicion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        raise ErrorCompraExterna("El servicio ya está cerrado.")
    cantidad = _decimal(cantidad, "La cantidad")
    costo = _decimal(costo_unitario, "El costo unitario")
    if cantidad <= 0 or costo < 0:
        raise ErrorCompraExterna("La cantidad debe ser mayor que cero y el costo no puede ser negativo.")
    if not (descripcion or "").strip() or not (unidad or "").strip() or not (motivo or "").strip():
        raise ErrorCompraExterna("Descripción, unidad y motivo son obligatorios.")
    if not comprobante:
        raise ErrorCompraExterna("Adjunta el ticket, factura o comprobante de compra.")
    try:
        validar_archivo_privado(comprobante, permitir_pdf=True, requerido=True)
    except ValidationError as error:
        raise ErrorCompraExterna("Comprobante: " + "; ".join(error.messages)) from error
    producto = ProductoAlmacen.objects.filter(pk=producto_id, activo=True).first() if producto_id else None
    compra = CompraExternaServicio.objects.create(
        preparacion=preparacion, producto=producto,
        descripcion=descripcion.strip(), unidad=unidad.strip(),
        cantidad_comprada=cantidad, costo_unitario=costo,
        proveedor=(proveedor or "").strip() or None,
        comprobante=comprobante, motivo_urgencia=motivo.strip(),
        registrada_por=usuario,
    )
    expediente = preparacion.requisicion.expediente
    registrar_evento_inventario(
        accion="COMPRA_EXTERNA_REGISTRADA",
        descripcion="Se registró una compra externa para una visita de servicio.",
        entidad_tipo="CompraExternaServicio", entidad_id=compra.pk,
        entidad_etiqueta=f"Compra externa {compra.pk}", actor=usuario,
        despues={"estado": {"codigo": compra.estado}},
        referencias={
            "compra_externa_id": compra.pk, "producto_id": compra.producto_id,
            "preparacion_id": preparacion.pk,
            "requisicion_id": preparacion.requisicion_id,
            "expediente_id": expediente.pk,
        },
        metadatos={"cantidad": cantidad, "tipo": "COMPRA_EXTERNA",
                   "motivo_registrado": True},
        documento_referencia=getattr(preparacion.requisicion, "folio", ""),
        expediente_id=expediente.pk,
        clave_deduplicacion=f"almacen:compra-externa:{compra.pk}:registrada",
    )
    return compra


@transaction.atomic
def conciliar_compra_externa(
    compra_id, usuario, cantidad_utilizada, cantidad_sobrante,
    cantidad_merma, observaciones=None, evidencia=None,
    producto_id=None, ubicacion_id=None,
):
    compra = CompraExternaServicio.objects.select_for_update().select_related(
        "producto__unidad", "producto__ubicacion_predeterminada"
    ).get(pk=compra_id)
    if compra.estado != CompraExternaServicio.Estado.PENDIENTE_CONCILIACION:
        raise ErrorCompraExterna("La compra ya fue conciliada o cancelada.")
    utilizada = _decimal(cantidad_utilizada, "La cantidad utilizada")
    sobrante = _decimal(cantidad_sobrante, "La cantidad sobrante")
    merma = _decimal(cantidad_merma, "La merma")
    if min(utilizada, sobrante, merma) < 0:
        raise ErrorCompraExterna("Las cantidades no pueden ser negativas.")
    if utilizada + sobrante + merma != compra.cantidad_comprada:
        raise ErrorCompraExterna(
            "Utilizado + sobrante recibido + merma debe ser igual a la cantidad comprada."
        )
    if not evidencia:
        raise ErrorCompraExterna(
            "Adjunta una fotografía del sobrante recibido o una evidencia "
            "de que el material se utilizó completamente en sitio."
        )
    try:
        validar_archivo_privado(evidencia, requerido=True)
    except ValidationError as error:
        raise ErrorCompraExterna("Evidencia: " + "; ".join(error.messages)) from error

    estado_anterior = compra.estado
    existencia = None
    posicion_creada = False
    saldo_anterior = saldo_posterior = None
    if sobrante > 0:
        producto_pk = producto_id or compra.producto_id
        if not producto_pk:
            raise ErrorCompraExterna(
                "Relaciona un producto de Almacén para recibir físicamente el sobrante."
            )
        producto = ProductoAlmacen.objects.select_for_update().select_related(
            "unidad", "ubicacion_predeterminada__almacen"
        ).filter(pk=producto_pk, activo=True).first()
        if not producto:
            raise ErrorCompraExterna("El producto seleccionado no está operativo.")
        if producto.es_longitudinal:
            raise ErrorCompraExterna(
                "El sobrante de un producto longitudinal debe recibirse "
                "como unidad física individual."
            )
        if not _unidad_producto_compatible(compra, producto):
            raise ErrorCompraExterna(
                f"La unidad de la compra ({compra.unidad}) no coincide con la unidad "
                f"del producto ({producto.unidad.clave})."
            )
        if not ubicacion_id:
            raise ErrorCompraExterna("Selecciona la ubicación física que recibirá el sobrante.")
        ubicacion = UbicacionAlmacen.objects.select_for_update().select_related(
            "almacen"
        ).filter(pk=ubicacion_id).first()
        if not ubicacion or not ubicacion.es_operativa:
            raise ErrorCompraExterna("La ubicación seleccionada no está operativa.")
        if (
            not ubicacion.almacen.activo
            or ubicacion.almacen.empresa not in AlmacenFisico.Empresa.values
        ):
            raise ErrorCompraExterna("El almacén de destino no está operativo.")
        existencia = ExistenciaAlmacen.objects.select_for_update().filter(
            producto=producto, ubicacion=ubicacion
        ).first()
        if existencia and not existencia.activo:
            raise ErrorCompraExterna(
                "La posición producto/ubicación está inactiva; reactívala antes de conciliar."
            )
        if not existencia:
            existencia = ExistenciaAlmacen.objects.create(
                producto=producto,
                ubicacion=ubicacion,
                cantidad_total=Decimal("0.00"),
                cantidad_reservada=Decimal("0.00"),
                cantidad_disponible=Decimal("0.00"),
                observaciones="Creada por conciliación de compra externa.",
            )
            posicion_creada = True
        saldo_anterior = existencia.cantidad_total
        existencia.cantidad_total += sobrante
        existencia.oculta_en_listado = False
        existencia.restaurada_en = timezone.now()
        existencia.restaurada_por = usuario
        existencia.save(update_fields=[
            "cantidad_total", "cantidad_disponible", "oculta_en_listado",
            "restaurada_en", "restaurada_por", "actualizado_en",
        ])
        saldo_posterior = existencia.cantidad_total
        compra.producto = producto

    compra.cantidad_utilizada = utilizada
    compra.cantidad_sobrante_recibida = sobrante
    compra.cantidad_merma = merma
    compra.existencia_destino = existencia
    compra.observaciones_conciliacion = (observaciones or "").strip() or None
    compra.evidencia_conciliacion = evidencia
    compra.estado = CompraExternaServicio.Estado.CONCILIADA
    compra.conciliada_por = usuario
    compra.fecha_conciliacion = timezone.now()
    compra.save()
    expediente = compra.preparacion.requisicion.expediente
    referencias = {
        "compra_externa_id": compra.pk, "producto_id": compra.producto_id,
        "existencia_id": existencia.pk if existencia else None,
        "ubicacion_id": existencia.ubicacion_id if existencia else None,
        "preparacion_id": compra.preparacion_id,
        "requisicion_id": compra.preparacion.requisicion_id,
        "expediente_id": expediente.pk,
    }
    registrar_evento_inventario(
        accion="COMPRA_EXTERNA_CONCILIADA",
        descripcion="Se concilió una compra externa de servicio.",
        entidad_tipo="CompraExternaServicio", entidad_id=compra.pk,
        entidad_etiqueta=f"Compra externa {compra.pk}", actor=usuario,
        antes={"estado": {"codigo": estado_anterior}},
        despues={"estado": {"codigo": compra.estado}},
        referencias=referencias,
        metadatos={
            "cantidad_utilizada": utilizada, "cantidad_sobrante": sobrante,
            "cantidad_merma": merma, "motivo_registrado": bool(observaciones),
        },
        documento_referencia=getattr(compra.preparacion.requisicion, "folio", ""),
        expediente_id=expediente.pk,
        clave_deduplicacion=f"almacen:compra-externa:{compra.pk}:conciliada",
    )
    if existencia is not None and sobrante > 0:
        registrar_evento_inventario(
            accion="SOBRANTE_COMPRA_RECIBIDO",
            descripcion="Se recibió en inventario el sobrante conciliado de una compra externa.",
            entidad_tipo="ExistenciaAlmacen", entidad_id=existencia.pk,
            entidad_etiqueta=str(existencia.producto), actor=usuario,
            antes={"saldos": {"total": saldo_anterior,
                                "reservado": existencia.cantidad_reservada}},
            despues={"saldos": {"total": saldo_posterior,
                                  "reservado": existencia.cantidad_reservada}},
            referencias=referencias,
            metadatos={"cantidad": sobrante, "posicion_creada": posicion_creada,
                       "origen": "COMPRA_EXTERNA"},
            documento_referencia=getattr(compra.preparacion.requisicion, "folio", ""),
            expediente_id=expediente.pk,
            clave_deduplicacion=f"almacen:compra-externa:{compra.pk}:sobrante",
        )
    return compra
