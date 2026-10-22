from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from .validadores_archivos import MAX_ARCHIVO_PRIVADO_BYTES, validar_archivo_privado


def imagen(nombre, formato, content_type):
    salida = BytesIO()
    Image.new("RGB", (2, 2), color="white").save(salida, format=formato)
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type=content_type)


class ValidadoresArchivosPrivadosTests(SimpleTestCase):
    def test_acepta_jpeg_png_y_webp_reales_sin_confiar_en_mime(self):
        for nombre, formato, mime in (
            ("foto.jpg", "JPEG", "application/octet-stream"),
            ("foto.png", "PNG", "image/jpeg"),
            ("foto.webp", "WEBP", "text/plain"),
        ):
            with self.subTest(nombre=nombre):
                archivo = imagen(nombre, formato, mime)
                self.assertIs(validar_archivo_privado(archivo), archivo)

    def test_rechaza_svg_html_y_contenido_renombrado(self):
        casos = (
            SimpleUploadedFile("ataque.svg", b"<svg><script>alert(1)</script></svg>", content_type="image/png"),
            SimpleUploadedFile("pagina.html", b"<html></html>", content_type="image/png"),
            SimpleUploadedFile("falsa.jpg", b"<html></html>", content_type="image/jpeg"),
        )
        for archivo in casos:
            with self.subTest(nombre=archivo.name), self.assertRaises(ValidationError):
                validar_archivo_privado(archivo)

    def test_rechaza_extension_que_no_coincide_con_imagen_real(self):
        archivo = imagen("foto.jpg", "PNG", "image/jpeg")
        with self.assertRaises(ValidationError):
            validar_archivo_privado(archivo)

    def test_pdf_requiere_firma_y_marca_final(self):
        valido = SimpleUploadedFile(
            "documento.pdf", b"%PDF-1.4\n1 0 obj\nendobj\n%%EOF\n",
            content_type="text/plain",
        )
        self.assertIs(validar_archivo_privado(valido, permitir_pdf=True), valido)
        for contenido in (b"esto no es pdf", b"%PDF-1.4\nincompleto"):
            with self.assertRaises(ValidationError):
                validar_archivo_privado(
                    SimpleUploadedFile("falso.pdf", contenido, content_type="application/pdf"),
                    permitir_pdf=True,
                )

    def test_rechaza_archivo_vacio_y_exceso_de_tamano(self):
        with self.assertRaises(ValidationError):
            validar_archivo_privado(SimpleUploadedFile("vacio.jpg", b""))
        grande = SimpleUploadedFile(
            "grande.jpg", b"x" * (MAX_ARCHIVO_PRIVADO_BYTES + 1),
            content_type="image/jpeg",
        )
        with self.assertRaises(ValidationError):
            validar_archivo_privado(grande)
