"""Resolución segura de recursos para documentos generados con WeasyPrint."""

from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.contrib.staticfiles import finders
from weasyprint.urls import URLFetcher, URLFetchingError


def default_url_fetcher(url):
    """Delegación local a la API pública nueva; nombre conservado para pruebas."""
    return URLFetcher().fetch(url)


class _PolicyURLFetcher(URLFetcher):
    """Adapta la política de SiPREs al contrato de WeasyPrint 68–70."""

    def __init__(self, policy):
        super().__init__()
        self._policy = policy

    def fetch(self, url, headers=None):
        # No propagar encabezados externos al acceso local.
        return self._policy(url)

    def __call__(self, url):
        return self.fetch(url)


def _ruta_estatica_relativa(url):
    """Extrae una ruta bajo STATIC_URL sin aceptar traversal ni rutas absolutas."""
    static_path = urlsplit(str(settings.STATIC_URL)).path or "/static/"
    if not static_path.startswith("/"):
        static_path = f"/{static_path}"
    static_path = f"{static_path.rstrip('/')}/"

    path = unquote(urlsplit(url).path)
    if not path.startswith(static_path):
        return None

    relative = path[len(static_path) :]
    pure_path = PurePosixPath(relative)
    if (
        not relative
        or pure_path.is_absolute()
        or ".." in pure_path.parts
        or "\\" in relative
        or "\x00" in relative
    ):
        raise URLFetchingError("Ruta estática no permitida.")
    return pure_path.as_posix()


def _archivo_estatico(relative):
    """Localiza un estático autorizado por Django o por STATIC_ROOT."""
    located = finders.find(relative)
    candidates = [located] if isinstance(located, str) else list(located or [])

    static_root = getattr(settings, "STATIC_ROOT", None)
    if static_root:
        candidates.append(Path(static_root) / relative)

    for candidate in candidates:
        try:
            path = Path(candidate).resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if path.is_file():
            return path
    raise URLFetchingError("Recurso estático no encontrado.")


def crear_url_fetcher_estaticos(*, base_url):
    """Crea un fetcher que lee STATIC_URL localmente y delega el resto.

    Las rutas de ``MEDIA_URL`` no se traducen al sistema de archivos. Los
    recursos externos legítimos conservan el comportamiento de WeasyPrint.
    """
    base = urlsplit(base_url)
    base_origin = (base.scheme.lower(), base.netloc.lower())
    static_url = urlsplit(str(settings.STATIC_URL))
    allowed_origins = {base_origin}
    if static_url.netloc:
        allowed_origins.add(
            (static_url.scheme.lower(), static_url.netloc.lower())
        )

    def fetcher(url):
        parsed = urlsplit(url)
        relative = _ruta_estatica_relativa(url)
        if relative is None:
            return default_url_fetcher(url)

        origin = (parsed.scheme.lower(), parsed.netloc.lower())
        if parsed.netloc and origin not in allowed_origins:
            raise URLFetchingError("Origen externo no autorizado para STATIC_URL.")

        path = _archivo_estatico(relative)
        # Se delega únicamente la apertura de la URI local ya validada. Esto
        # conserva el contrato de respuesta de la versión instalada de
        # WeasyPrint sin realizar tráfico HTTP ni desactivar TLS.
        return default_url_fetcher(path.as_uri())

    return _PolicyURLFetcher(fetcher)
