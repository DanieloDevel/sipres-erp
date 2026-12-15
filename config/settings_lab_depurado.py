"""Settings exclusivos del lab local 8151: no usar para ningún otro SiPREs."""
import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from .settings import *  # noqa: F401,F403

_EXPECTED = {
    "SIPRES_LAB_ISOLATION_CONFIRM": "LAB_DEPURADO_20261119_SOLO_NUEVA_BD",
    "DB_NAME": "sipres_pruebas_limpio",
    "DB_USER": "sipres_lab_depurado",
    "DB_HOST": "db_lab",
    "DB_PORT": "3306",
}
for _key, _value in _EXPECTED.items():
    if os.environ.get(_key) != _value:
        raise ImproperlyConfigured(f"Configuración del laboratorio incorrecta: {_key}.")
if not os.environ.get("DB_PASSWORD") or not os.environ.get("SECRET_KEY"):
    raise ImproperlyConfigured("Faltan credenciales nuevas para el laboratorio.")
if os.environ["SECRET_KEY"] == "clave-local-temporal-sipres":
    raise ImproperlyConfigured("SECRET_KEY temporal no permitida.")

SECRET_KEY = os.environ["SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = ["http://localhost:8151", "http://127.0.0.1:8151"]
DATABASES["default"].update({
    "NAME": _EXPECTED["DB_NAME"], "USER": _EXPECTED["DB_USER"],
    "PASSWORD": os.environ["DB_PASSWORD"], "HOST": _EXPECTED["DB_HOST"],
    "PORT": _EXPECTED["DB_PORT"], "CONN_MAX_AGE": 0,
})
STATIC_URL = "/static/"
STATIC_ROOT = Path("/app/staticfiles-curado")
MEDIA_URL = "/media/"
MEDIA_ROOT = Path("/app/media-curado")
SESSION_COOKIE_NAME = "sipreslab8151_sessionid"
CSRF_COOKIE_NAME = "sipreslab8151_csrftoken"
SESSION_COOKIE_SECURE = False  # HTTP loopback exclusivamente
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_SSL_REDIRECT = False
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
SITE_SURVEY_API_KEY = ""
GEMINI_API_KEY = ""
CENTRO_REPORTES_EXTERNAL_URL = ""
SIPRES_EXTERNAL_INTEGRATIONS_ENABLED = False
SIPRES_SCHEDULED_TASKS_ENABLED = False
SIPRES_ENVIRONMENT_ID = "sipres_lab_depurado_8151"
