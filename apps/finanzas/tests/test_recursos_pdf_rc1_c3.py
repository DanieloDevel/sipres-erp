from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from weasyprint.urls import URLFetchingError
from apps.finanzas.services import recursos_pdf as recursos


class RecursosPDFRC1C3Tests(SimpleTestCase):
    base = "http://testserver/"
    logo = "img/modules/finanzas/gds_factura_logo.jpg"

    @override_settings(STATIC_URL="/static/")
    def test_logo_local_sin_trafico_http(self):
        with patch.object(recursos, "default_url_fetcher") as delegado:
            recursos.crear_url_fetcher_finanzas(base_url=self.base)(self.base + "static/" + self.logo)
            delegado.assert_called_once()
            self.assertTrue(delegado.call_args.args[0].startswith("file:///"))
            self.assertTrue(delegado.call_args.args[0].endswith(self.logo))

    @override_settings(STATIC_URL="/static/")
    def test_origen_externo_e_interno_bloqueados(self):
        with patch.object(recursos, "default_url_fetcher") as delegado:
            fetch = recursos.crear_url_fetcher_finanzas(base_url=self.base)
            for url in ("https://example.invalid/static/" + self.logo, "http://127.0.0.1/", "http://db_lab/", self.base + "media/documento.pdf", self.base + "admin/"):
                with self.subTest(url=url), self.assertRaises(URLFetchingError):
                    fetch(url)
            delegado.assert_not_called()

    @override_settings(STATIC_URL="/static/")
    def test_esquemas_y_rutas_no_autorizados(self):
        with patch.object(recursos, "default_url_fetcher") as delegado:
            fetch = recursos.crear_url_fetcher_finanzas(base_url=self.base)
            for url in ("file:///etc/passwd", "data:image/png;base64,AAAA", self.base + "static/otro.jpg", self.base + "static/%2e%2e/" + self.logo, self.base + "static/" + self.logo + "?x=1"):
                with self.subTest(url=url), self.assertRaises(URLFetchingError):
                    fetch(url)
            delegado.assert_not_called()

    @override_settings(STATIC_URL="/static/")
    def test_archivo_fuera_de_directorios(self):
        with TemporaryDirectory() as tmp:
            raiz = Path(tmp) / "static"
            raiz.mkdir()
            externo = Path(tmp) / "otro.jpg"
            externo.write_bytes(b"prueba")
            with override_settings(STATICFILES_DIRS=[raiz], STATIC_ROOT=None), patch.object(recursos, "_archivo_estatico", return_value=externo), patch.object(recursos, "default_url_fetcher") as delegado:
                with self.assertRaises(URLFetchingError):
                    recursos.crear_url_fetcher_finanzas(base_url=self.base)(self.base + "static/" + self.logo)
                delegado.assert_not_called()
