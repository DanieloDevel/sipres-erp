"""Preparación privada de credenciales iniciales; nunca registra secretos."""

import os
import re
import secrets
import unicodedata
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from apps.core.weasyprint_recursos import crear_url_fetcher_estaticos


_SEGMENTO = re.compile(r"[^a-z0-9]+")


def segmento_username(valor):
    valor = unicodedata.normalize("NFKD", valor or "")
    valor = "".join(c for c in valor if not unicodedata.combining(c)).casefold()
    return _SEGMENTO.sub("", valor)


def candidatos_username(trabajador):
    nombres = [segmento_username(x) for x in (trabajador.nombre or "").split()]
    nombres = [x for x in nombres if x]
    apellido = segmento_username(trabajador.apellido_paterno)
    if not nombres or not apellido:
        raise ValidationError("La identidad no permite proponer un username.")
    candidatos = [f"{nombres[0]}.{apellido}"]
    candidatos.extend(f"{nombres[0]}.{extra}.{apellido}" for extra in nombres[1:])
    return candidatos


def proponer_usernames(trabajadores, usernames_ocupados=()):
    usados = {u.casefold() for u in usernames_ocupados}
    propuestas = {}
    for trabajador in sorted(trabajadores, key=lambda t: t.pk):
        candidatos = candidatos_username(trabajador)
        elegido = next((c for c in candidatos if c.casefold() not in usados), None)
        if elegido is None:
            base = candidatos[-1]
            sufijo = 2
            while f"{base}{sufijo}".casefold() in usados:
                sufijo += 1
            elegido = f"{base}{sufijo}"
        usados.add(elegido.casefold())
        propuestas[trabajador.pk] = elegido
    return propuestas


def directorio_fichas_privado(ruta=None):
    valor = ruta or getattr(settings, "SIPRES_CREDENTIAL_PRIVATE_DIR", "")
    if not valor:
        raise ImproperlyConfigured("Configura SIPRES_CREDENTIAL_PRIVATE_DIR fuera del repositorio.")
    ruta = Path(valor).expanduser()
    ruta = ruta.resolve()
    prohibidas = [Path(settings.BASE_DIR).resolve()]
    for nombre in ("MEDIA_ROOT", "STATIC_ROOT"):
        valor = getattr(settings, nombre, None)
        if valor:
            prohibidas.append(Path(valor).resolve())
    if any(ruta == p or p in ruta.parents or ruta.is_relative_to(p) for p in prohibidas):
        raise ImproperlyConfigured("El directorio de fichas debe ser privado y externo al proyecto, media y static.")
    ruta.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(ruta, 0o700)
    return ruta


def generar_ficha_pdf(*, trabajador, username, password_temporal, folio,
                       acceso_url, destino):
    if not acceso_url or not acceso_url.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        raise ValidationError("Configura una dirección oficial de acceso válida.")
    destino = Path(destino)
    html = render_to_string("sistema/credenciales/ficha_primer_acceso.html", {
        "trabajador": trabajador, "username": username,
        "password_temporal": password_temporal, "folio": folio,
        "acceso_url": acceso_url, "generada_en": timezone.localtime(),
    })
    temporal = destino.with_suffix(".tmp")
    try:
        HTML(
            string=html, base_url=acceso_url,
            url_fetcher=crear_url_fetcher_estaticos(base_url=acceso_url),
        ).write_pdf(str(temporal))
        os.chmod(temporal, 0o600)
        temporal.replace(destino)
        os.chmod(destino, 0o600)
    except Exception:
        temporal.unlink(missing_ok=True)
        destino.unlink(missing_ok=True)
        raise
    return destino


def nuevo_folio():
    return f"CRED-{timezone.localdate():%Y%m%d}-{secrets.token_hex(5).upper()}"
