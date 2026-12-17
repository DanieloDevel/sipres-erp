"""Entorno restringido para los cuatro generadores DOCX de RRHH."""
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files import File
from docxtpl import DocxTemplate, InlineImage
from jinja2 import StrictUndefined, Undefined, TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment

from ..validators import validar_plantilla_docx, MAX_DOCUMENTO_LABORAL_BYTES


class EntornoDocumental(ImmutableSandboxedEnvironment):
    def is_safe_attribute(self, obj, attr, value):
        # Una imagen incrustada es un valor de presentación, no una API al DOCX.
        if isinstance(obj, InlineImage):
            return False
        return super().is_safe_attribute(obj, attr, value)

    def is_safe_callable(self, obj):
        if isinstance(obj, InlineImage):
            return False
        return super().is_safe_callable(obj)


def entorno_documental(*, variables_estrictas=False):
    return EntornoDocumental(
        undefined=StrictUndefined if variables_estrictas else Undefined,
        autoescape=True,
    )


def abrir_plantilla_segura(archivo):
    # Validar los mismos bytes que se procesarán, también para archivos legacy.
    try:
        with open(archivo.path, 'rb') as flujo:
            datos = flujo.read(MAX_DOCUMENTO_LABORAL_BYTES + 1)
    except OSError as error:
        raise ValidationError('No fue posible leer la plantilla documental.') from error
    memoria = BytesIO(datos)
    validar_plantilla_docx(File(memoria, name=archivo.name))
    memoria.seek(0)
    return DocxTemplate(memoria)


def renderizar_plantilla(documento, contexto, *, variables_estrictas=False):
    try:
        documento.render(contexto, jinja_env=entorno_documental(
            variables_estrictas=variables_estrictas), autoescape=True)
    except TemplateError as error:
        # No mostrar expresiones internas de la plantilla en la interfaz.
        raise ValidationError('La plantilla contiene variables o expresiones no permitidas o inválidas.') from error
