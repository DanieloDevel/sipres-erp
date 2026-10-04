from apps.almacen.services import (
    obtener_conciliacion_servicio,
    obtener_conciliacion_visita,
)


def consultar_conciliacion_visita(preparacion):
    return obtener_conciliacion_visita(preparacion)


def consultar_conciliacion_servicio(requisicion):
    return obtener_conciliacion_servicio(requisicion)
