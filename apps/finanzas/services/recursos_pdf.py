"""Política cerrada para recursos de PDF preliminares de Finanzas."""
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from weasyprint.urls import URLFetchingError
from apps.core.weasyprint_recursos import (
    _ruta_estatica_relativa, _archivo_estatico, _PolicyURLFetcher,
    default_url_fetcher,
)

# El formato actual usa CSS inline y únicamente este recurso externo al HTML.
RECURSOS_PERMITIDOS = frozenset({"img/modules/finanzas/gds_factura_logo.jpg"})


def crear_url_fetcher_finanzas(*, base_url):
    base = urlsplit(base_url)
    static = urlsplit(str(settings.STATIC_URL))
    origenes = {(base.scheme.lower(), base.netloc.lower())}
    if static.scheme in ("http", "https") and static.netloc:
        origenes.add((static.scheme.lower(), static.netloc.lower()))
    directorios = [Path(p).resolve() for p in settings.STATICFILES_DIRS if isinstance(p, (str, Path))]
    if settings.STATIC_ROOT:
        directorios.append(Path(settings.STATIC_ROOT).resolve())

    def fetcher(url):
        try:
            parsed = urlsplit(url)
            if (parsed.scheme.lower(), parsed.netloc.lower()) not in origenes or parsed.scheme.lower() not in ("http", "https"):
                raise URLFetchingError("Origen no permitido en PDF de Finanzas.")
            if parsed.query or parsed.fragment or parsed.username or parsed.password:
                raise URLFetchingError("URL no permitida en PDF de Finanzas.")
            relativa = _ruta_estatica_relativa(url)
            if relativa not in RECURSOS_PERMITIDOS:
                raise URLFetchingError("Recurso no permitido en PDF de Finanzas.")
            archivo = _archivo_estatico(relativa).resolve(strict=True)
            if not any(archivo == raiz / relativa for raiz in directorios):
                raise URLFetchingError("Archivo fuera de la ubicación autorizada.")
        except (ValueError, OSError, RuntimeError) as exc:
            raise URLFetchingError("Recurso inválido en PDF de Finanzas.") from exc
        # Nunca delegar una URL proporcionada por el documento.
        return default_url_fetcher(archivo.as_uri())

    return _PolicyURLFetcher(fetcher)
