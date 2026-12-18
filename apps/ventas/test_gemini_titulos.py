from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
import json
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    ProductoCotizable,
)
from apps.ventas.services.gemini_titulos import (
    ErrorGeminiTitulos,
    detectar_omisiones,
    sugerir_textos,
    sugerir_titulo,
)


@override_settings(SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=True)
class GeminiTitulosServiceTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @staticmethod
    def respuesta(datos):
        class Respuesta:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1): return json.dumps(datos).encode()
        return Respuesta()

    def test_detecta_omisiones_de_modelo_cantidad_y_especificaciones(self):
        original = "Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos 10/100 Mbps 60 W"
        omisiones = detectar_omisiones(original, "Switch Hikvision PoE 4 puertos")
        self.assertIn("DS-3E1505P-EI/M", omisiones)
        self.assertIn("10/100 Mbps", omisiones)
        self.assertIn("60 W", omisiones)

    @override_settings(GEMINI_API_KEY="")
    def test_clave_ausente_es_error_controlado(self):
        with self.assertRaisesMessage(ErrorGeminiTitulos, "no está configurado"):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_respuesta_valida_no_expone_clave(self, urlopen_mock):
        class Respuesta:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1):
                return json.dumps({"candidates": [{"content": {"parts": [{
                    "text": json.dumps({"titulo": "Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos"})
                }]}}]}).encode()
        urlopen_mock.return_value = Respuesta()
        resultado = sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos")
        self.assertEqual(resultado["propuesta"], "Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos")
        request = urlopen_mock.call_args.args[0]
        self.assertNotIn("secreto-prueba", request.full_url)
        self.assertNotIn("secreto-prueba", json.dumps(resultado))

    @override_settings(GEMINI_API_KEY="secreto-prueba")
    @patch("apps.ventas.services.gemini_titulos.urlopen", side_effect=URLError("timeout"))
    def test_timeout_es_error_controlado(self, _urlopen_mock):
        with self.assertRaisesMessage(ErrorGeminiTitulos, "no respondió"):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")

    @override_settings(GEMINI_API_KEY="secreto-prueba")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_respuesta_invalida_es_error_controlado(self, urlopen_mock):
        class Respuesta:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1): return b'{"candidates": []}'
        urlopen_mock.return_value = Respuesta()
        with self.assertRaisesMessage(ErrorGeminiTitulos, "respuesta inválida"):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")

    @override_settings(GEMINI_API_KEY="secreto-prueba")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_cuota_429_es_error_controlado(self, urlopen_mock):
        urlopen_mock.side_effect = HTTPError(
            "https://example.invalid", 429, "quota", {}, None
        )
        from apps.ventas.services.gemini_titulos import CuotaGeminiTitulos
        with self.assertRaises(CuotaGeminiTitulos):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")

    @override_settings(
        GEMINI_API_KEY="secreto-prueba",
        GEMINI_TITULOS_MODEL="gemini-modelo-retirado",
    )
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_modelo_no_disponible_selecciona_flash_lite_accesible(self, urlopen_mock):
        urlopen_mock.side_effect = [
            HTTPError("https://example.invalid", 404, "not found", {}, None),
            self.respuesta({"models": [
                {"name": "models/gemini-pro", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
            ]}),
            self.respuesta({"candidates": [{"content": {"parts": [{
                "text": json.dumps({"titulo": "Switch Hikvision DS-3E1505P-EI/M"})
            }]}}]}),
        ]
        resultado = sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")
        self.assertEqual(resultado["modelo"], "gemini-3.5-flash-lite")
        self.assertIn("gemini-3.5-flash-lite", urlopen_mock.call_args_list[2].args[0].full_url)

    @override_settings(
        GEMINI_API_KEY="secreto-prueba",
        GEMINI_TITULOS_MODEL="gemini-modelo-retirado",
    )
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_sin_alternativa_compatible_devuelve_error_controlado(self, urlopen_mock):
        urlopen_mock.side_effect = [
            HTTPError("https://example.invalid", 404, "not found", {}, None),
            self.respuesta({"models": [
                {"name": "models/gemini-pro", "supportedGenerationMethods": ["generateContent"]},
            ]}),
        ]
        with self.assertRaisesMessage(ErrorGeminiTitulos, "Flash compatible"):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")

    @override_settings(GEMINI_API_KEY="secreto-prueba")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_error_proveedor_se_sanitiza_y_usuario_recibe_mensaje_generico(self, urlopen_mock):
        cuerpo = BytesIO(json.dumps({
            "error": {"message": "fallo interno api_key=secreto-prueba detalle técnico"}
        }).encode())
        urlopen_mock.side_effect = HTTPError(
            "https://example.invalid", 500, "server error", {}, cuerpo
        )
        with self.assertLogs("apps.ventas.services.gemini_titulos", level="WARNING") as logs:
            with self.assertRaisesMessage(
                ErrorGeminiTitulos, "no pudo procesar la solicitud en este momento"
            ) as contexto:
                sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")
        self.assertNotIn("detalle técnico", str(contexto.exception))
        self.assertNotIn("secreto-prueba", " ".join(logs.output))

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_titulo_descripcion_y_fuentes_grounded(self, urlopen_mock):
        urlopen_mock.return_value = self.respuesta({
            "candidates": [{
                "content": {"parts": [{"text": json.dumps({
                    "titulo": "Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos",
                    "descripcion": "Switch PoE inteligente con cuatro puertos Fast Ethernet.",
                })}]},
                "groundingMetadata": {"groundingChunks": [{"web": {
                    "title": "Hikvision ficha oficial",
                    "uri": "https://www.hikvision.com/producto",
                }}]},
            }]
        })
        resultado = sugerir_textos(
            "Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos",
            "Switch de red.",
            datos_producto={"marca": "Hikvision", "modelo": "DS-3E1505P-EI/M"},
            identificacion={"marca": "Hikvision", "modelo": "DS-3E1505P-EI/M"},
        )
        self.assertIn("cuatro puertos", resultado["descripcion_propuesta"])
        self.assertEqual(resultado["fuentes"][0]["url"], "https://www.hikvision.com/producto")
        payload = json.loads(urlopen_mock.call_args.args[0].data.decode())
        self.assertEqual(payload["tools"], [{"google_search": {}}])
        self.assertIn("DS-3E1505P-EI/M", payload["contents"][0]["parts"][0]["text"])

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_sin_identificacion_no_busca_ni_atribuye_fuentes(self, urlopen_mock):
        urlopen_mock.return_value = self.respuesta({"candidates": [{"content": {"parts": [{
            "text": json.dumps({
                "titulo": "Switch PoE 4 puertos",
                "descripcion": "Switch PoE con cuatro puertos.",
            })
        }]}}]})
        resultado = sugerir_textos("Switch PoE 4 puertos", "Equipo de red")
        payload = json.loads(urlopen_mock.call_args.args[0].data.decode())
        self.assertNotIn("tools", payload)
        self.assertEqual(resultado["fuentes"], [])
        self.assertTrue(resultado["advertencias"])

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_identificacion_exacta_sin_fuentes_advierte_verificacion_insuficiente(self, urlopen_mock):
        urlopen_mock.return_value = self.respuesta({"candidates": [{"content": {"parts": [{
            "text": json.dumps({
                "titulo": "Switch Hikvision DS-3E1505P-EI/M",
                "descripcion": "Switch de red Hikvision modelo DS-3E1505P-EI/M.",
            })
        }]}}]})
        resultado = sugerir_textos(
            "Switch Hikvision DS-3E1505P-EI/M",
            "Switch de red.",
            identificacion={"marca": "Hikvision", "modelo": "DS-3E1505P-EI/M"},
        )
        self.assertEqual(resultado["fuentes"], [])
        self.assertIn("No se obtuvieron fuentes verificables", resultado["advertencias"][0])

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_429_de_busqueda_reintenta_una_vez_sin_grounding_ni_fuentes(self, urlopen_mock):
        error_busqueda = BytesIO(json.dumps({"error": {
            "message": "Quota exceeded for google_search grounding queries",
            "details": [{"quotaMetric": "google_search_queries_per_day"}],
        }}).encode())
        urlopen_mock.side_effect = [
            HTTPError("https://example.invalid", 429, "quota", {"Retry-After": "30"}, error_busqueda),
            self.respuesta({"candidates": [{"content": {"parts": [{
                "text": json.dumps({
                    "titulo": "Switch Hikvision DS-3E1505P-EI/M",
                    "descripcion": "Switch de red Hikvision modelo DS-3E1505P-EI/M.",
                })
            }]}}]}),
        ]
        resultado = sugerir_textos(
            "Switch Hikvision DS-3E1505P-EI/M",
            "Switch de red.",
            identificacion={"marca": "Hikvision", "modelo": "DS-3E1505P-EI/M"},
        )
        self.assertEqual(urlopen_mock.call_count, 2)
        segundo_payload = json.loads(urlopen_mock.call_args_list[1].args[0].data.decode())
        self.assertNotIn("tools", segundo_payload)
        self.assertEqual(resultado["fuentes"], [])
        self.assertIn("cuota de búsqueda", resultado["advertencias"][0])
        self.assertIsNone(cache.get("ventas:gemini:cooldown:gemini-test"))

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_429_del_modelo_no_se_disfraza_como_error_de_busqueda(self, urlopen_mock):
        error_modelo = BytesIO(json.dumps({"error": {
            "message": "Quota exceeded for generate content requests",
            "details": [{"quotaMetric": "generate_content_free_tier_requests"}],
        }}).encode())
        urlopen_mock.side_effect = HTTPError(
            "https://example.invalid", 429, "quota", {"Retry-After": "17"}, error_modelo
        )
        from apps.ventas.services.gemini_titulos import CuotaGeminiTitulos
        with self.assertRaisesMessage(CuotaGeminiTitulos, "17 segundos"):
            sugerir_textos(
                "Switch Hikvision DS-3E1505P-EI/M",
                "Switch de red.",
                identificacion={"marca": "Hikvision", "modelo": "DS-3E1505P-EI/M"},
            )
        self.assertEqual(urlopen_mock.call_count, 1)
        self.assertGreater(
            cache.get("ventas:gemini:cooldown:gemini-test"),
            __import__("time").time(),
        )

        # El segundo intento respeta el cooldown local sin otra llamada HTTP.
        with self.assertRaisesMessage(CuotaGeminiTitulos, "segundos"):
            sugerir_textos("Otro switch", "Equipo de red")
        self.assertEqual(urlopen_mock.call_count, 1)

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_429_modelo_sin_retry_after_no_inventa_cooldown_30s(self, urlopen_mock):
        error_modelo = BytesIO(json.dumps({"error": {
            "message": "Quota exceeded for generate content requests",
            "details": [{"quotaMetric": "generate_content_free_tier_requests"}],
        }}).encode())
        urlopen_mock.side_effect = HTTPError(
            "https://example.invalid", 429, "quota", {}, error_modelo
        )
        from apps.ventas.services.gemini_titulos import CuotaGeminiTitulos
        with self.assertRaises(CuotaGeminiTitulos):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")
        self.assertIsNone(cache.get("ventas:gemini:cooldown:gemini-test"))

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_retry_info_del_proveedor_define_cooldown_real(self, urlopen_mock):
        cuerpo = BytesIO(json.dumps({"error": {
            "message": "Quota exceeded for generate content requests",
            "details": [{
                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                "retryDelay": "23s",
            }],
        }}).encode())
        urlopen_mock.side_effect = HTTPError(
            "https://example.invalid", 429, "quota", {}, cuerpo
        )
        from apps.ventas.services.gemini_titulos import CuotaGeminiTitulos
        with self.assertRaisesMessage(CuotaGeminiTitulos, "23 segundos"):
            sugerir_titulo("Switch Hikvision DS-3E1505P-EI/M")

    @override_settings(GEMINI_API_KEY="secreto-prueba", GEMINI_TITULOS_MODEL="gemini-test")
    @patch("apps.ventas.services.gemini_titulos.urlopen")
    def test_resultado_identico_se_reutiliza_desde_cache(self, urlopen_mock):
        urlopen_mock.return_value = self.respuesta({"candidates": [{"content": {"parts": [{
            "text": json.dumps({
                "titulo": "Switch PoE 4 puertos",
                "descripcion": "Switch PoE con cuatro puertos.",
            })
        }]}}]})
        primero = sugerir_textos("Switch PoE 4 puertos", "Equipo de red")
        segundo = sugerir_textos("Switch PoE 4 puertos", "Equipo de red")
        self.assertEqual(primero, segundo)
        self.assertEqual(urlopen_mock.call_count, 1)

    def test_javascript_contiene_aceptar_y_descartar_sin_guardado_directo(self):
        ruta = Path(__file__).resolve().parents[2] / "static/js/modules/ventas/cotizaciones/duplicar_partida.js"
        codigo = ruta.read_text(encoding="utf-8")
        self.assertIn("editarTexto", codigo)
        self.assertIn('dispatchEvent(new Event("input"', codigo)
        self.assertIn("descripcionDuplicada.dispatchEvent", codigo)
        self.assertNotIn("guardarCambios({", codigo[codigo.index("js-mejorar-titulo-duplicado"):])


@override_settings(
    GEMINI_API_KEY="clave-prueba",
    GEMINI_TITULOS_LIMITE_MINUTO=10,
)
class MejorarTituloEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="gemini-cotizador", password="prueba", email="gemini@example.com"
        )
        cls.sin_permiso = get_user_model().objects.create_user(
            username="gemini-sin-permiso", password="prueba"
        )
        cls.cliente_obj = Cliente.objects.create(nombre_comercial="Cliente Gemini")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente_obj,
            descripcion_solicitud="Prueba Gemini",
            requiere_site_survey=False,
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=cls.expediente,
            cliente=cls.cliente_obj,
            asunto="Cotización Gemini",
        )
        cls.producto = ProductoCotizable.objects.create(
            codigo_interno="HIK-DS3E1505",
            nombre="Switch Hikvision DS-3E1505P-EI/M",
            descripcion_cotizacion="Switch PoE inteligente de red.",
            marca="Hikvision",
            modelo="DS-3E1505P-EI/M",
            especificaciones="4 puertos 10/100 Mbps",
        )
        cls.original = CotizacionDetalle.objects.create(
            cotizacion=cls.cotizacion,
            producto_cotizable=cls.producto,
            nombre_concepto="Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos 10/100 Mbps",
            descripcion="Switch para red",
            cantidad=Decimal("1"),
            costo_unitario=Decimal("100"),
        )

    def setUp(self):
        cache.clear()
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_detalle_duplicar", args=[self.original.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.duplicado = CotizacionDetalle.objects.get(pk=respuesta.json()["detalle_id"])
        self.url = reverse("ventas:cotizacion_detalle_mejorar_titulo", args=[self.duplicado.pk])

    @patch("apps.ventas.views.sugerir_textos")
    def test_devuelve_propuesta_sin_modificar_base_de_datos(self, sugerir_mock):
        sugerir_mock.return_value = {
            "original": self.duplicado.nombre_concepto,
            "propuesta": "Switch Hikvision DS-3E1505P-EI/M PoE 4 puertos 10/100 Mbps",
            "descripcion_original": self.duplicado.descripcion,
            "descripcion_propuesta": "Switch PoE administrable de cuatro puertos.",
            "omisiones": [],
            "advertencias": [],
            "fuentes": [],
            "modelo": "gemini-test",
        }
        antes = self.duplicado.nombre_concepto
        respuesta = self.client.post(
            self.url,
            data=json.dumps({"titulo": antes}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 200)
        self.duplicado.refresh_from_db()
        self.assertEqual(self.duplicado.nombre_concepto, antes)
        self.assertEqual(self.duplicado.descripcion, "Switch para red")
        self.assertIsNone(self.duplicado.producto_cotizable_id)
        kwargs = sugerir_mock.call_args.kwargs
        self.assertEqual(kwargs["identificacion"]["modelo"], "DS-3E1505P-EI/M")
        self.assertNotIn("cliente", kwargs["datos_producto"])

    def test_rechaza_partida_sin_autorizacion_de_sesion(self):
        session = self.client.session
        session["ventas_titulos_duplicados"] = {}
        session.save()
        respuesta = self.client.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_rechaza_estado_no_editable(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
        self.cotizacion.save(update_fields=["estado"])
        respuesta = self.client.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_usuario_sin_permiso_no_puede_usar_endpoint(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_csrf_es_obligatorio(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.usuario)
        session = cliente.session
        session["ventas_titulos_duplicados"] = {
            str(self.duplicado.pk): {"cotizacion": self.cotizacion.pk, "creado": 9999999999}
        }
        session.save()
        respuesta = cliente.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 403)

    @override_settings(GEMINI_TITULOS_LIMITE_MINUTO=1)
    @patch("apps.ventas.views.sugerir_textos")
    def test_limite_por_usuario(self, sugerir_mock):
        sugerir_mock.return_value = {
            "original": "Texto",
            "propuesta": "Texto técnico",
            "descripcion_original": "",
            "descripcion_propuesta": "Descripción técnica.",
            "omisiones": [],
            "advertencias": [],
            "fuentes": [],
            "modelo": "gemini-test",
        }
        primero = self.client.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        segundo = self.client.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        self.assertEqual(primero.status_code, 200)
        self.assertEqual(segundo.status_code, 429)

    def test_bloquea_solicitud_simultanea(self):
        cache.set(
            f"ventas:gemini-titulos:procesando:{self.usuario.pk}:{self.duplicado.pk}",
            True,
            timeout=20,
        )
        respuesta = self.client.post(
            self.url, data=json.dumps({"titulo": "Texto"}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 409)

    def test_valida_longitud_antes_de_llamar_gemini(self):
        respuesta = self.client.post(
            self.url,
            data=json.dumps({"titulo": "x" * 181}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 400)

    @patch("apps.ventas.views.sugerir_textos")
    def test_omisiones_se_marcan_para_revision_humana(self, sugerir_mock):
        sugerir_mock.return_value = {
            "original": "Switch Hikvision DS-3E1505P-EI/M",
            "propuesta": "Switch Hikvision",
            "descripcion_original": "",
            "descripcion_propuesta": "Descripción técnica.",
            "omisiones": ["DS-3E1505P-EI/M"],
            "advertencias": [],
            "fuentes": [],
            "modelo": "gemini-test",
        }
        respuesta = self.client.post(
            self.url,
            data=json.dumps({"titulo": "Switch Hikvision DS-3E1505P-EI/M"}),
            content_type="application/json",
        )
        self.assertTrue(respuesta.json()["requiere_revision"])
        self.assertEqual(respuesta.json()["omisiones"], ["DS-3E1505P-EI/M"])

    @patch("apps.ventas.views.sugerir_textos", side_effect=ErrorGeminiTitulos("Respuesta inválida"))
    def test_error_gemini_no_modifica_partida(self, _sugerir_mock):
        antes = self.duplicado.nombre_concepto
        respuesta = self.client.post(
            self.url, data=json.dumps({"titulo": antes}), content_type="application/json"
        )
        self.assertEqual(respuesta.status_code, 503)
        self.duplicado.refresh_from_db()
        self.assertEqual(self.duplicado.nombre_concepto, antes)
