from django.core.exceptions import ValidationError
from django.db import transaction
from apps.core.validadores_archivos import validar_archivo_privado
from django.utils import timezone

from apps.almacen.models import BajaAlmacen, BajaAlmacenDetalle, CuarentenaAlmacen, IncidenciaDevolucionAlmacen
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario


class ErrorBajaAlmacen(ValueError):
    pass


@transaction.atomic
def solicitar_baja(cuarentena_id, usuario, motivo):
    texto = (motivo or "").strip()
    if not texto:
        raise ErrorBajaAlmacen("Indica el motivo propuesto para la baja.")
    cuarentena = CuarentenaAlmacen.objects.select_for_update().get(pk=cuarentena_id)
    if cuarentena.estado not in {CuarentenaAlmacen.Estado.PENDIENTE_REVISION, CuarentenaAlmacen.Estado.REPARACION}:
        raise ErrorBajaAlmacen("La cuarentena ya no admite una solicitud de baja.")
    if hasattr(cuarentena, "solicitud_baja"):
        return cuarentena.solicitud_baja.baja
    baja = BajaAlmacen.objects.filter(creada_por=usuario, estado=BajaAlmacen.Estado.BORRADOR).first()
    if not baja:
        baja = BajaAlmacen.objects.create(creada_por=usuario)
    BajaAlmacenDetalle.objects.create(baja=baja, cuarentena=cuarentena, motivo=texto)
    registrar_evento_inventario(
        accion="BAJA_INVENTARIO_SOLICITADA",
        descripcion="Se agregó material en cuarentena a una relación de baja.",
        entidad_tipo="BajaAlmacen", entidad_id=baja.pk,
        entidad_etiqueta=baja.folio or f"Baja {baja.pk}", actor=usuario,
        documento_referencia=baja.folio or "",
        referencias={"baja_id": baja.pk, "cuarentena_id": cuarentena.pk},
        metadatos={"cantidad": cuarentena.cantidad, "motivo_registrado": True},
        clave_deduplicacion=f"almacen:baja:solicitud:{baja.pk}:{cuarentena.pk}",
    )
    return baja


@transaction.atomic
def generar_formato_baja(baja_id):
    baja = BajaAlmacen.objects.select_for_update().get(pk=baja_id)
    if baja.estado == BajaAlmacen.Estado.BORRADOR:
        if not baja.detalles.exists():
            raise ErrorBajaAlmacen("La relación no contiene materiales.")
        baja.folio = f"BA-{timezone.localdate().year}-{baja.pk:05d}"
        baja.estado = BajaAlmacen.Estado.PENDIENTE_FIRMA
        baja.save(update_fields=["folio", "estado", "actualizado_en"])
    return baja


@transaction.atomic
def cargar_formato_baja(baja_id, archivo, usuario):
    baja = BajaAlmacen.objects.select_for_update().get(pk=baja_id)
    if baja.estado != BajaAlmacen.Estado.PENDIENTE_FIRMA:
        raise ErrorBajaAlmacen("Este expediente no está esperando el formato firmado.")
    try:
        validar_archivo_privado(archivo, permitir_pdf=True, requerido=True)
    except ValidationError as error:
        raise ErrorBajaAlmacen("Formato firmado: " + "; ".join(error.messages)) from error
    baja.formato_firmado = archivo
    baja.formato_cargado_por = usuario
    baja.fecha_formato_cargado = timezone.now()
    baja.estado = BajaAlmacen.Estado.FIRMADA
    baja.save()
    return baja


@transaction.atomic
def aplicar_baja(baja_id, usuario):
    baja = BajaAlmacen.objects.select_for_update().get(pk=baja_id)
    if baja.estado != BajaAlmacen.Estado.FIRMADA or not baja.formato_firmado:
        raise ErrorBajaAlmacen("Primero debe cargarse el formato firmado por Dirección.")
    ahora = timezone.now()
    detalles = list(baja.detalles.select_related("cuarentena__detalle_devolucion").select_for_update())
    for detalle in detalles:
        c = detalle.cuarentena
        if c.estado in {CuarentenaAlmacen.Estado.REINTEGRADA, CuarentenaAlmacen.Estado.BAJA}:
            raise ErrorBajaAlmacen("Uno de los materiales ya fue resuelto.")
        c.estado = CuarentenaAlmacen.Estado.BAJA
        c.resolucion = detalle.motivo
        c.resuelta_por = usuario
        c.fecha_resolucion = ahora
        c.save()
        IncidenciaDevolucionAlmacen.objects.filter(detalle_vale=c.detalle_devolucion.detalle_vale, devolucion=c.detalle_devolucion.devolucion, estado=IncidenciaDevolucionAlmacen.Estado.ABIERTA).update(estado=IncidenciaDevolucionAlmacen.Estado.RESUELTA, resolucion=f"Baja autorizada mediante {baja.folio}.", resuelta_por=usuario, fecha_resolucion=ahora, actualizado_en=ahora)
    baja.estado = BajaAlmacen.Estado.APLICADA
    baja.aplicada_por = usuario
    baja.fecha_aplicacion = ahora
    baja.save()
    registrar_evento_inventario(
        accion="BAJA_INVENTARIO_APLICADA",
        descripcion="Se aplicó una baja autorizada de inventario.",
        entidad_tipo="BajaAlmacen", entidad_id=baja.pk,
        entidad_etiqueta=baja.folio or f"Baja {baja.pk}", actor=usuario,
        documento_referencia=baja.folio or "",
        antes={"estado": BajaAlmacen.Estado.FIRMADA}, despues={"estado": baja.estado},
        referencias={"baja_id": baja.pk,
                     "cuarentena_id": [detalle.cuarentena_id for detalle in detalles]},
        metadatos={"total_partidas": len(detalles)},
        clave_deduplicacion=f"almacen:baja:aplicada:{baja.pk}",
    )
    return baja
