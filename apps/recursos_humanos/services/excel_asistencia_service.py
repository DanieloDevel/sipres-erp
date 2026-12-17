"""Lectura acotada del Excel biométrico, también al reprocesar un archivo guardado."""
from contextlib import contextmanager

from django.core.exceptions import ValidationError
from openpyxl import load_workbook

from ..validators import (validar_excel_asistencia, MAX_FILAS_ASISTENCIA,
                          MAX_COLUMNAS_ASISTENCIA, MAX_CELDA_ASISTENCIA)


@contextmanager
def abrir_hoja_asistencia(archivo):
    validar_excel_asistencia(archivo)
    libro = None
    try:
        try:
            libro = load_workbook(archivo, read_only=True, data_only=True, keep_links=False)
            hoja = libro.active
            if hoja is None or not hasattr(hoja, 'iter_rows'):
                raise ValidationError('El Excel no contiene una hoja de datos.')
            if ((hoja.max_row or 0) > MAX_FILAS_ASISTENCIA
                    or (hoja.max_column or 0) > MAX_COLUMNAS_ASISTENCIA):
                raise ValidationError('El Excel supera los límites de filas o columnas.')
            # No confiar solamente en las dimensiones declaradas por el archivo.
            hoja.reset_dimensions()
            for numero, fila in enumerate(hoja.iter_rows(values_only=True), 1):
                if numero > MAX_FILAS_ASISTENCIA or len(fila) > MAX_COLUMNAS_ASISTENCIA:
                    raise ValidationError('El Excel supera los límites de filas o columnas.')
                if any(isinstance(celda, str) and len(celda) > MAX_CELDA_ASISTENCIA for celda in fila):
                    raise ValidationError('El Excel contiene una celda demasiado extensa.')
        except ValidationError:
            raise
        except Exception as exc:
            # Solo se captura la fase de lectura del archivo, no las operaciones de BD.
            raise ValidationError('El Excel no se puede leer o está dañado.') from exc
        yield hoja
    finally:
        if libro is not None:
            libro.close()
        archivo.seek(0)
