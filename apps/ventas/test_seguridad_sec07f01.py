import json
from types import SimpleNamespace
from unittest.mock import patch
from django.test import SimpleTestCase, RequestFactory, override_settings
from apps.ventas.api_views import recibir_site_survey_api
from apps.ventas.services.site_survey_ingestion import (
    cargar_json_site_survey, validar_payload_site_survey, limpiar_decimal,
    SiteSurveyLimits,
)


@override_settings(SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=True, SITE_SURVEY_API_KEY="clave-ficticia-local")
class SeguridadSiteSurveySEC07F01Tests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.audit = patch("apps.ventas.api_views._auditar_rechazo_site_survey").start()
        self.addCleanup(patch.stopall)

    def payload(self):
        return {"folio_externo": "SS-PRUEBA", "sistema_origen": "prueba",
                "titulo_proyecto": "Red", "cliente": {"nombre": "Prueba", "direccion": "Sitio"},
                "levantamiento": {"descripcion": "Red", "materiales_sugeridos": "Cable"}}

    def request(self, body, key="clave-ficticia-local"):
        return self.factory.post("/api/", data=body, content_type="application/json",
                                 HTTP_X_SIPRES_API_KEY=key)

    def test_token_incorrecto_rechaza_antes_de_leer(self):
        request = self.request(b"{}", "otra")
        with patch.object(request, "read") as reader:
            self.assertEqual(recibir_site_survey_api(request).status_code, 401)
            reader.assert_not_called()

    @override_settings(SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=False)
    def test_integracion_deshabilitada(self):
        self.assertEqual(recibir_site_survey_api(self.request(b"{}" )).status_code, 401)

    @override_settings(SITE_SURVEY_IMPORT_MAX_BYTES=64)
    def test_longitud_declarada_excesiva(self):
        request = self.request(b" " * 65)
        with patch.object(request, "read") as reader:
            self.assertEqual(recibir_site_survey_api(request).status_code, 413)
            reader.assert_not_called()

    @override_settings(SITE_SURVEY_IMPORT_MAX_BYTES=64)
    def test_lectura_acotada_incluso_sin_longitud(self):
        request = self.request(b"{}")
        request.META.pop("CONTENT_LENGTH", None)
        with patch.object(request, "read", return_value=b" " * 65) as reader:
            self.assertEqual(recibir_site_survey_api(request).status_code, 413)
            reader.assert_called_once_with(65)

    def test_json_malformado_y_utf8_invalido(self):
        for body in (b"{", b"\xff", b"[" * 2000 + b"]" * 2000):
            with self.subTest(body=body[:8]):
                self.assertEqual(recibir_site_survey_api(self.request(body)).status_code, 400)

    def test_numeros_no_finitos_json(self):
        for dato in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(dato=dato):
                with self.assertRaises(ValueError):
                    cargar_json_site_survey('{"cantidad":' + dato + '}')
                self.assertEqual(recibir_site_survey_api(self.request('{"cantidad":' + dato + '}')).status_code, 400)

    def test_decimales_no_finitos_textuales(self):
        for dato in ("NaN", "sNaN", "Infinity", "-Infinity"):
            payload = self.payload()
            payload["lat"] = dato
            payload["propuestas"] = [{"nombre": "Cable", "cantidad": dato}]
            self.assertIsNone(limpiar_decimal(dato))
            errores = validar_payload_site_survey(payload)
            self.assertIn("lat", errores)
            self.assertIn("propuestas.0.cantidad", errores)

    def test_profundidad_excesiva_rechaza_antes_de_recorrer_propuestas(self):
        payload = self.payload()
        profundo = []
        for _ in range(2000):
            profundo = [profundo]
        payload["propuestas"] = profundo
        self.assertIn("__root__", validar_payload_site_survey(payload))

    def test_nodos_excesivos(self):
        payload = self.payload()
        payload["propuestas"] = ["a"] * 100
        self.assertIn("__root_size__", validar_payload_site_survey(payload, limits=SiteSurveyLimits(2048, 12, 2)))

    def test_payload_valido_y_recepcion_idempotente(self):
        payload = self.payload()
        self.assertEqual(validar_payload_site_survey(payload), {})
        existente = SimpleNamespace(pk=8, folio_externo="SS-PRUEBA", estado="RECIBIDO")
        with patch("apps.ventas.api_views.SiteSurveyEntrada.objects.filter") as filtro:
            filtro.return_value.first.return_value = existente
            respuesta = recibir_site_survey_api(self.request(json.dumps(payload)))
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(json.loads(respuesta.content)["site_survey_id"], 8)
            filtro.assert_called_once_with(sistema_origen="prueba", folio_externo="SS-PRUEBA")
            self.audit.assert_not_called()
