import zipfile
from pathlib import Path

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError
from apps.core.validadores_archivos import validar_dimensiones_imagen, validar_paquete_ooxml


MAX_DOCUMENTO_LABORAL_BYTES = 15 * 1024 * 1024
EXTENSIONES_DOCUMENTO_LABORAL = {'.pdf', '.doc', '.docx', '.jpg', '.jpeg', '.png'}


def _restaurar_archivo(archivo):
    try:
        archivo.seek(0)
    except (AttributeError, OSError):
        pass


def validar_documento_laboral(archivo):
    """Valida tamaño, extensión y contenido real de documentos laborales."""
    if not archivo:
        raise ValidationError('Selecciona un archivo.')
    if archivo.size <= 0:
        raise ValidationError('El archivo está vacío.')
    if archivo.size > MAX_DOCUMENTO_LABORAL_BYTES:
        raise ValidationError('El archivo no puede exceder 15 MB.')

    extension = Path(archivo.name).suffix.lower()
    if extension not in EXTENSIONES_DOCUMENTO_LABORAL:
        raise ValidationError('Formato no permitido. Usa PDF, Word, JPG o PNG.')

    try:
        _restaurar_archivo(archivo)
        encabezado = archivo.read(16)
        _restaurar_archivo(archivo)

        if extension == '.pdf':
            valido = encabezado.startswith(b'%PDF-')
        elif extension == '.doc':
            valido = encabezado.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')
        elif extension == '.docx':
            validar_paquete_ooxml(archivo, 'word/document.xml',
                                 max_descomprimido=128 * 1024 * 1024)
            valido = True
        else:
            formatos_esperados = {
                '.jpg': {'JPEG'},
                '.jpeg': {'JPEG'},
                '.png': {'PNG'},
            }
            with Image.open(archivo) as imagen:
                validar_dimensiones_imagen(imagen)
                formato = imagen.format
                imagen.verify()
            valido = formato in formatos_esperados[extension]
    except (OSError, ValueError, zipfile.BadZipFile, UnidentifiedImageError, Image.DecompressionBombError):
        valido = False
    finally:
        _restaurar_archivo(archivo)

    if not valido:
        raise ValidationError(
            'El contenido del archivo no corresponde con su extensión o está dañado.'
        )
    return archivo


MAX_FILAS_ASISTENCIA = 20_000
MAX_COLUMNAS_ASISTENCIA = 64
MAX_CELDA_ASISTENCIA = 8192


def validar_plantilla_docx(archivo):
    if Path(getattr(archivo, 'name', '')).suffix.lower() != '.docx':
        raise ValidationError('Solo se permiten plantillas en formato .docx.')
    return validar_documento_laboral(archivo)


def validar_excel_asistencia(archivo):
    if not archivo or Path(getattr(archivo, 'name', '')).suffix.lower() != '.xlsx':
        raise ValidationError('Selecciona un archivo Excel .xlsx. Convierte los .xls antes de importarlos.')
    if not 0 < archivo.size <= 15 * 1024 * 1024:
        raise ValidationError('El Excel debe contener datos y no superar 15 MB.')
    return validar_paquete_ooxml(archivo, 'xl/workbook.xml', max_entradas=1024,
                                 max_descomprimido=64 * 1024 * 1024)
