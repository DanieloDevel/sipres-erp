"""Guardas puras para la futura base curada del laboratorio."""
from django.core.exceptions import ImproperlyConfigured


BASE_DESTINO = "sipres_docker_curado"
HOST_DESTINO = "db_limpio"
CONFIRMACION = "SIPRES_DOCKER_CURADO_AISLADO"
PROTEGIDAS = {"db_sipres", "sipres_piloto", "sipres_gds_limpio", "sipres_docker", "sipres_docker_limpio"}


def validar_entorno_curado(valores):
    requeridas = ("SECRET_KEY", "ALLOWED_HOSTS", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")
    faltantes = [k for k in requeridas if not str(valores.get(k, "")).strip()]
    if faltantes:
        raise ImproperlyConfigured("Faltan variables obligatorias del laboratorio curado: " + ", ".join(faltantes))
    nombre = str(valores["DB_NAME"]).strip()
    host = str(valores["DB_HOST"]).strip()
    if nombre in PROTEGIDAS or nombre != BASE_DESTINO:
        raise ImproperlyConfigured(f"DB_NAME debe ser exactamente {BASE_DESTINO}.")
    if host != HOST_DESTINO:
        raise ImproperlyConfigured(f"DB_HOST debe ser exactamente {HOST_DESTINO}.")
    if valores.get("SIPRES_CURADO_CONFIRM_ISOLATION") != CONFIRMACION:
        raise ImproperlyConfigured("Falta la confirmacion explicita de aislamiento del laboratorio curado.")
    secreto = str(valores["SECRET_KEY"])
    if len(secreto) < 50 or secreto.startswith("django-insecure-"):
        raise ImproperlyConfigured("SECRET_KEY no es adecuada para el laboratorio curado.")
    hosts = [x.strip() for x in str(valores["ALLOWED_HOSTS"]).split(",") if x.strip()]
    if not hosts or "*" in hosts:
        raise ImproperlyConfigured("ALLOWED_HOSTS debe contener hosts explicitos.")
    return {"nombre": nombre, "host": host, "hosts": hosts}
