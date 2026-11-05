"""Guardas puras para la instalación principal de desarrollo local."""
from django.core.exceptions import ImproperlyConfigured


BASE_DESARROLLO = "sipres_desarrollo_local"
HOST_DESARROLLO = "db_desarrollo"
CONFIRMACION = "SIPRES_DESARROLLO_LOCAL_AISLADO"
BASES_PROTEGIDAS = {
    "db_sipres", "sipres_piloto", "sipres_gds_limpio",
    "sipres_docker", "sipres_docker_limpio", "sipres_docker_curado",
    "sipres_compras_dev", "sipres_folios_ui_sandbox",
}


def validar_entorno_desarrollo(valores):
    requeridas = (
        "SECRET_KEY", "ALLOWED_HOSTS", "DB_NAME", "DB_USER", "DB_PASSWORD",
        "DB_HOST", "DB_PORT", "SIPRES_DESARROLLO_CONFIRM_ISOLATION",
    )
    faltantes = [campo for campo in requeridas if not str(valores.get(campo, "")).strip()]
    if faltantes:
        raise ImproperlyConfigured(
            "Faltan variables del desarrollo local: " + ", ".join(faltantes)
        )
    nombre = str(valores["DB_NAME"]).strip()
    host = str(valores["DB_HOST"]).strip()
    if nombre in BASES_PROTEGIDAS or nombre != BASE_DESARROLLO:
        raise ImproperlyConfigured(f"DB_NAME debe ser exactamente {BASE_DESARROLLO}.")
    if host != HOST_DESARROLLO:
        raise ImproperlyConfigured(f"DB_HOST debe ser exactamente {HOST_DESARROLLO}.")
    if str(valores["DB_PORT"]).strip() != "3306":
        raise ImproperlyConfigured("DB_PORT debe ser 3306 en la red interna de desarrollo.")
    if valores["SIPRES_DESARROLLO_CONFIRM_ISOLATION"] != CONFIRMACION:
        raise ImproperlyConfigured("Falta la confirmación de aislamiento del desarrollo local.")
    secreto = str(valores["SECRET_KEY"])
    if len(secreto) < 50 or secreto.startswith("django-insecure-"):
        raise ImproperlyConfigured("SECRET_KEY no es adecuada para el desarrollo local.")
    hosts = [x.strip() for x in str(valores["ALLOWED_HOSTS"]).split(",") if x.strip()]
    if not hosts or "*" in hosts:
        raise ImproperlyConfigured("ALLOWED_HOSTS debe contener hosts explícitos.")
    return {"nombre": nombre, "host": host, "hosts": hosts}
