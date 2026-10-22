from unittest.mock import patch

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, override_settings
from weasyprint import HTML
from weasyprint.urls import URLFetchingError

from apps.core.weasyprint_recursos import crear_url_fetcher_estaticos


class WeasyPrintRecursosTests(SimpleTestCase):
    base_url = "https://localhost:8443/"

    def setUp(self):
        self.fetcher = crear_url_fetcher_estaticos(base_url=self.base_url)

    def test_resuelve_logo_gds_sin_https(self):
        result = self.fetcher(
            "https://localhost:8443/static/img/logo/logo_gds.png"
        )
        self.assertEqual(result.url.split(":", 1)[0], "file")
        self.assertIn("logo_gds.png", result.url)

    def test_resuelve_recursos_osfra(self):
        for filename in ("logo_osfra.png", "footer_osfra.png"):
            result = self.fetcher(
                f"https://localhost:8443/static/img/logo/{filename}"
            )
            self.assertEqual(result.url.split(":", 1)[0], "file")
            self.assertIn(filename, result.url)

    def test_rechaza_traversal_y_origen_externo_disfrazado(self):
        invalid_urls = (
            "https://localhost:8443/static/../config/settings.py",
            "https://localhost:8443/static/%2e%2e/config/settings.py",
            "https://malicioso.example/static/img/logo/logo_gds.png",
        )
        for url in invalid_urls:
            with self.subTest(url=url), self.assertRaises(URLFetchingError):
                self.fetcher(url)

    def test_no_convierte_media_en_archivo_local(self):
        with patch(
            "apps.core.weasyprint_recursos.default_url_fetcher",
            return_value={"string": b"permitido", "mime_type": "image/png"},
        ) as default_fetcher:
            result = self.fetcher(
                "https://localhost:8443/media/documento-privado.png"
            )
        default_fetcher.assert_called_once()
        self.assertEqual(result["string"], b"permitido")

    def test_conserva_recursos_externos_legitimos(self):
        external = "https://cdn.example/imagen.png"
        with patch(
            "apps.core.weasyprint_recursos.default_url_fetcher",
            return_value={"string": b"imagen", "mime_type": "image/png"},
        ) as default_fetcher:
            self.assertEqual(self.fetcher(external)["string"], b"imagen")
        default_fetcher.assert_called_once_with(external)

    @override_settings(STATIC_URL="static/")
    def test_static_url_relativa_tambien_se_resuelve(self):
        fetcher = crear_url_fetcher_estaticos(base_url=self.base_url)
        result = fetcher("https://localhost:8443/static/img/logo/logo_gds.png")
        self.assertEqual(result.url.split(":", 1)[0], "file")

    def test_weasyprint_incorpora_realmente_el_logo(self):
        logo = finders.find("img/logo/logo_gds.png")
        self.assertTrue(logo)
        pdf = HTML(
            string='<html><body><img src="/static/img/logo/logo_gds.png"></body></html>',
            base_url=self.base_url,
            url_fetcher=self.fetcher,
        ).write_pdf()
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(b"/Subtype /Image", pdf)
