"""Acceso controlado a las imágenes usadas por las cotizaciones.

Este módulo no es un servidor genérico de ``MEDIA_ROOT``. Únicamente resuelve
archivos de las dos colecciones de imágenes comerciales que pueden mostrarse
en el cotizador y comprueba que el nombre siga referenciado por la base de
datos antes de abrirlo.
"""

from pathlib import Path, PurePosixPath

from django.core.exceptions import SuspiciousFileOperation
from django.urls import reverse


PREFIJO_CATALOGO = "ventas/catalogo/productos/"
PREFIJO_CONCEPTOS = "ventas/cotizaciones/conceptos/"
PREFIJO_ALMACEN = "almacen/productos/"


def _nombre_relativo_seguro(nombre, prefijo):
    nombre = str(nombre or "")
    if not nombre.startswith(prefijo):
        return None

    relativo = nombre[len(prefijo) :]
    ruta = PurePosixPath(relativo)
    if (
        not relativo
        or ruta.is_absolute()
        or ".." in ruta.parts
        or "\\" in relativo
    ):
        return None
    return ruta.as_posix()


def url_imagen_protegida(campo):
    """Devuelve la URL autenticada de una imagen comercial permitida."""
    if not campo or not getattr(campo, "name", ""):
        return ""

    nombre = campo.name
    relativo = _nombre_relativo_seguro(nombre, PREFIJO_CATALOGO)
    if relativo:
        return reverse(
            "ventas:imagen_catalogo_protegida",
            kwargs={"nombre": relativo},
        )

    relativo = _nombre_relativo_seguro(nombre, PREFIJO_CONCEPTOS)
    if relativo:
        return reverse(
            "ventas:imagen_concepto_protegida",
            kwargs={"nombre": relativo},
        )
    relativo = _nombre_relativo_seguro(nombre, PREFIJO_ALMACEN)
    if relativo:
        return reverse(
            "ventas:imagen_almacen_protegida",
            kwargs={"nombre": relativo},
        )
    return ""


def uri_imagen_local_pdf(campo):
    """URI local para que WeasyPrint incruste una imagen ya validada por modelo."""
    if not campo or not getattr(campo, "name", ""):
        return ""
    if not (
        _nombre_relativo_seguro(campo.name, PREFIJO_CATALOGO)
        or _nombre_relativo_seguro(campo.name, PREFIJO_CONCEPTOS)
        or _nombre_relativo_seguro(campo.name, PREFIJO_ALMACEN)
    ):
        return ""
    try:
        ruta = Path(campo.path).resolve(strict=True)
        raiz = Path(campo.storage.location).resolve(strict=True)
        ruta.relative_to(raiz)
    except (AttributeError, FileNotFoundError, OSError, ValueError):
        return ""
    return ruta.as_uri()


def abrir_imagen_referenciada(*, coleccion, nombre):
    """Valida referencia y abre la imagen; no admite rutas arbitrarias."""
    from apps.almacen.models import ProductoAlmacen
    from apps.ventas.models import CotizacionDetalle, ProductoCotizable

    if coleccion == "catalogo":
        prefijo = PREFIJO_CATALOGO
        modelo = ProductoCotizable
        filtro = "imagen"
    elif coleccion == "conceptos":
        prefijo = PREFIJO_CONCEPTOS
        modelo = CotizacionDetalle
        filtro = "imagen_manual"
    elif coleccion == "almacen":
        prefijo = PREFIJO_ALMACEN
        modelo = ProductoAlmacen
        filtro = "imagen"
    else:
        return None

    relativo = _nombre_relativo_seguro(f"{prefijo}{nombre}", prefijo)
    if not relativo:
        return None

    nombre_completo = f"{prefijo}{relativo}"
    if not modelo.objects.filter(**{filtro: nombre_completo}).exists():
        return None

    campo = modelo._meta.get_field(filtro)
    try:
        return campo.storage.open(nombre_completo, "rb")
    except (FileNotFoundError, OSError, SuspiciousFileOperation):
        return None

