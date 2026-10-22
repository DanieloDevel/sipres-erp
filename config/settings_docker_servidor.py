"""Configuración cerrada para el despliegue remoto del laboratorio curado."""
import os
from pathlib import Path

from .settings_docker_curado import *  # noqa: F403


# ``settings_docker_curado`` ya valida nombre, usuario, secreto, hosts y el
# alias privado ``db_limpio`` antes de llegar a este punto.
DEBUG = False
STATIC_ROOT = Path("/app/staticfiles-servidor")
MEDIA_ROOT = Path("/app/media-servidor")
SESSION_COOKIE_NAME = "sipres_servidor_sessionid"
CSRF_COOKIE_NAME = "sipres_servidor_csrftoken"

# Durante la primera etapa Nginx solo escucha en loopback y se accede por un
# túnel SSH HTTP. Al incorporar TLS, cambiar la variable a False y configurar
# X-Forwarded-Proto=https en el proxy frontal.
SIPRES_SERVER_LOCAL_HTTP = os.getenv("SIPRES_SERVER_LOCAL_HTTP", "False").lower() == "true"
SESSION_COOKIE_SECURE = not SIPRES_SERVER_LOCAL_HTTP
CSRF_COOKIE_SECURE = not SIPRES_SERVER_LOCAL_HTTP
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_SSL_REDIRECT = False

EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
SITE_SURVEY_API_KEY = ""
GEMINI_API_KEY = ""
CENTRO_REPORTES_EXTERNAL_URL = ""
SIPRES_EXTERNAL_INTEGRATIONS_ENABLED = False
SIPRES_SCHEDULED_TASKS_ENABLED = False
SIPRES_ENVIRONMENT_ID = "sipres_servidor_curado"
