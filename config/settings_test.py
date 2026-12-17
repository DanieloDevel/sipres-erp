from .settings import *  # noqa: F403


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Los tests que ejercitan evidencias no deben escribir en el media real.
MEDIA_ROOT = "/tmp/sipres_test_media"

# Las pruebas de cotizaciones deben crear una serie conciliada y utilizar el
# servicio central, igual que el codigo de produccion.
COTIZACION_FOLIO_SERIE_CLAVE = ""

# Las pruebas de integraciones usan credenciales ficticias y servicios simulados.
SIPRES_EXTERNAL_INTEGRATIONS_ENABLED = True
