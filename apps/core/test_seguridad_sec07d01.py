"""SEC-07D-01: límites binarios y de expansión, sin acceso a BD."""
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image
from apps.core.validadores_archivos import validar_archivo_privado, validar_paquete_ooxml
from apps.recursos_humanos.validators import validar_documento_laboral
from apps.licitaciones.views_documentos import validar_documento
from apps.licitaciones.views_documentos_lote import req_rows
from apps.licitaciones.mercado_masivo import leer


def paquete(nombre="prueba.docx", parte="word/document.xml", extras=()):
    b = BytesIO()
    with ZipFile(b, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(parte, "<document/>")
        for ruta, datos in extras:
            z.writestr(ruta, datos)
    return SimpleUploadedFile(nombre, b.getvalue())


def foto():
    b = BytesIO()
    Image.new("RGB", (4, 4)).save(b, "PNG")
    return SimpleUploadedFile("foto.png", b.getvalue())


class SeguridadArchivosSEC07D01Tests(SimpleTestCase):
    def test_paquete_valido_y_posicion_restaurada(self):
        f = paquete()
        self.assertIs(validar_paquete_ooxml(f, "word/document.xml"), f)
        self.assertEqual(f.tell(), 0)
        self.assertIs(validar_documento_laboral(f), f)
        self.assertIs(validar_documento(f), f)

    def test_xlsx_y_pptx_con_estructura(self):
        for nombre, parte in (("prueba.xlsx", "xl/workbook.xml"), ("prueba.pptx", "ppt/presentation.xml")):
            f = paquete(nombre, parte)
            self.assertIs(validar_documento(f), f)

    def test_limite_entradas(self):
        f = paquete(extras=[("extra.xml", "x")])
        with self.assertRaises(ValidationError):
            validar_paquete_ooxml(f, "word/document.xml", max_entradas=2)
        self.assertEqual(f.tell(), 0)

    def test_limite_expansion(self):
        f = paquete(extras=[("grande.xml", "x" * 10000)])
        with self.assertRaises(ValidationError):
            validar_paquete_ooxml(f, "word/document.xml", max_descomprimido=1000)
        self.assertEqual(f.tell(), 0)

    def test_rutas_inseguras_y_duplicados_normalizados(self):
        for nombre in ("../fuera.xml", "/absoluto.xml", "C:/archivo.xml", "WORD/DOCUMENT.XML", "a\\b.xml"):
            with self.subTest(nombre=nombre), self.assertRaises(ValidationError):
                validar_documento(paquete(extras=[(nombre, "x")]))

    def test_macros_rechazadas_en_ambos_modulos(self):
        for validador in (validar_documento, validar_documento_laboral):
            with self.assertRaises(ValidationError):
                validador(paquete(extras=[("word/vbaProject.bin", "x")]))

    def test_parte_requerida_y_zip_corrupto(self):
        for f in (paquete(parte="xl/workbook.xml"), SimpleUploadedFile("prueba.docx", b"no zip")):
            with self.assertRaises(ValidationError):
                validar_documento_laboral(f)

    def test_imagen_dimensiones_en_ambos_validadores(self):
        with patch("apps.core.validadores_archivos.MAX_PIXELES_IMAGEN", 15):
            for validador in (validar_archivo_privado, validar_documento_laboral):
                f = foto()
                with self.assertRaises(ValidationError):
                    validador(f)
                self.assertEqual(f.tell(), 0)
        self.assertIsNotNone(validar_archivo_privado(foto()))

    def test_error_bomba_imagen_controlado(self):
        for modulo, validador in (("apps.core.validadores_archivos", validar_archivo_privado),
                                  ("apps.recursos_humanos.validators", validar_documento_laboral)):
            with patch(modulo + ".Image.open", side_effect=Image.DecompressionBombError("prueba")):
                with self.assertRaises(ValidationError):
                    validador(foto())

    def test_importacion_requisitos_rechaza_macros(self):
        f = paquete("prueba.xlsx", "xl/workbook.xml", [("xl/vbaProject.bin", "x")])
        with self.assertRaisesMessage(ValidationError, "macros"):
            req_rows(f, "", None)

    def test_importacion_mercado_rechaza_macros(self):
        f = paquete("prueba.xlsx", "xl/workbook.xml", [("xl/vbaProject.bin", "x")])
        with self.assertRaisesMessage(ValidationError, "macros"):
            leer({"archivo": f, "cabecera": 1})

    def test_mensaje_limite_real_configurado(self):
        with self.assertRaisesMessage(ValidationError, "1 MB"):
            validar_archivo_privado(SimpleUploadedFile("foto.png", b"x" * (1024*1024+1)), max_bytes=1024*1024)
