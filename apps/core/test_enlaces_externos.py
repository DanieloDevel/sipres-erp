from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.core.context_processors import enlaces_externos


@override_settings(SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=True)
class EnlacesExternosTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/")

    @override_settings(CENTRO_REPORTES_EXTERNAL_URL="https://reportes.example.test/acceso")
    def test_acepta_https_sin_secretos_en_url(self):
        self.assertEqual(
            enlaces_externos(self.request)["centro_reportes_external_url"],
            "https://reportes.example.test/acceso",
        )

    @override_settings(CENTRO_REPORTES_EXTERNAL_URL="")
    def test_sin_configuracion_no_inventa_enlace(self):
        self.assertEqual(enlaces_externos(self.request)["centro_reportes_external_url"], "")

    @override_settings(CENTRO_REPORTES_EXTERNAL_URL="https://usuario:secreto@reportes.example.test/")
    def test_rechaza_credenciales_embebidas(self):
        self.assertEqual(enlaces_externos(self.request)["centro_reportes_external_url"], "")

    @override_settings(CENTRO_REPORTES_EXTERNAL_URL="https://reportes.example.test/?token=secreto")
    def test_rechaza_tokens_en_query(self):
        self.assertEqual(enlaces_externos(self.request)["centro_reportes_external_url"], "")

    @override_settings(
        SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=False,
        CENTRO_REPORTES_EXTERNAL_URL="https://reportes.example.test/acceso",
    )
    def test_integraciones_deshabilitadas_ocultan_enlace(self):
        self.assertEqual(
            enlaces_externos(self.request)["centro_reportes_external_url"],
            "",
        )
