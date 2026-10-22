"""Settings cerrados para la futura base ``sipres_docker_curado``."""
import os
from pathlib import Path

from .docker_curado_guard import validar_entorno_curado
from .settings import *  # noqa: F403


_entorno = validar_entorno_curado(os.environ)
SECRET_KEY = os.environ["SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = _entorno["hosts"]
CSRF_TRUSTED_ORIGINS = [
    x.strip()
    for x in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if x.strip()
]

CSRF_TRUSTED_ORIGINS += [
    "http://localhost:8100",
    "http://127.0.0.1:8100",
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
STATIC_ROOT = Path("/app/staticfiles-curado")
MEDIA_URL = "/media/"
MEDIA_ROOT = Path("/app/media-curado")
SESSION_COOKIE_NAME = "sipres_curado_sessionid"
CSRF_COOKIE_NAME = "sipres_curado_csrftoken"
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
SITE_SURVEY_API_KEY = ""
GEMINI_API_KEY = ""
CENTRO_REPORTES_EXTERNAL_URL = ""
SIPRES_EXTERNAL_INTEGRATIONS_ENABLED = False
SIPRES_SCHEDULED_TASKS_ENABLED = False
SIPRES_ENVIRONMENT_ID = "sipres_docker_curado"
