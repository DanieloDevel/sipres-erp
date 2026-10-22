"""Validadores binarios reutilizables para archivos privados de SiPREs."""

from pathlib import Path

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


MAX_ARCHIVO_PRIVADO_BYTES = 15 * 1024 * 1024
FORMATOS_IMAGEN = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}


def _reposicionar(archivo):
    try:
        archivo.seek(0)
    except (AttributeError, OSError):
        pass


def validar_archivo_privado(
    archivo,
    *,
    permitir_pdf=False,
    requerido=False,
    max_bytes=MAX_ARCHIVO_PRIVADO_BYTES,
):
    """Valida tamaño, extensión y contenido real de imágenes/PDF privados."""
    if not archivo:
        if requerido:
            raise ValidationError("Selecciona un archivo.")
        return archivo

    tamano = getattr(archivo, "size", 0)
    if tamano <= 0:
        raise ValidationError("El archivo está vacío.")
    if tamano > max_bytes:
        raise ValidationError("El archivo no puede superar 15 MB.")

    extension = Path(getattr(archivo, "name", "")).suffix.lower()
    permitidas = set(FORMATOS_IMAGEN)
    if permitir_pdf:
        permitidas.add(".pdf")
    if extension not in permitidas:
        formatos = "JPG, PNG o WEBP"
        if permitir_pdf:
            formatos += ", o PDF"
        raise ValidationError(f"Formato no permitido. Usa {formatos}.")

    try:
        _reposicionar(archivo)
        if extension == ".pdf":
            if archivo.read(5) != b"%PDF-":
                raise ValidationError(
                    "El contenido del archivo no corresponde a un PDF válido."
                )
            archivo.seek(max(0, tamano - 4096))
            if b"%%EOF" not in archivo.read(4096):
                raise ValidationError("El archivo PDF está incompleto o dañado.")
        else:
            with Image.open(archivo) as imagen:
                formato = imagen.format
                imagen.verify()
            if formato != FORMATOS_IMAGEN[extension]:
                raise ValidationError(
                    "El contenido de la imagen no corresponde con su extensión."
                )
    except ValidationError:
        raise
    except (OSError, ValueError, UnidentifiedImageError) as error:
        raise ValidationError("El archivo no es una imagen válida o está dañado.") from error
    finally:
        _reposicionar(archivo)

    return archivo
