
"""Configuración de SiPREs para ejecución en Docker."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .settings import *


def requerida(nombre):
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        raise ImproperlyConfigured(
            f"Falta la variable obligatoria: {nombre}"
        )
    return valor


# Seguridad: no permitir valores de desarrollo.
SECRET_KEY = requerida("SECRET_KEY")

if SECRET_KEY == "clave-local-temporal-sipres":
    raise ImproperlyConfigured(
        "No se permite la clave secreta local en Docker."
    )

DEBUG = False

ALLOWED_HOSTS = [
    host.strip()
    for host in requerida("ALLOWED_HOSTS").split(",")
    if host.strip()
]

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "ALLOWED_HOSTS debe contener hosts explícitos."
    )

CSRF_TRUSTED_ORIGINS = [
    origen.strip()
    for origen in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origen.strip()
]

# Base de datos exclusiva de Docker.
nombre_base = requerida("DB_NAME")

if nombre_base in {
    "db_sipres",
    "sipres_piloto",
    "sipres_gds_limpio",
}:
    raise ImproperlyConfigured(
        "Docker no puede utilizar una base operativa protegida."
    )

if nombre_base != "sipres_docker":
    raise ImproperlyConfigured(
        "La instalación local debe utilizar sipres_docker."
    )

DATABASES["default"].update({
    "NAME": nombre_base,
    "USER": requerida("DB_USER"),
    "PASSWORD": requerida("DB_PASSWORD"),
    "HOST": requerida("DB_HOST"),
    "PORT": os.getenv("DB_PORT", "3306"),
})

# Almacenamiento persistente.
STATIC_URL = "/static/"
STATIC_ROOT = Path("/app/staticfiles")
MEDIA_URL = "/media/"
MEDIA_ROOT = Path("/app/media")

# Cookies y proxy.
DOCKER_LOCAL_HTTP = os.getenv("DOCKER_LOCAL_HTTP", "False") == "True"

SESSION_COOKIE_SECURE = not DOCKER_LOCAL_HTTP
CSRF_COOKIE_SECURE = not DOCKER_LOCAL_HTTP
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True

# La redirección HTTPS deberá activarse cuando Nginx
# tenga certificados y se compruebe la conexión.
SECURE_SSL_REDIRECT = False
