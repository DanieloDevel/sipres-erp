"""Configuración cerrada de la instalación principal de desarrollo local."""
import os
from pathlib import Path

from .docker_desarrollo_guard import validar_entorno_desarrollo
from .settings import *  # noqa: F403


_entorno = validar_entorno_desarrollo(os.environ)
SECRET_KEY = os.environ["SECRET_KEY"]
DEBUG = True
ALLOWED_HOSTS = _entorno["hosts"]
CSRF_TRUSTED_ORIGINS = ["http://localhost:8110", "http://127.0.0.1:8110"]
DATABASES["default"].update({  # noqa: F405
    "NAME": _entorno["nombre"], "USER": os.environ["DB_USER"].strip(),
    "PASSWORD": os.environ["DB_PASSWORD"], "HOST": _entorno["host"],
    "PORT": os.getenv("DB_PORT", "3306"), "CONN_MAX_AGE": 0,
})

STATIC_URL = "/static/"
STATIC_ROOT = Path("/app/staticfiles-desarrollo")
MEDIA_URL = "/media/"
MEDIA_ROOT = Path("/app/media-desarrollo")
SESSION_COOKIE_NAME = "sipres_desarrollo_sessionid"
CSRF_COOKIE_NAME = "sipres_desarrollo_csrftoken"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False

EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
SITE_SURVEY_API_KEY = ""
GEMINI_API_KEY = ""
CENTRO_REPORTES_EXTERNAL_URL = ""
SIPRES_EXTERNAL_INTEGRATIONS_ENABLED = False
SIPRES_SCHEDULED_TASKS_ENABLED = False
SIPRES_ENVIRONMENT_ID = "sipres_desarrollo_local"

# Serie inequívocamente ficticia, creada por preparar_desarrollo_local.
COTIZACION_FOLIO_MODO = "REGISTRO_CONCILIADO"
COTIZACION_FOLIO_SERIE_CLAVE = "DEV_XAL"
COTIZACION_FOLIO_PILOTO_RESERVADO = ""
COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS = False
