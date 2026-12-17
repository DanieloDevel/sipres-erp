"""Configuración segura por defecto, sin generar ni registrar secretos."""
from django.core.exceptions import ImproperlyConfigured


def secreto_requerido(valor):
    if (not valor or valor != valor.strip() or len(valor) < 50
            or len(set(valor)) < 5 or valor.startswith("django-insecure-")
            or valor == "clave-local-temporal-sipres"):
        raise ImproperlyConfigured("SECRET_KEY debe ser explícita y cumplir la política de seguridad.")
    return valor


def hosts_explicitos(valor):
    hosts = [h.strip() for h in valor.split(",") if h.strip()]
    if not hosts or any("*" in h or h.startswith(".") for h in hosts):
        raise ImproperlyConfigured("ALLOWED_HOSTS requiere nombres o IP explícitos, sin comodines.")
    return hosts


def token_site_survey(valor):
    token = (valor or "").strip()
    # No aceptar el marcador histórico ni credenciales débiles por defecto.
    if len(token) < 32 or token.upper() == "CAMBIAR_TOKEN_SITE_SURVEY_LOCAL":
        return ""
    return token
