"""Regresión de presentación para JSON estructurados de Site Survey.

Estos casos no requieren archivos institucionales ni alteran la base operativa.
"""
from copy import deepcopy
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.ventas.models import SiteSurveyEntrada
from apps.ventas.services.site_survey_ingestion import crear_site_survey_desde_payload
from apps.ventas.views import construir_sugerencias_desde_site_survey


class PresentacionSiteSurveyJSONTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="test-ss17-superuser", password="test-password-no-real"
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def payload(self, *, folio="SS-TEST-17", propuestas=None):
        if propuestas is None:
            propuestas = {
                "materiales": [
                    {"descripcion": f"Material de prueba {i}", "cantidad": i + 1, "unidad": "PZA"}
                    for i in range(10)
                ],
                "servicios": [
                    {"descripcion": f"Servicio de prueba {i}", "cantidad": i + 1, "unidad": "SERV"}
                    for i in range(4)
                ],
            }
        return {
            "sistema_origen": "pruebas",
            "folio_externo": folio,
            "titulo_proyecto": "Proyecto ficticio",
            "cliente": {"nombre": "Cliente ficticio", "direccion": "Dirección ficticia"},
            "levantamiento": {"descripcion": "Descripción de levantamiento ficticio"},
            "propuestas": propuestas,
        }

    def crear(self, payload):
        return crear_site_survey_desde_payload(
            payload=payload, origen=SiteSurveyEntrada.Origen.MANUAL
        )

    def detalle(self, site_survey):
        return self.client.get(reverse("ventas:site_survey_detail", args=[site_survey.pk]))

    def test_objeto_plano_10_materiales_y_4_servicios_se_presenta_completo(self):
        payload = self.payload()
        site_survey = self.crear(payload)
        self.assertIsNone(site_survey.materiales_sugeridos)
        self.assertIsNone(site_survey.servicios_propuestos)
        respuesta = self.detalle(site_survey)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["materiales_estructurados"]), 10)
        self.assertEqual(len(respuesta.context["servicios_estructurados"]), 4)
        self.assertEqual(respuesta.context["grupos_propuestas"], [])
        self.assertContains(respuesta, "10 materiales recibidos en el JSON original")
        self.assertContains(respuesta, "4 servicios recibidos en el JSON original")
        self.assertContains(respuesta, "Material de prueba 9")
        self.assertContains(respuesta, "Servicio de prueba 3")
        self.assertNotContains(respuesta, "Propuesta sin nombre")
        site_survey.refresh_from_db()
        self.assertEqual(site_survey.propuestas_json, payload["propuestas"])
        self.assertEqual(site_survey.datos_originales_json, payload)

    def test_las_sugerencias_para_cotizacion_siguen_con_14_conceptos(self):
        site_survey = self.crear(self.payload(folio="SS-TEST-17-SUG"))
        sugerencias = construir_sugerencias_desde_site_survey(site_survey)
        self.assertEqual(len(sugerencias), 14)
        self.assertEqual(sum(p["tipo_detectado"] == "MATERIAL" for p in sugerencias), 10)
        self.assertEqual(sum(p["tipo_detectado"] == "SERVICIO" for p in sugerencias), 4)
        self.assertEqual(sugerencias[0]["cantidad"], Decimal("1"))
        self.assertEqual(sugerencias[-1]["cantidad"], Decimal("4"))

    def test_se_conservan_cantidades_y_unidades_del_json(self):
        propuestas = {"materiales": [
            {"descripcion": "Cable de prueba", "cantidad": 125.5, "unidad": "metros"}
        ], "servicios": [
            {"descripcion": "Instalación de prueba", "cantidad": 2, "unidad": "servicio"}
        ]}
        site_survey = self.crear(self.payload(folio="SS-TEST-17-UNIDADES", propuestas=propuestas))
        respuesta = self.detalle(site_survey)
        self.assertContains(respuesta, "Cable de prueba")
        self.assertContains(respuesta, "MTS")
        self.assertContains(respuesta, "Instalación de prueba")
        self.assertEqual(respuesta.context["materiales_estructurados"][0]["cantidad"], Decimal("125.5"))
        self.assertEqual(respuesta.context["servicios_estructurados"][0]["unidad"], "SERV")

    def test_lista_de_alternativas_conserva_sus_nombres_y_totales(self):
        propuestas = [
            {"nombre": "Opción A", "materiales": [{"descripcion": "Material A", "cantidad": 1, "unidad": "PZA"}],
             "servicios": [{"descripcion": "Servicio A", "cantidad": 1, "unidad": "SERV"}]},
            {"nombre": "Opción B", "materiales": [{"descripcion": "Material B", "cantidad": 2, "unidad": "PZA"}],
             "servicios": []},
        ]
        site_survey = self.crear(self.payload(folio="SS-TEST-17-ALT", propuestas=propuestas))
        respuesta = self.detalle(site_survey)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["grupos_propuestas"]), 2)
        self.assertContains(respuesta, "Opción A")
        self.assertContains(respuesta, "Opción B")
        self.assertContains(respuesta, "Materiales: 1")
        self.assertContains(respuesta, "Materiales: 1 · Servicios: 0")
        self.assertNotContains(respuesta, "Propuesta sin nombre")

    def test_texto_heredado_sin_json_sigue_visible(self):
        site_survey = self.crear(self.payload(folio="SS-TEST-17-TEXTO", propuestas=[]))
        site_survey.materiales_sugeridos = "2 PZA Material legado"
        site_survey.servicios_propuestos = "1 SERV Servicio legado"
        site_survey.save(update_fields=["materiales_sugeridos", "servicios_propuestos"])
        respuesta = self.detalle(site_survey)
        self.assertContains(respuesta, "2 PZA Material legado")
        self.assertContains(respuesta, "1 SERV Servicio legado")
        self.assertNotContains(respuesta, "10 materiales recibidos")

    def test_descripciones_json_se_escapan_al_renderizar(self):
        propuestas = {"materiales": [
            {"descripcion": "<script>alert('x')</script>", "cantidad": 1, "unidad": "PZA"}
        ]}
        site_survey = self.crear(self.payload(folio="SS-TEST-17-ESCAPE", propuestas=propuestas))
        respuesta = self.detalle(site_survey)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "<script>alert('x')</script>")
        self.assertContains(respuesta, "&lt;script&gt;")
