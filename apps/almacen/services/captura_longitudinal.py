"""Captura preparatoria: no crea unidades operativas ni modifica existencias."""
from decimal import Decimal
from uuid import UUID
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from apps.almacen.models import (
    ProductoAlmacen, UbicacionAlmacen, ExistenciaAlmacen,
    RegularizacionLongitudinalAlmacen,
)
from .entradas_inventario import usuario_puede_registrar_entrada_manual
from .precision_cantidades import metraje_decimal

ESTADOS = (("NUEVO", "Bobina nueva"), ("USADO", "Bobina usada"), ("PEDACERIA", "Pedacería"))


@transaction.atomic
def guardar_medicion(*, producto_id, filas, justificacion, usuario, clave):
    if not usuario_puede_registrar_entrada_manual(usuario):
        raise PermissionDenied
    try:
        clave = UUID(str(clave))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError("Clave de captura inválida.") from exc
    justificacion = (justificacion or "").strip()
    if not justificacion or len(justificacion) > 500:
        raise ValidationError("Indica el motivo de la medición (máximo 500 caracteres).")
    if not 1 <= len(filas) <= 100:
        raise ValidationError("Registra entre 1 y 100 unidades físicas.")
    producto = ProductoAlmacen.objects.select_for_update().select_related("unidad").get(pk=producto_id)
    if not producto.es_longitudinal or not producto.activo or producto.control_longitudinal:
        raise ValidationError("El producto no admite esta captura preparatoria.")
    detalle = []
    total = Decimal("0")
    for fila in filas:
        estado = fila["estado"]
        if estado not in dict(ESTADOS):
            raise ValidationError("Estado de uso inválido.")
        metraje = metraje_decimal(fila["metraje"])
        nota = (fila.get("observaciones") or "").strip()
        if len(nota) > 250:
            raise ValidationError("Las observaciones admiten hasta 250 caracteres.")
        ubicacion = UbicacionAlmacen.objects.select_related("almacen").filter(pk=fila["ubicacion_id"]).first()
        if not ubicacion or not ubicacion.es_operativa:
            raise ValidationError("Selecciona una ubicación operativa.")
        detalle.append({"estado": estado, "presentacion": "TRAMO" if estado == "PEDACERIA" else "BOBINA",
                        "metraje": str(metraje), "ubicacion_id": ubicacion.pk,
                        "ubicacion": ubicacion.etiqueta_completa, "observaciones": nota})
        total += metraje
    total = metraje_decimal(total)
    previo = RegularizacionLongitudinalAlmacen.objects.filter(clave_captura=clave).first()
    if previo:
        # La etiqueta de ubicación es una fotografía histórica; no se compara en reintentos.
        def identidad(items):
            return [{k:v for k,v in item.items() if k != "ubicacion"} for item in items]
        if (previo.producto_id != producto.pk or previo.registrado_por_id != usuario.pk
                or previo.justificacion != justificacion or identidad(previo.detalle_medicion) != identidad(detalle)):
            raise ValidationError("La clave ya corresponde a otra captura.")
        return previo, False
    posiciones = list(ExistenciaAlmacen.objects.select_for_update().filter(producto=producto))
    saldo = metraje_decimal(sum((x.cantidad_total for x in posiciones), Decimal("0")), permite_cero=True)
    return RegularizacionLongitudinalAlmacen.objects.create(
        producto=producto, unidad_anterior=producto.unidad.nombre, cantidad_anterior=saldo,
        metraje_verificado=total, detalle_medicion=detalle, justificacion=justificacion,
        registrado_por=usuario, clave_captura=clave,
    ), True
