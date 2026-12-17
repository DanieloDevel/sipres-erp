from urllib.parse import urlsplit

from django.conf import settings


def enlaces_externos(request):
    if not getattr(settings, "SIPRES_EXTERNAL_INTEGRATIONS_ENABLED", False):
        return {"centro_reportes_external_url": ""}
    valor = getattr(settings, "CENTRO_REPORTES_EXTERNAL_URL", "").strip()
    try:
        parsed = urlsplit(valor)
        host_local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    except ValueError:
        return {"centro_reportes_external_url": ""}
    valida = bool(
        valor and parsed.netloc and not parsed.username and not parsed.password
        and not parsed.query and not parsed.fragment
        and (parsed.scheme == "https" or (parsed.scheme == "http" and host_local))
    )
    return {"centro_reportes_external_url": valor if valida else ""}
