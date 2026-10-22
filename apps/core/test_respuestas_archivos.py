from io import BytesIO

from django.test import SimpleTestCase

from apps.core.respuestas_archivos import respuesta_archivo_privado


class RespuestaArchivoPrivadoTests(SimpleTestCase):
    def test_descarga_privada_infiere_tipo_y_sanea_nombre(self):
        respuesta = respuesta_archivo_privado(
            BytesIO(b"contenido"),
            nombre="../documento.pdf",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn("attachment", respuesta["Content-Disposition"])
        self.assertIn("documento.pdf", respuesta["Content-Disposition"])
        self.assertNotIn("..", respuesta["Content-Disposition"])
        self.assertEqual(respuesta["Cache-Control"], "private, no-store")
        self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")

    def test_documento_inline_conserva_cabeceras_privadas(self):
        respuesta = respuesta_archivo_privado(
            BytesIO(b"%PDF-1.4"),
            nombre="reglamento.pdf",
            content_type="application/pdf",
            inline=True,
        )

        self.assertIn("inline", respuesta["Content-Disposition"])
        self.assertEqual(respuesta["Cache-Control"], "private, no-store")
        self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
