import os
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from config.docker_limpio_guard import validar_entorno_limpio
from apps.core.management.commands.inventariar_clon_docker import construir_inventario, _validar_entorno


BASE = Path(__file__).resolve().parents[2]


def entorno_valido():
    return {
        "SECRET_KEY": "x" * 60,
        "ALLOWED_HOSTS": "localhost,127.0.0.1",
        "DB_NAME": "sipres_docker_limpio",
        "DB_USER": "sipres_docker_limpio",
        "DB_PASSWORD": "secreto",
        "DB_HOST": "db_limpio",
        "SIPRES_LIMPIO_CONFIRM_ISOLATION": "SIPRES_DOCKER_LIMPIO_AISLADO",
    }


class GuardLaboratorioLimpioTests(SimpleTestCase):
    def test_acepta_identidad_exacta(self):
        resultado = validar_entorno_limpio(entorno_valido())
        self.assertEqual(resultado["nombre"], "sipres_docker_limpio")
        self.assertEqual(resultado["host"], "db_limpio")

    def test_rechaza_cada_base_protegida(self):
        for nombre in ("db_sipres", "sipres_piloto", "sipres_gds_limpio", "sipres_docker"):
            valores = entorno_valido(); valores["DB_NAME"] = nombre
            with self.subTest(nombre=nombre), self.assertRaises(ImproperlyConfigured):
                validar_entorno_limpio(valores)

    def test_rechaza_host_del_laboratorio_original(self):
        valores = entorno_valido(); valores["DB_HOST"] = "db"
        with self.assertRaisesMessage(ImproperlyConfigured, "origen queda prohibido"):
            validar_entorno_limpio(valores)

    def test_rechaza_secreto_debil_confirmacion_ausente_y_wildcard(self):
        casos = [
            {"SECRET_KEY": "corta"},
            {"SIPRES_LIMPIO_CONFIRM_ISOLATION": ""},
            {"ALLOWED_HOSTS": "*"},
        ]
        for cambio in casos:
            valores = entorno_valido(); valores.update(cambio)
            with self.subTest(cambio=cambio), self.assertRaises(ImproperlyConfigured):
                validar_entorno_limpio(valores)

    def test_compose_declara_servicios_volumenes_y_red_independientes(self):
        texto = (BASE / "compose.limpio.yaml").read_text(encoding="utf-8")
        self.assertIn("name: sipres-limpio", texto)
        self.assertIn("db_limpio:", texto)
        self.assertIn("sipres_docker_limpio_db_data", texto)
        self.assertIn("sipres_docker_limpio_media", texto)
        self.assertIn('"127.0.0.1:8099:80"', texto)
        bloque_db = texto.split("db_limpio:", 1)[1].split("web_limpio:", 1)[0]
        self.assertNotIn("ports:", bloque_db)
        self.assertIn("internal: true", texto)
        self.assertNotIn("migrate", texto)

    def test_settings_desactiva_integraciones_y_separa_cookies(self):
        texto = (BASE / "config/settings_docker_limpio.py").read_text(encoding="utf-8")
        self.assertIn("dummy.EmailBackend", texto)
        self.assertIn('SITE_SURVEY_API_KEY = ""', texto)
        self.assertIn('GEMINI_API_KEY = ""', texto)
        self.assertIn('SESSION_COOKIE_NAME = "sipres_limpio_sessionid"', texto)
        self.assertIn('CSRF_COOKIE_NAME = "sipres_limpio_csrftoken"', texto)

    def test_inventario_rechaza_settings_de_prueba(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_test"}, clear=False):
            with self.assertRaisesMessage(CommandError, "pares settings/base Docker autorizados"):
                _validar_entorno()


class InventarioClonSoloLecturaTests(TestCase):
    def test_construccion_no_emite_escrituras(self):
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "manifiesto_test.json"
            ruta.write_text(
                json.dumps({
                    "productos": [
                        {"codigo_interno": f"TEST-{n:04d}"}
                        for n in range(716)
                    ]
                }),
                encoding="utf-8",
            )
            with patch(
                "apps.core.management.commands.inventariar_clon_docker.MANIFIESTO",
                ruta,
            ):
                with CaptureQueriesContext(connection) as consultas:
                    reporte = construir_inventario()
        escrituras = [
            q["sql"] for q in consultas.captured_queries
            if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE", "ALTER", "DROP"))
        ]
        self.assertEqual(escrituras, [])
        self.assertTrue(reporte["solo_lectura"])
        self.assertEqual(reporte["manifiesto"]["registros"], 716)

    def test_manifiesto_ausente_es_rechazado(self):
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "inexistente.json"
            with patch(
                "apps.core.management.commands.inventariar_clon_docker.MANIFIESTO",
                ruta,
            ):
                with self.assertRaisesMessage(
                    CommandError,
                    "No está disponible el manifiesto autorizado",
                ):
                    construir_inventario()

    def test_manifiesto_con_codigos_duplicados_es_rechazado(self):
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "duplicados.json"
            ruta.write_text(
                json.dumps({
                    "productos": [
                        {"codigo_interno": "TEST-DUPLICADO"}
                        for _ in range(716)
                    ]
                }),
                encoding="utf-8",
            )
            with patch(
                "apps.core.management.commands.inventariar_clon_docker.MANIFIESTO",
                ruta,
            ):
                with self.assertRaisesMessage(
                    CommandError,
                    "716 códigos únicos",
                ):
                    construir_inventario()
