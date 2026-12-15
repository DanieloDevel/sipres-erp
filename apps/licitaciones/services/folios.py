"""Asignación anual, serializada en InnoDB y persistente tras confirmar el expediente."""
import re
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone
from apps.sistema.models import ModuloSistema
from ..models import ExpedienteLicitacion, SerieFolioLicitacion


def siguiente_folio_bloqueado():
    """Uso interno: debe pertenecer a la misma transacción que crea el expediente.

    El registro existente del módulo serializa incluso la primera creación de
    una serie anual. No se publica un folio hasta confirmar la transacción.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("El folio requiere una transacción activa.")
    modulo = ModuloSistema.objects.select_for_update().filter(clave="LICITACIONES", activo=True).first()
    if modulo is None:
        raise ValidationError("El módulo Licitaciones no está activo.")
    ejercicio = timezone.localdate().year
    prefijo = f"LIC-{ejercicio:04d}-"
    serie = SerieFolioLicitacion.objects.select_for_update().filter(ejercicio=ejercicio).first()
    if serie is None:
        # Compatibilidad con folios previos si la serie se incorpora a una BD no vacía.
        maximo = 0
        patron = re.compile(re.escape(prefijo) + r"([0-9]+)", re.IGNORECASE)
        for folio in ExpedienteLicitacion.objects.filter(folio__istartswith=prefijo).values_list("folio", flat=True):
            coincidencia = patron.fullmatch(folio)
            if coincidencia:
                maximo = max(maximo, int(coincidencia.group(1)))
        serie = SerieFolioLicitacion.objects.create(ejercicio=ejercicio, ultimo_consecutivo=maximo)
    # No truncar a cuatro dígitos; evitar colisiones con altas históricas externas.
    numero = serie.ultimo_consecutivo + 1
    while ExpedienteLicitacion.objects.filter(folio=f"{prefijo}{numero:04d}").exists():
        numero += 1
    if numero > 9223372036854775807:
        raise ValidationError("Se agotó la serie de folios.")
    serie.ultimo_consecutivo = numero
    serie.save(update_fields=["ultimo_consecutivo", "actualizado_en"])
    return f"{prefijo}{numero:04d}"
