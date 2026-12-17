from io import BytesIO
from zipfile import ZipFile
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from docx import Document
from openpyxl import Workbook

from .forms import ImportacionAsistenciaForm, PlantillaDocumentoForm, PlantillaContratoNuevaForm
from .validators import validar_excel_asistencia
from .services.excel_asistencia_service import abrir_hoja_asistencia


def excel(filas=2, columna=1, texto='dato'):
    b = BytesIO()
    wb = Workbook()
    wb.active.cell(row=1, column=1, value='encabezado')
    wb.active.cell(row=filas, column=columna, value=texto)
    wb.save(b)
    wb.close()
    return SimpleUploadedFile('asistencia.xlsx', b.getvalue())


def word():
    b = BytesIO()
    doc = Document()
    doc.add_paragraph('Plantilla de prueba')
    doc.save(b)
    return SimpleUploadedFile('plantilla.docx', b.getvalue())


def paquete(parte, extra):
    b = BytesIO()
    with ZipFile(b, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr(parte, '<prueba/>')
        z.writestr(extra, 'x')
    return b.getvalue()


class SeguridadEntradasSEC07D02Tests(SimpleTestCase):
    def test_excel_valido_formulario(self):
        f = excel()
        form = ImportacionAsistenciaForm(data={}, files={'archivo': f})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(f.tell(), 0)

    def test_excel_legacy_y_archivo_falso(self):
        for nombre in ('biometrico.xls', 'biometrico.xlsx'):
            form = ImportacionAsistenciaForm(data={}, files={'archivo': SimpleUploadedFile(nombre, b'no Excel')})
            self.assertFalse(form.is_valid())
            self.assertIn('archivo', form.errors)

    def test_excel_limite_bytes(self):
        f = excel()
        f.size = 15 * 1024 * 1024 + 1
        with self.assertRaises(ValidationError):
            validar_excel_asistencia(f)

    def test_excel_macros_y_traversal(self):
        for nombre in ('xl/vbaProject.bin', '../fuera.xml'):
            f = SimpleUploadedFile('asistencia.xlsx', paquete('xl/workbook.xml', nombre))
            with self.assertRaises(ValidationError):
                validar_excel_asistencia(f)

    def test_hoja_valida_y_reposicionada(self):
        f = excel()
        with abrir_hoja_asistencia(f) as hoja:
            self.assertEqual(list(hoja.iter_rows(values_only=True)), [('encabezado',), ('dato',)])
        self.assertEqual(f.tell(), 0)

    def test_hoja_columnas_y_filas_limitadas(self):
        for f in (excel(filas=5), excel(columna=4)):
            with patch('apps.recursos_humanos.services.excel_asistencia_service.MAX_FILAS_ASISTENCIA', 4), patch('apps.recursos_humanos.services.excel_asistencia_service.MAX_COLUMNAS_ASISTENCIA', 3):
                with self.assertRaises(ValidationError), abrir_hoja_asistencia(f):
                    self.fail('No debe entregar la hoja')

    def test_celda_extensa(self):
        with patch('apps.recursos_humanos.services.excel_asistencia_service.MAX_CELDA_ASISTENCIA', 10):
            with self.assertRaises(ValidationError), abrir_hoja_asistencia(excel(texto='x' * 11)):
                self.fail('No debe entregar la hoja')

    def test_excel_xml_invalido(self):
        f = SimpleUploadedFile('asistencia.xlsx', paquete('xl/workbook.xml', 'extra.xml'))
        with self.assertRaises(ValidationError), abrir_hoja_asistencia(f):
            self.fail('No debe entregar la hoja')

    def test_plantillas_validas_no_alteradas(self):
        for clase in (PlantillaDocumentoForm, PlantillaContratoNuevaForm):
            f = word()
            original = f.read()
            f.seek(0)
            form = clase()
            form.cleaned_data = {'archivo': f}
            self.assertIs(form.clean_archivo(), f)
            self.assertEqual(f.tell(), 0)
            self.assertEqual(f.read(), original)

    def test_plantillas_falsas_y_macros(self):
        for clase in (PlantillaDocumentoForm, PlantillaContratoNuevaForm):
            for f in (SimpleUploadedFile('plantilla.docx', b'falso'), SimpleUploadedFile('plantilla.docx', paquete('word/document.xml', 'word/vbaProject.bin'))):
                form = clase()
                form.cleaned_data = {'archivo': f}
                with self.assertRaises(ValidationError):
                    form.clean_archivo()

    def test_edicion_sin_reemplazar_plantilla(self):
        for clase in (PlantillaDocumentoForm, PlantillaContratoNuevaForm):
            form = clase()
            anterior = form.instance.archivo
            form.cleaned_data = {'archivo': anterior}
            self.assertIs(form.clean_archivo(), anterior)
