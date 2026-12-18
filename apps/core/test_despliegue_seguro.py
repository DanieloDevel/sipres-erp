import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.ventas.models import Cliente, ExpedienteServicio


class MediaPrivadaDespliegueTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="sipres-private-media-")
        self.override = override_settings(MEDIA_ROOT=self.media_root, DEBUG=False)
        self.override.enable()
        usuarios = get_user_model()
        self.admin = usuarios.objects.create_superuser(
            username="deploy-admin", email="deploy@example.test", password="prueba"
        )
        self.sin_permiso = usuarios.objects.create_user(
            username="deploy-no-access", password="prueba"
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente despliegue")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Documento privado",
            cotizador_responsable=self.admin,
        )
        self.expediente.documento_requerimientos.save(
            "requisitos.pdf", ContentFile(b"%PDF-1.4\nprivado"), save=True
        )
        self.url = self.expediente.documento_requerimientos.url

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def test_media_url_pasa_por_django_y_exige_autenticacion_y_permiso(self):
        self.assertTrue(self.url.startswith("/media/"))
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(self.url).status_code, 403)

        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertEqual(respuesta["Cache-Control"], "private, no-store")
        self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(respuesta.streaming_content), b"%PDF-1.4\nprivado")

    def test_archivo_fisico_no_referenciado_no_se_publica(self):
        suelto = Path(self.media_root) / "ventas/expedientes/requerimientos/suelto.pdf"
        suelto.parent.mkdir(parents=True, exist_ok=True)
        suelto.write_bytes(b"%PDF-1.4\nsuelto")
        self.client.force_login(self.admin)
        respuesta = self.client.get("/media/ventas/expedientes/requerimientos/suelto.pdf")
        self.assertEqual(respuesta.status_code, 404)

    def test_no_admite_recorridos_ni_post(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/media/ventas/%2e%2e/secret.txt").status_code, 404)
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_svg_historico_se_fuerza_como_descarga_no_ejecutable(self):
        self.expediente.documento_requerimientos.save(
            "historico.svg",
            ContentFile(b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>'),
            save=True,
        )
        self.client.force_login(self.admin)
        respuesta = self.client.get(self.expediente.documento_requerimientos.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/octet-stream")
        self.assertIn("attachment", respuesta["Content-Disposition"])
        self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
        self.assertEqual(respuesta["Cache-Control"], "private, no-store")

    @override_settings(
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
        X_FRAME_OPTIONS="SAMEORIGIN",
    )
    def test_proxy_https_y_sameorigin_funcionan_con_debug_desactivado(self):
        cliente = Client()
        login = reverse("accounts:login")
        insegura = cliente.get(login)
        self.assertEqual(insegura.status_code, 301)
        self.assertTrue(insegura["Location"].startswith("https://"))

        segura = cliente.get(login, HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(segura.status_code, 200)
        self.assertEqual(segura["X-Frame-Options"], "SAMEORIGIN")

    @override_settings(
        ALLOWED_HOSTS=["127.0.0.1"],
        CSRF_TRUSTED_ORIGINS=[],
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    def test_csrf_acepta_https_mismo_origen_con_puerto_del_proxy(self):
        cliente = Client(enforce_csrf_checks=True)
        cabeceras = {
            "HTTP_HOST": "127.0.0.1:8443",
            "HTTP_X_FORWARDED_PROTO": "https",
        }
        login = reverse("accounts:login")
        pagina = cliente.get(login, **cabeceras)
        self.assertEqual(pagina.status_code, 200)
        self.assertIn(settings.CSRF_COOKIE_NAME, pagina.cookies)
        token = pagina.cookies[settings.CSRF_COOKIE_NAME].value
        respuesta = cliente.post(
            login,
            {"username": "nadie", "password": "incorrecta", "csrfmiddlewaretoken": token},
            HTTP_ORIGIN="https://127.0.0.1:8443",
            **cabeceras,
        )
        self.assertEqual(respuesta.status_code, 200)
