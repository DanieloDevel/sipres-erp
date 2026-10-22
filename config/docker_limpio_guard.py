"""Validaciones puras para impedir cruces entre los dos laboratorios Docker."""
from django.core.exceptions import ImproperlyConfigured


BASE_DESTINO = "sipres_docker_limpio"
HOST_DESTINO = "db_limpio"
CONFIRMACION_AISLAMIENTO = "SIPRES_DOCKER_LIMPIO_AISLADO"
BASES_PROTEGIDAS = {"db_sipres", "sipres_piloto", "sipres_gds_limpio", "sipres_docker"}


def validar_entorno_limpio(valores):
    requeridas = ("SECRET_KEY", "ALLOWED_HOSTS", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")
    faltantes = [nombre for nombre in requeridas if not str(valores.get(nombre, "")).strip()]
    if faltantes:
        raise ImproperlyConfigured("Faltan variables obligatorias del laboratorio limpio: " + ", ".join(faltantes))
    nombre = str(valores["DB_NAME"]).strip()
    host = str(valores["DB_HOST"]).strip()
    if nombre in BASES_PROTEGIDAS or nombre != BASE_DESTINO:
        raise ImproperlyConfigured(f"DB_NAME debe ser exactamente {BASE_DESTINO}.")
    if host in {"db", "localhost", "127.0.0.1"} or host != HOST_DESTINO:
        raise ImproperlyConfigured(f"DB_HOST debe ser exactamente {HOST_DESTINO}; el origen queda prohibido.")
    if valores.get("SIPRES_LIMPIO_CONFIRM_ISOLATION") != CONFIRMACION_AISLAMIENTO:
        raise ImproperlyConfigured("Falta la confirmación explícita de aislamiento del laboratorio limpio.")
    secreto = str(valores["SECRET_KEY"])
    if len(secreto) < 50 or secreto.startswith("django-insecure-") or secreto == "clave-local-temporal-sipres":
        raise ImproperlyConfigured("SECRET_KEY no es adecuada para el laboratorio limpio.")
    hosts = [x.strip() for x in str(valores["ALLOWED_HOSTS"]).split(",") if x.strip()]
    if not hosts or "*" in hosts:
        raise ImproperlyConfigured("ALLOWED_HOSTS debe contener únicamente hosts explícitos.")
    return {"nombre": nombre, "host": host, "hosts": hosts}
