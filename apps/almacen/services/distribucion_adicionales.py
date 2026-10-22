from decimal import Decimal
from uuid import UUID, uuid5

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.almacen.models import (
    PreparacionServicioAlmacen,
    DevolucionAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenDetalle,
)
from apps.almacen.services.devoluciones import (
    cantidad_disponible_devolucion_detalle,
    registrar_devolucion_vale,
)


def distribuir_conciliacion_pendiente(partidas, cantidad_consumida_total):
    """Distribución pura: consume COTIZACION→EXTRA y devuelve EXTRA→COTIZACION.

    ``partidas`` contiene filas ya reducidas a su cantidad pendiente. El llamador
    debe agrupar solo producto y unidad exactos, excluyendo series/retornables.
    """
    cantidad = Decimal(str(cantidad_consumida_total))
    filas = [dict(fila, pendiente=Decimal(str(fila["pendiente"]))) for fila in partidas]
    total = sum((fila["pendiente"] for fila in filas), Decimal("0.00"))
    if cantidad < 0 or cantidad > total:
        raise ValidationError("El consumo debe estar entre cero y la cantidad pendiente.")
    for fila in filas:
        if fila.get("tipo_control") != ProductoAlmacen.TipoControl.CONSUMIBLE:
            raise ValidationError("Los productos retornables o serializados no pueden agruparse.")
    consumible = cantidad
    for origen in (PreparacionServicioDetalle.Origen.COTIZACION, PreparacionServicioDetalle.Origen.EXTRA):
        for fila in [f for f in filas if f["origen"] == origen]:
            fila["consumido"] = min(fila["pendiente"], consumible)
            consumible -= fila["consumido"]
    for fila in filas:
        fila.setdefault("consumido", Decimal("0.00"))
        fila["devuelto"] = fila["pendiente"] - fila["consumido"]
    # La presentación de devoluciones se ordena EXTRA primero sin alterar el
    # reparto de consumo ni la identidad del vale/detalle.
    return sorted(
        filas,
        key=lambda f: (0 if f["origen"] == PreparacionServicioDetalle.Origen.EXTRA else 1, f.get("detalle_id", 0)),
    )


def _unidad_compatible(unidad):
    return " ".join(str(unidad or "").strip().upper().split())


def grupos_distribuibles_visita(preparacion):
    """Agrupa pendientes fiables sin perder el detalle físico de origen."""
    detalles = ValeSalidaAlmacenDetalle.objects.filter(
        vale__preparacion=preparacion,
        vale__estado=ValeSalidaAlmacen.Estado.ENTREGADO,
        tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
    ).select_related("vale", "producto").prefetch_related(
        "detalles_devolucion", "incidencias_devolucion"
    ).order_by("vale__numero_salida", "pk")
    grupos = {}
    for detalle in detalles:
        pendiente = cantidad_disponible_devolucion_detalle(detalle)
        if pendiente <= 0 or not detalle.producto_id or not _unidad_compatible(detalle.unidad):
            continue
        clave = (detalle.producto_id, _unidad_compatible(detalle.unidad))
        grupos.setdefault(clave, []).append({
            "detalle_id": detalle.pk,
            "vale_id": detalle.vale_id,
            "vale_folio": detalle.vale.folio,
            "producto": detalle.producto_nombre,
            "unidad": detalle.unidad,
            "origen": detalle.origen_preparacion,
            "pendiente": pendiente,
            "tipo_control": detalle.tipo_control,
        })
    resultado = []
    for (producto_id, unidad), filas in grupos.items():
        origenes = {fila["origen"] for fila in filas}
        if not {PreparacionServicioDetalle.Origen.COTIZACION,
                PreparacionServicioDetalle.Origen.EXTRA}.issubset(origenes):
            continue
        resultado.append({
            "clave": f"{producto_id}:{unidad}", "producto_id": producto_id,
            "producto": filas[0]["producto"], "unidad": filas[0]["unidad"],
            "cantidad_pendiente": sum((f["pendiente"] for f in filas), Decimal("0.00")),
            "partidas": filas,
        })
    return resultado


def previsualizar_distribuciones(preparacion, consumos):
    grupos = {g["clave"]: g for g in grupos_distribuibles_visita(preparacion)}
    resultado = []
    for clave, valor in consumos.items():
        if clave not in grupos or str(valor).strip() == "":
            continue
        grupo = grupos[clave]
        filas = distribuir_conciliacion_pendiente(grupo["partidas"], valor)
        resultado.append({**grupo, "consumo_total": Decimal(str(valor)), "distribucion": filas})
    return resultado


@transaction.atomic
def registrar_distribuciones_agrupadas(*, preparacion_id, consumos, usuario,
                                       clave_idempotencia, observaciones=None,
                                       foto_general=None):
    """Confirma varias salidas preservando un movimiento por vale y detalle."""
    preparacion = PreparacionServicioAlmacen.objects.select_for_update().get(pk=preparacion_id)
    try:
        clave_base = UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError("La clave de seguridad de la conciliación no es válida.") from exc
    vales_ids = list(preparacion.vales_salida.values_list("pk", flat=True))
    claves_derivadas = [
        uuid5(clave_base, f"vale:{vale_id}:{condicion}")
        for vale_id in vales_ids for condicion in ("CONSUMIDO", "BUENO")
    ]
    if DevolucionAlmacen.objects.filter(clave_idempotencia__in=claves_derivadas).exists():
        return []
    vistas = previsualizar_distribuciones(preparacion, consumos)
    if not vistas:
        raise ValidationError("Selecciona al menos un grupo compatible para conciliar.")
    por_vale = {}
    for grupo in vistas:
        for fila in grupo["distribucion"]:
            for condicion, cantidad in (
                ("CONSUMIDO", fila["consumido"]), ("BUENO", fila["devuelto"])
            ):
                if cantidad > 0:
                    por_vale.setdefault((fila["vale_id"], condicion), []).append(
                        (fila["detalle_id"], condicion, cantidad)
                    )
    resultados = []
    evidencia = foto_general
    orden = {"CONSUMIDO": 0, "BUENO": 1}
    for vale_id, condicion_bloque in sorted(por_vale, key=lambda x: (x[0], orden[x[1]])):
        partidas = {
            detalle_id: {"cantidad": cantidad, "condicion": condicion,
                         "observaciones": observaciones or "Distribución agrupada confirmada.",
                         "foto": None, "confirmacion_perdida": False}
            for detalle_id, condicion, cantidad in por_vale[(vale_id, condicion_bloque)]
        }
        resultado = registrar_devolucion_vale(
            vale_id=vale_id, usuario=usuario,
            clave_idempotencia=uuid5(clave_base, f"vale:{vale_id}:{condicion_bloque}"),
            partidas=partidas, observaciones=observaciones,
            foto_general=evidencia,
        )
        resultados.append(resultado)
        evidencia = None
    return resultados
