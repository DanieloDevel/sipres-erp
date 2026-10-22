"""Respuestas uniformes para documentos privados entregados por Django."""

import mimetypes
from pathlib import PurePath

from django.http import FileResponse


def respuesta_archivo_privado(
    archivo,
    *,
    nombre=None,
    filename=None,
    content_type=None,
    inline=False,
    as_attachment=None,
):
    """Construye una descarga privada sin alterar autorización ni persistencia."""
    if as_attachment is not None:
        inline = not as_attachment
    nombre_archivo = nombre or filename or getattr(archivo, "name", "documento")
    nombre_seguro = PurePath(str(nombre_archivo)).name or "documento"
    tipo = content_type or mimetypes.guess_type(nombre_seguro)[0]
    respuesta = FileResponse(
        archivo,
        content_type=tipo or "application/octet-stream",
        as_attachment=not inline,
        filename=nombre_seguro,
    )
    respuesta["Cache-Control"] = "private, no-store"
    respuesta["X-Content-Type-Options"] = "nosniff"
    return respuesta
