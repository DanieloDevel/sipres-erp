"""Fixture de cotizaciones para tests aislados, usando folios centrales reales.

Nunca debe utilizarse desde vistas, comandos o una base institucional.
La serie y el actor se crean dentro de la SQLite temporal del test runner.
"""

from django.contrib.auth import get_user_model
from django.test import override_settings

from apps.ventas.models import Cotizacion, SerieFolioCotizacion
from apps.ventas.services.folios_cotizacion import asignar_folio_cotizacion


SERIE_PRUEBAS = "SIPRES_TEST_CENTRAL"


def crear_cotizacion_con_folio_prueba(**campos):
    """Crea V1 con registro UTILIZADO e historial real, sin anular validaciones."""
    if "consecutivo" in campos or "folio" in campos:
        raise ValueError("La fixture no admite consecutivos ni folios manuales.")
    if campos.get("version", 1) != 1:
        raise ValueError("Esta fixture solo admite la primera versión comercial.")

    # El actor solo existe en la base de pruebas, no representa a un vendedor.
    usuario, _ = get_user_model().objects.get_or_create(
        username="__sipres_folios_test_actor__",
        defaults={"is_active": True, "is_staff": True, "is_superuser": True},
    )
    if not usuario.is_active or not usuario.is_superuser:
        raise AssertionError("El actor técnico de fixtures fue modificado.")

    serie, _ = SerieFolioCotizacion.objects.get_or_create(
        clave=SERIE_PRUEBAS,
        defaults={
            "serie": "GDS",
            "sucursal": "XAL",
            "prefijo": "GDS/XAL-",
            "ancho_numerico": 5,
            "siguiente_consecutivo": Cotizacion.CONSECUTIVO_INICIAL + 1,
            "ultimo_consecutivo_protegido": Cotizacion.CONSECUTIVO_INICIAL,
            "conciliada": True,
            "confirmacion_administrativa": True,
            "activa": True,
        },
    )
    if not (
        serie.activa and serie.conciliada and serie.confirmacion_administrativa
        and serie.ultimo_consecutivo_protegido is not None
        and serie.siguiente_consecutivo > serie.ultimo_consecutivo_protegido
    ):
        raise AssertionError("La serie de pruebas no cumple el contrato central.")

    with override_settings(COTIZACION_FOLIO_SERIE_CLAVE=SERIE_PRUEBAS):
        return asignar_folio_cotizacion(Cotizacion(**campos), usuario=usuario)
