from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from docx import Document
from docx.shared import Cm
from docxtpl import DocxTemplate, InlineImage
from PIL import Image
from jinja2.exceptions import SecurityError

from .services.plantillas_seguras_service import (
    abrir_plantilla_segura, entorno_documental, renderizar_plantilla,
)


def plantilla(texto, encabezado=None):
    doc = Document()
    doc.add_paragraph(texto)
    if encabezado:
        doc.sections[0].header.paragraphs[0].text = encabezado
    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


def resultado(doc):
    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return Document(buf)


class SeguridadPlantillasSEC07D03Tests(SimpleTestCase):
    def test_variables_condicionales_y_ciclos(self):
        doc = DocxTemplate(plantilla('{% if activo %}{% for fila in filas %}{{ loop.index }}:{{ fila.nombre }};{% endfor %}{% endif %}'))
        renderizar_plantilla(doc, {'activo': True, 'filas': [{'nombre': 'UNO'}, {'nombre': 'DOS'}]})
        self.assertEqual(resultado(doc).paragraphs[0].text, '1:UNO;2:DOS;')

    def test_escape_xml_y_encabezado(self):
        doc = DocxTemplate(plantilla('{{ nombre }}', '{{ nombre }}'))
        renderizar_plantilla(doc, {'nombre': 'A & B < C'})
        salida = resultado(doc)
        self.assertEqual(salida.paragraphs[0].text, 'A & B < C')
        self.assertEqual(salida.sections[0].header.paragraphs[0].text, 'A & B < C')

    def test_legacy_variable_ausente(self):
        doc = DocxTemplate(plantilla('Inicio {{ faltante }} fin'))
        renderizar_plantilla(doc, {})
        self.assertEqual(resultado(doc).paragraphs[0].text, 'Inicio  fin')

    def test_estricto_variable_ausente(self):
        doc = DocxTemplate(plantilla('{{ faltante }}'))
        with self.assertRaises(ValidationError):
            renderizar_plantilla(doc, {}, variables_estrictas=True)

    def test_atributo_privado_bloqueado(self):
        env = entorno_documental()
        with self.assertRaises(SecurityError):
            env.from_string('{{ dato.__class__.__name__ }}').render(dato='texto')
        doc = DocxTemplate(plantilla('{{ dato.__class__.__name__ }}'))
        with self.assertRaises(ValidationError):
            renderizar_plantilla(doc, {'dato': 'texto'})

    def test_mutacion_de_contexto_bloqueada(self):
        filas = ['uno']
        with self.assertRaises(SecurityError):
            entorno_documental().from_string('{{ filas.append("dos") }}').render(filas=filas)
        self.assertEqual(filas, ['uno'])

    def test_imagen_incrustada_sin_exponer_objeto(self):
        doc = DocxTemplate(plantilla('{{ imagen }}'))
        imagen = BytesIO()
        Image.new('RGB', (20, 20), 'white').save(imagen, format='PNG')
        imagen.seek(0)
        inline = InlineImage(doc, imagen, width=Cm(1))
        env = entorno_documental()
        self.assertFalse(env.is_safe_attribute(inline, 'tpl', inline.tpl))
        with self.assertRaises(SecurityError):
            env.from_string('{{ imagen.tpl.render({}) }}').render(imagen=inline)
        renderizar_plantilla(doc, {'imagen': inline})
        self.assertEqual(len(resultado(doc).inline_shapes), 1)

    def test_plantilla_guardada_se_valida_antes_de_renderizar(self):
        with TemporaryDirectory() as tmp:
            ruta = Path(tmp) / 'prueba.docx'
            ruta.write_bytes(b'no es word')
            archivo = SimpleNamespace(path=str(ruta), name='prueba.docx')
            with self.assertRaises(ValidationError):
                abrir_plantilla_segura(archivo)
            ruta.write_bytes(plantilla('{{ valor }}').getvalue())
            doc = abrir_plantilla_segura(archivo)
            renderizar_plantilla(doc, {'valor': 'correcto'})
            self.assertEqual(resultado(doc).paragraphs[0].text, 'correcto')
