from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.ventas.models import CatalogoClaveSAT
from apps.ventas.services.sat_catalog_search import buscar_claves_sat_local


@patch("apps.ventas.services.sat_catalog_search.aplicar_busqueda_semantica")
class RelevanciaContextualSATTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.medica = CatalogoClaveSAT.objects.create(
            clave="10000001",
            descripcion="Grapas quirúrgicas redondas blancas de 6 mm para sutura de tejido",
            palabras_similares="grapa médica hospital cirugía",
        )
        cls.cableado = CatalogoClaveSAT.objects.create(
            clave="10000002",
            descripcion="Sujetadores para fijación de cableado de 6 mm color blanco",
            palabras_similares="grapa abrazadera clip sujeción de cable",
        )
        cls.rj45 = CatalogoClaveSAT.objects.create(
            clave="10000003",
            descripcion="Conectores RJ45 para cable de red Ethernet UTP",
            palabras_similares="terminal conexión redes",
        )
        cls.medico_conector = CatalogoClaveSAT.objects.create(
            clave="10000004",
            descripcion="Conectores médicos para catéter hospitalario",
            palabras_similares="conexión quirúrgica",
        )
        cls.cable_utp = CatalogoClaveSAT.objects.create(
            clave="10000005",
            descripcion="Cable de telecomunicaciones UTP categoría 6 para Ethernet",
            palabras_similares="cableado red cat6",
        )
        cls.cable_acero = CatalogoClaveSAT.objects.create(
            clave="10000006",
            descripcion="Cable de acero para tracción industrial",
            palabras_similares="cuerda metálica",
        )
        cls.fijacion = CatalogoClaveSAT.objects.create(
            clave="10000007",
            descripcion="Abrazaderas y anclajes para fijación de tubería eléctrica",
            palabras_similares="sujeción instalación eléctrica",
        )
        cls.ortopedia = CatalogoClaveSAT.objects.create(
            clave="10000008",
            descripcion="Dispositivos de fijación ortopédica para cirugía",
            palabras_similares="implante médico",
        )
        cls.computadora = CatalogoClaveSAT.objects.create(
            clave="10000009",
            descripcion="Computadoras personales de escritorio",
            palabras_similares="ordenador pc",
        )

    def test_grapas_para_cable_superan_contexto_quirurgico(self, _semantica):
        consulta = "grapas blancas redondas de 6 mm para cable"
        resultados = buscar_claves_sat_local(
            consulta,
            descripcion="Sujetadores para organizar cableado eléctrico",
            categoria="Material de instalación",
        )
        self.assertEqual(resultados[0]["clave"], self.cableado.clave)
        self.assertGreater(
            [x["clave"] for x in resultados].index(self.medica.clave),
            [x["clave"] for x in resultados].index(self.cableado.clave),
        )

    def test_conector_rj45_supera_conector_medico(self, _semantica):
        resultados = buscar_claves_sat_local(
            "conector RJ45 para cable UTP",
            descripcion="Conexión de red Ethernet",
        )
        self.assertEqual(resultados[0]["clave"], self.rj45.clave)

    def test_cable_utp_supera_cable_de_traccion(self, _semantica):
        resultados = buscar_claves_sat_local("cable UTP categoría 6 Ethernet")
        self.assertEqual(resultados[0]["clave"], self.cable_utp.clave)

    def test_fijacion_electrica_supera_fijacion_quirurgica(self, _semantica):
        resultados = buscar_claves_sat_local(
            "abrazadera de fijación para tubería",
            descripcion="Accesorio de instalación eléctrica",
        )
        self.assertEqual(resultados[0]["clave"], self.fijacion.clave)

    def test_consulta_general_y_sin_descripcion_conservan_resultados(self, _semantica):
        resultados = buscar_claves_sat_local("computadora")
        self.assertEqual(resultados[0]["clave"], self.computadora.clave)

    def test_busqueda_numerica_conserva_contrato(self, _semantica):
        resultado = buscar_claves_sat_local("10000009")
        self.assertEqual(resultado[0]["clave"], "10000009")
        self.assertEqual(set(resultado[0]), {"clave", "descripcion", "motivo", "confianza", "fuentes"})

    def test_no_carga_catalogo_completo_en_python(self, _semantica):
        with CaptureQueriesContext(connection) as consultas:
            buscar_claves_sat_local("conector RJ45 cable UTP", limite=20)
        self.assertLessEqual(len(consultas), 6)
        sql = " ".join(consulta["sql"] for consulta in consultas.captured_queries)
        self.assertIn("LIMIT 500", sql.upper())
