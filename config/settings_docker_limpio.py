"""Settings cerrados para el clon aislado ``sipres_docker_limpio``."""
import os
from pathlib import Path

from .docker_limpio_guard import validar_entorno_limpio
from .settings import *  # noqa: F403


_entorno = validar_entorno_limpio(os.environ)

SECRET_KEY = os.environ["SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = _entorno["hosts"]
CSRF_TRUSTED_ORIGINS = [
    origen.strip() for origen in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if origen.strip()
]

DATABASES["default"].update({  # noqa: F405
    "NAME": _entorno["nombre"],
    "USER": os.environ["DB_USER"].strip(),
    "PASSWORD": os.environ["DB_PASSWORD"],
    "HOST": _entorno["host"],
    "PORT": os.getenv("DB_PORT", "3306"),
    "CONN_MAX_AGE": 0,
})

STATIC_URL = "/static/"
STATIC_ROOT = Path("/app/staticfiles")
MEDIA_URL = "/media/"
MEDIA_ROOT = Path("/app/media")

SESSION_COOKIE_NAME = "sipres_limpio_sessionid"
CSRF_COOKIE_NAME = "sipres_limpio_csrftoken"
DOCKER_LOCAL_HTTP = os.getenv("DOCKER_LOCAL_HTTP", "False") == "True"
SESSION_COOKIE_SECURE = not DOCKER_LOCAL_HTTP
CSRF_COOKIE_SECURE = not DOCKER_LOCAL_HTTP
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_SSL_REDIRECT = False

# El clon arranca sin salidas externas. Su activación requerirá otra revisión.
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
EMAIL_HOST = ""
EMAIL_HOST_USER = ""
EMAIL_HOST_PASSWORD = ""
DEFAULT_FROM_EMAIL = "SiPREs laboratorio limpio <no-reply@localhost>"
SITE_SURVEY_API_KEY = ""
GEMINI_API_KEY = ""
CENTRO_REPORTES_EXTERNAL_URL = ""
SIPRES_EXTERNAL_INTEGRATIONS_ENABLED = False
SIPRES_SCHEDULED_TASKS_ENABLED = False
SIPRES_ENVIRONMENT_ID = "sipres_docker_limpio"
