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

# Compatibilidad de fixtures existentes. Las pruebas especificas del piloto
# sobrescriben estos valores y comprueban el cierre seguro.
COTIZACION_FOLIO_MODO = "PRUEBAS_AUTOMATICO"
COTIZACION_FOLIO_PILOTO_RESERVADO = ""
COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS = True
