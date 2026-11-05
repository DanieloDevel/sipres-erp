"""Reglas de recepción física de paquetería, independientes de Compras."""

from django.conf import settings

from apps.almacen.models import AlmacenFisico


# Identidad natural única en AlmacenFisico (empresa, nombre). Evitar IDs
# numéricos: varían entre sandbox, bases institucionales y despliegues.
def obtener_almacen_receptor_paqueteria():
    empresa = getattr(settings, "PAQUETERIA_RECEPCION_EMPRESA", "GDS")
    nombre = getattr(settings, "PAQUETERIA_RECEPCION_ALMACEN", "Almacén Principal")
    return AlmacenFisico.objects.filter(
        empresa=empresa, nombre=nombre, activo=True,
    ).first()


def clasificacion_pedido_esperado(orden):
    """Finalidad comercial de un pedido; NO indica el lugar físico de recepción.

    Compatibilidad: los snapshots históricos pueden usar ALMACEN en vez de
    STOCK. Cuando el destino es ilegible, no presumimos que sea inventario.
    """
    tipos = set()
    for partida in orden.partidas.all():
        for destino in partida.destino_snapshot or []:
            if not isinstance(destino, dict):
                continue
            tipo = destino.get("tipo")
            if tipo == "SERVICIO" or (not tipo and destino.get("detalle_requisicion_id")):
                tipos.add("SERVICIO")
            elif tipo in {"STOCK", "ALMACEN"} or (not tipo and destino.get("almacen_id")):
                tipos.add("STOCK")
    if tipos == {"SERVICIO"}:
        return "SERVICIO"
    if tipos == {"STOCK"}:
        return "REABASTECIMIENTO"
    if tipos == {"SERVICIO", "STOCK"}:
        return "MIXTO"
    return "POR_IDENTIFICAR"
