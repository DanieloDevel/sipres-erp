"""Orden estable de partidas de cotización por unidad de medida."""

from collections import OrderedDict
from dataclasses import dataclass
import unicodedata

from django.db import transaction

from apps.ventas.models import Cotizacion, CotizacionDetalle


EQUIVALENCIAS_UNIDAD = {
    "PZA": "PZA",
    "PIEZA": "PZA",
    "PIEZAS": "PZA",
    "MTS": "MTS",
    "MT": "MTS",
    "METRO": "MTS",
    "METROS": "MTS",
    "SERV": "SERV",
    "SERVICIO": "SERV",
    "SERVICIOS": "SERV",
}


def normalizar_unidad_agrupacion(unidad):
    texto = unicodedata.normalize("NFKD", str(unidad or "").strip().upper())
    texto = "".join(caracter for caracter in texto if not unicodedata.combining(caracter))
    texto = " ".join(texto.replace(".", "").split())
    return EQUIVALENCIAS_UNIDAD.get(texto, texto or "SIN_UNIDAD")


def ordenar_detalles_por_unidad(detalles):
    """Agrupa establemente; conserva aparición de grupos y deja servicios al final."""
    grupos = OrderedDict()
    servicios = []
    for detalle in detalles:
        unidad = normalizar_unidad_agrupacion(detalle.unidad)
        if detalle.es_servicio or unidad == "SERV":
            servicios.append(detalle)
            continue
        grupos.setdefault(unidad, []).append(detalle)
    return [detalle for grupo in grupos.values() for detalle in grupo] + servicios


@dataclass(frozen=True)
class ResultadoOrdenPartidas:
    orden_ids: tuple
    modificado: bool


@transaction.atomic
def reordenar_cotizacion_por_unidad(cotizacion_id):
    cotizacion = Cotizacion.objects.select_for_update().get(pk=cotizacion_id)
    detalles = list(
        CotizacionDetalle.objects.select_for_update()
        .filter(cotizacion=cotizacion, activo=True)
        .order_by("partida", "pk")
    )
    ordenados = ordenar_detalles_por_unidad(detalles)
    modificados = []
    for numero, detalle in enumerate(ordenados, start=1):
        if detalle.partida != numero:
            detalle.partida = numero
            modificados.append(detalle)
    if modificados:
        CotizacionDetalle.objects.bulk_update(modificados, ["partida"])
        cotizacion.invalidar_validacion()
    return ResultadoOrdenPartidas(
        orden_ids=tuple(detalle.pk for detalle in ordenados),
        modificado=bool(modificados),
    )
