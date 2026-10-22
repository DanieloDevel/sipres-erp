from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal

from django.utils import timezone

from apps.ventas.models import CotizacionDetalle


TIPOS_SERVICIO = {
    CotizacionDetalle.TipoConcepto.SERVICIO,
    CotizacionDetalle.TipoConcepto.MANO_OBRA,
}

TIPOS_PRODUCTO = {
    CotizacionDetalle.TipoConcepto.MATERIAL,
    CotizacionDetalle.TipoConcepto.EQUIPO,
    CotizacionDetalle.TipoConcepto.OTRO,
}


def cotizacion_admite_total_cero(cotizacion):
    """True solo si todas las partidas activas son servicios sin cargo explícito."""
    detalles = cotizacion.detalles.filter(activo=True)
    return detalles.exists() and not detalles.exclude(
        tipo__in=TIPOS_SERVICIO,
        sin_costo_adicional=True,
    ).exists()


def normalizar_texto_validacion(valor):
    """
    Genera una versión comparable del texto para detectar conceptos
    manuales posiblemente duplicados.
    """
    texto = str(valor or "").strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        caracter
        for caracter in texto
        if not unicodedata.combining(caracter)
    )
    texto = re.sub(r"[^a-z0-9ñ\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()

    return texto


def construir_firma_duplicado(llave_base, detalle_ids):
    """
    La firma cambia cuando se agrega o elimina una partida del grupo.
    Reordenar las partidas no invalida una aceptación previa.
    """
    ids_ordenados = sorted(int(detalle_id) for detalle_id in detalle_ids)
    contenido = f"{llave_base}|{','.join(map(str, ids_ordenados))}"

    return hashlib.sha256(
        contenido.encode("utf-8")
    ).hexdigest()[:24]


def construir_llave_duplicado(detalle):
    """
    Los productos de catálogo se comparan por producto.
    Los conceptos manuales se comparan por tipo y nombre normalizado.
    """
    if detalle.producto_cotizable_id:
        return f"producto:{detalle.producto_cotizable_id}"

    texto_base = (
        detalle.nombre_concepto
        or detalle.descripcion
        or ""
    )

    texto_normalizado = normalizar_texto_validacion(texto_base)

    if not texto_normalizado:
        return ""

    return f"manual:{detalle.tipo}:{texto_normalizado}"


def obtener_nombre_detalle(detalle):
    if detalle.nombre_concepto:
        return detalle.nombre_concepto.strip()

    if detalle.producto_cotizable:
        return detalle.producto_cotizable.nombre.strip()

    return (detalle.descripcion or "").strip()


def detalle_tiene_imagen_producto(detalle):
    """Comprueba la fuente de imagen sin depender de si se imprimirá o no."""
    if detalle.tipo in TIPOS_SERVICIO:
        return True

    if detalle.producto_cotizable_id:
        return bool(detalle.producto_cotizable.imagen)

    return bool(detalle.imagen_manual)


def crear_incidencia(
    codigo,
    mensaje,
    detalle=None,
    detalle_ids=None,
    partidas=None,
):
    incidencia = {
        "codigo": codigo,
        "mensaje": mensaje,
    }

    if detalle is not None:
        incidencia["detalle_id"] = detalle.pk
        incidencia["partida"] = detalle.partida

    if detalle_ids:
        incidencia["detalle_ids"] = list(detalle_ids)

    if partidas:
        incidencia["partidas"] = list(partidas)

    return incidencia


def validar_cotizacion(cotizacion):
    """
    Valida una cotización sin modificarla.

    Devuelve un diccionario serializable que posteriormente puede
    guardarse en Cotizacion.resultado_validacion.
    """
    detalles = list(
        cotizacion.detalles.select_related(
            "producto_cotizable",
            "producto_cotizable__producto_almacen_relacionado",
        )
        .filter(activo=True)
        .order_by("partida", "id")
    )

    errores = []
    advertencias = []
    grupos_duplicados = defaultdict(list)

    duplicados_aceptados = {
        str(firma)
        for firma in (cotizacion.duplicados_aceptados or [])
        if firma
    }

    if not (cotizacion.asunto or "").strip():
        errores.append(
            crear_incidencia(
                codigo="ASUNTO_VACIO",
                mensaje="La cotización no tiene asunto o título del documento.",
            )
        )

    if not detalles:
        errores.append(
            crear_incidencia(
                codigo="SIN_PARTIDAS",
                mensaje="La cotización no contiene partidas.",
            )
        )

    productos_despues_de_servicios = []
    comenzo_seccion_servicios = False

    for detalle in detalles:
        es_servicio = detalle.tipo in TIPOS_SERVICIO

        if es_servicio:
            comenzo_seccion_servicios = True
        elif comenzo_seccion_servicios:
            productos_despues_de_servicios.append(detalle)

        cantidad = detalle.cantidad or Decimal("0.00")
        costo = detalle.costo_unitario or Decimal("0.00")
        precio = detalle.precio_unitario or Decimal("0.00")
        porcentaje = detalle.porcentaje_ganancia
        clave_sat = (detalle.clave_sat or "").strip()
        unidad = (detalle.unidad or "").strip()
        unidad_sat = (detalle.unidad_sat or "").strip()
        nombre = obtener_nombre_detalle(detalle)
        descripcion = (detalle.descripcion or "").strip()

        if cantidad <= Decimal("0.00"):
            errores.append(
                crear_incidencia(
                    codigo="CANTIDAD_INVALIDA",
                    mensaje=(
                        f"La partida {detalle.partida} tiene una cantidad "
                        "igual o menor que cero."
                    ),
                    detalle=detalle,
                )
            )

        servicio_sin_costo = es_servicio and detalle.sin_costo_adicional

        if detalle.sin_costo_adicional and not es_servicio:
            errores.append(
                crear_incidencia(
                    codigo="SIN_COSTO_TIPO_INVALIDO",
                    mensaje=(
                        f"La partida {detalle.partida} está marcada sin costo, "
                        "pero no es un servicio."
                    ),
                    detalle=detalle,
                )
            )

        if precio <= Decimal("0.00") and not servicio_sin_costo:
            errores.append(
                crear_incidencia(
                    codigo="PRECIO_CERO",
                    mensaje=(
                        f"La partida {detalle.partida} tiene precio de venta "
                        "en cero."
                    ),
                    detalle=detalle,
                )
            )
        elif servicio_sin_costo:
            advertencias.append(
                crear_incidencia(
                    codigo="SERVICIO_SIN_COSTO_ADICIONAL",
                    mensaje=(
                        f"La partida {detalle.partida} es un servicio sin costo adicional."
                    ),
                    detalle=detalle,
                )
            )

        if costo <= Decimal("0.00"):
            advertencias.append(
                crear_incidencia(
                    codigo="COSTO_CERO",
                    mensaje=(
                        f"La partida {detalle.partida} tiene costo interno "
                        "en cero. Confirma que sea correcto."
                    ),
                    detalle=detalle,
                )
            )

        if precio > Decimal("0.00") and precio < costo:
            errores.append(
                crear_incidencia(
                    codigo="VENTA_MENOR_COSTO",
                    mensaje=(
                        f"La partida {detalle.partida} tiene un precio de venta "
                        "menor que su costo interno."
                    ),
                    detalle=detalle,
                )
            )

        if (
            precio > Decimal("0.00")
            and costo > Decimal("0.00")
            and precio == costo
        ):
            advertencias.append(
                crear_incidencia(
                    codigo="SIN_GANANCIA",
                    mensaje=(
                        f"La partida {detalle.partida} no genera ganancia."
                    ),
                    detalle=detalle,
                )
            )

        if porcentaje is None:
            advertencias.append(
                crear_incidencia(
                    codigo="PORCENTAJE_VACIO",
                    mensaje=(
                        f"La partida {detalle.partida} no tiene porcentaje "
                        "de ganancia definido."
                    ),
                    detalle=detalle,
                )
            )

        if not clave_sat:
            errores.append(
                crear_incidencia(
                    codigo="CLAVE_SAT_VACIA",
                    mensaje=(
                        f"La partida {detalle.partida} no tiene clave SAT."
                    ),
                    detalle=detalle,
                )
            )
        elif not re.fullmatch(r"\d{8}", clave_sat):
            errores.append(
                crear_incidencia(
                    codigo="CLAVE_SAT_INVALIDA",
                    mensaje=(
                        f"La clave SAT de la partida {detalle.partida} "
                        "debe contener exactamente 8 dígitos."
                    ),
                    detalle=detalle,
                )
            )

        if not unidad:
            errores.append(
                crear_incidencia(
                    codigo="UNIDAD_VACIA",
                    mensaje=(
                        f"La partida {detalle.partida} no tiene unidad."
                    ),
                    detalle=detalle,
                )
            )

        if not unidad_sat:
            advertencias.append(
                crear_incidencia(
                    codigo="UNIDAD_SAT_VACIA",
                    mensaje=(
                        f"La partida {detalle.partida} no tiene unidad SAT."
                    ),
                    detalle=detalle,
                )
            )

        if not nombre:
            errores.append(
                crear_incidencia(
                    codigo="NOMBRE_VACIO",
                    mensaje=(
                        f"La partida {detalle.partida} no tiene nombre "
                        "de concepto."
                    ),
                    detalle=detalle,
                )
            )

        if not descripcion:
            errores.append(
                crear_incidencia(
                    codigo="DESCRIPCION_VACIA",
                    mensaje=(
                        f"La partida {detalle.partida} no tiene descripción."
                    ),
                    detalle=detalle,
                )
            )

        if not es_servicio and not detalle_tiene_imagen_producto(detalle):
            errores.append(
                crear_incidencia(
                    codigo="IMAGEN_PRODUCTO_FALTANTE",
                    mensaje=(
                        f"Falta la foto o imagen del producto en la partida "
                        f"{detalle.partida}: {nombre or 'concepto sin nombre'}."
                    ),
                    detalle=detalle,
                )
            )

        if (
            not es_servicio
            and detalle.producto_cotizable
            and not detalle.producto_cotizable.producto_almacen_relacionado_id
        ):
            advertencias.append(
                crear_incidencia(
                    codigo="SIN_RELACION_ALMACEN",
                    mensaje=(
                        f"La partida {detalle.partida} no está relacionada "
                        "con un producto de Almacén."
                    ),
                    detalle=detalle,
                )
            )

        llave_duplicado = construir_llave_duplicado(detalle)

        if llave_duplicado:
            grupos_duplicados[llave_duplicado].append(detalle)

    if productos_despues_de_servicios:
        partidas_desordenadas = [
            detalle.partida
            for detalle in productos_despues_de_servicios
        ]

        errores.append(
            crear_incidencia(
                codigo="ORDEN_INCORRECTO",
                mensaje=(
                    "Hay productos o materiales colocados después de los "
                    "servicios. Los servicios deben quedar al final."
                ),
                detalle_ids=[
                    detalle.pk
                    for detalle in productos_despues_de_servicios
                ],
                partidas=partidas_desordenadas,
            )
        )

    duplicados = []

    for llave_base, grupo in grupos_duplicados.items():
        if len(grupo) < 2:
            continue

        detalle_ids = [detalle.pk for detalle in grupo]
        partidas = [detalle.partida for detalle in grupo]

        firma = construir_firma_duplicado(
            llave_base,
            detalle_ids,
        )

        aceptado = firma in duplicados_aceptados

        duplicados.append(
            {
                "firma": firma,
                "nombre": obtener_nombre_detalle(grupo[0]),
                "detalle_ids": detalle_ids,
                "partidas": partidas,
                "aceptado": aceptado,
            }
        )

    duplicados_pendientes = [
        duplicado
        for duplicado in duplicados
        if not duplicado["aceptado"]
    ]

    puede_validar = (
        not errores
        and not duplicados_pendientes
    )

    return {
        "cotizacion_id": cotizacion.pk,
        "folio": cotizacion.folio,
        "generado_en": timezone.now().isoformat(),
        "puede_validar": puede_validar,
        "errores": errores,
        "advertencias": advertencias,
        "duplicados": duplicados,
        "orden_correcto": not bool(productos_despues_de_servicios),
        "resumen": {
            "partidas": len(detalles),
            "errores": len(errores),
            "advertencias": len(advertencias),
            "duplicados": len(duplicados),
            "duplicados_pendientes": len(duplicados_pendientes),
            "duplicados_aceptados": (
                len(duplicados) - len(duplicados_pendientes)
            ),
        },
    }
