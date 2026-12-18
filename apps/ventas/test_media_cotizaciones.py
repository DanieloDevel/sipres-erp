from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
import shutil
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.ventas.models import Cliente, Cotizacion, CotizacionDetalle, ExpedienteServicio


PNG_MINIMO = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDAT\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff"
    b"\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


class MediaCotizacionesProtegidaTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="sipres-media-test-")
        self.settings_override = override_settings(MEDIA_ROOT=self.media_root)
        self.settings_override.enable()

        usuario_model = get_user_model()
        self.admin = usuario_model.objects.create_superuser(
            username="media-admin",
            email="media-admin@test.local",
            password="prueba",
        )
        self.sin_permiso = usuario_model.objects.create_user(
            username="media-sin-permiso",
            password="prueba",
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente media")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de imagen protegida",
            cotizador_responsable=self.admin,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cliente,
            expediente=expediente,
            asunto="Imagen protegida",
        )
        self.detalle = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            descripcion="Concepto manual",
            nombre_concepto="Concepto manual",
        )
        self.detalle.imagen_manual.save(
            "concepto-prueba.png",
            ContentFile(PNG_MINIMO),
            save=True,
        )

    def tearDown(self):
        self.settings_override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def test_url_protegida_sirve_imagen_referenciada_a_usuario_autorizado(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(self.detalle.imagen_manual_url_protegida)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "image/png")
        self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
        self.assertTrue(respuesta["Cache-Control"].startswith("private"))
        self.assertEqual(b"".join(respuesta.streaming_content), PNG_MINIMO)

    def test_requiere_autenticacion_y_permiso_efectivo(self):
        url = self.detalle.imagen_manual_url_protegida
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_no_sirve_archivo_no_referenciado_por_modelo(self):
        ruta = Path(self.media_root) / "ventas/cotizaciones/conceptos/suelto.png"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(PNG_MINIMO)
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse(
                "ventas:imagen_concepto_protegida",
                kwargs={"nombre": "suelto.png"},
            )
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_archivo_referenciado_pero_inexistente_responde_404(self):
        nombre = self.detalle.imagen_manual.name
        Path(self.detalle.imagen_manual.path).unlink()
        self.client.force_login(self.admin)

        respuesta = self.client.get(self.detalle.imagen_manual_url_protegida)

        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(self.detalle.imagen_manual.name, nombre)

    def test_pdf_usa_uri_local_solo_para_imagen_comercial_permitida(self):
        uri = self.detalle.imagen_cotizacion_uri_pdf
        self.assertTrue(uri.startswith("file://"))
        self.assertIn("ventas/cotizaciones/conceptos/", uri)

        self.client.force_login(self.admin)
        respuesta = self.client.get(
            reverse("ventas:cotizacion_pdf", args=[self.cotizacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertTrue(respuesta.content.startswith(b"%PDF"))

