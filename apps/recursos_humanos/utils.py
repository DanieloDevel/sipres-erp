from datetime import date

from dateutil.relativedelta import relativedelta
from django.utils import timezone


def calcular_antiguedad(fecha_ingreso, fecha_referencia=None):
    """Devuelve una antigüedad de calendario legible, sin persistirla."""
    if not fecha_ingreso:
        return "Sin fecha de ingreso"

    if hasattr(fecha_ingreso, "date"):
        fecha_ingreso = fecha_ingreso.date()
    hoy = fecha_referencia or timezone.localdate()
    if hasattr(hoy, "date") and not isinstance(hoy, date):
        hoy = hoy.date()

    if fecha_ingreso > hoy:
        return "Fecha de ingreso requiere revisión"

    diferencia = relativedelta(hoy, fecha_ingreso)
    partes = []
    if diferencia.years:
        partes.append(f"{diferencia.years} {'año' if diferencia.years == 1 else 'años'}")
    if diferencia.months:
        partes.append(f"{diferencia.months} {'mes' if diferencia.months == 1 else 'meses'}")
    if diferencia.days or not partes:
        partes.append(f"{diferencia.days} {'día' if diferencia.days == 1 else 'días'}")

    if len(partes) == 1:
        return partes[0]
    if len(partes) == 2:
        return " y ".join(partes)
    return f"{', '.join(partes[:-1])} y {partes[-1]}"
