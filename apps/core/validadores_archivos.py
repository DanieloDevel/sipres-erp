"""Validadores binarios reutilizables para archivos privados de SiPREs."""

from pathlib import Path, PurePosixPath
from zipfile import ZipFile, BadZipFile, LargeZipFile
import zlib

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


MAX_ARCHIVO_PRIVADO_BYTES = 15 * 1024 * 1024
MAX_PIXELES_IMAGEN = 40_000_000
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


def validar_dimensiones_imagen(imagen):
    ancho, alto = imagen.size
    if ancho <= 0 or alto <= 0 or ancho * alto > MAX_PIXELES_IMAGEN:
        raise ValidationError("La imagen supera el límite de 40 megapíxeles.")


def validar_paquete_ooxml(archivo, parte_requerida, *, max_entradas=4096,
                          max_descomprimido=256 * 1024 * 1024):
    """Verifica estructura y expansión limitada, sin extraer archivos al disco."""
    try:
        archivo.seek(0)
        with ZipFile(archivo) as paquete:
            entradas = paquete.infolist()
            if len(entradas) > max_entradas or sum(e.file_size for e in entradas) > max_descomprimido:
                raise ValidationError("El documento supera los límites de expansión permitidos.")
            nombres = set()
            total = 0
            for entrada in entradas:
                nombre = entrada.filename
                ruta = PurePosixPath(nombre)
                clave = nombre.casefold()
                if (not nombre or ruta.is_absolute() or ".." in ruta.parts
                        or "\\" in nombre or ":" in nombre or clave in nombres
                        or entrada.flag_bits & 1):
                    raise ValidationError("El documento contiene entradas no permitidas, duplicadas o cifradas.")
                nombres.add(clave)
                if "vbaproject" in clave:
                    raise ValidationError("No se permiten documentos con macros VBA.")
                with paquete.open(entrada) as flujo:
                    while bloque := flujo.read(65536):
                        total += len(bloque)
                        if total > max_descomprimido:
                            raise ValidationError("El documento supera los límites de expansión permitidos.")
            if not {"[Content_Types].xml", parte_requerida}.issubset(paquete.namelist()):
                raise ValidationError("El documento no corresponde al formato seleccionado.")
    except (BadZipFile, LargeZipFile, OSError, ValueError, RuntimeError,
            NotImplementedError, EOFError, zlib.error) as error:
        raise ValidationError("El documento no corresponde al formato seleccionado o está dañado.") from error
    finally:
        _reposicionar(archivo)
    return archivo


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
        raise ValidationError(f"El archivo no puede superar {max_bytes / (1024 * 1024):g} MB.")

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
                validar_dimensiones_imagen(imagen)
                formato = imagen.format
                imagen.verify()
            if formato != FORMATOS_IMAGEN[extension]:
                raise ValidationError(
                    "El contenido de la imagen no corresponde con su extensión."
                )
    except ValidationError:
        raise
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValidationError("El archivo no es una imagen válida o está dañado.") from error
    finally:
        _reposicionar(archivo)

    return archivo
