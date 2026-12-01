"""Regresión: búsqueda SAT sin catálogos masivos en el HTML."""

from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from apps.finanzas.forms import PrefacturaConceptoForm
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente
from apps.ventas.models import CatalogoClaveSAT, ClaveSAT, UnidadSAT


class BusquedaClavesSatTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()
        self.url = reverse("finanzas:buscar_claves_sat")

    def test_consulta_por_codigo_y_descripcion_solo_activas(self):
        ClaveSAT.objects.create(
            clave="43231510", descripcion="Software administrativo de prueba"
        )
        ClaveSAT.objects.create(
            clave="43231599", descripcion="Software desactivado", activo=False
        )
        self.client.force_login(self.actor)
        por_codigo = self.client.get(self.url, {"q": "432315"})
        self.assertEqual(por_codigo.status_code, 200)
        self.assertIn("43231500", [x["clave"] for x in por_codigo.json()["results"]])
        self.assertNotIn("43231599", [x["clave"] for x in por_codigo.json()["results"]])
        por_descripcion = self.client.get(self.url, {"q": "administrativo"})
        self.assertEqual(
            [x["clave"] for x in por_descripcion.json()["results"]], ["43231510"]
        )

    def test_rechaza_usuario_sin_permiso_de_captura(self):
        self.client.force_login(self.sin_permiso)
        response = self.client.get(self.url, {"q": "4323"})
        self.assertEqual(response.status_code, 403)

    def test_restringe_longitud_y_cantidad(self):
        self.client.force_login(self.actor)
        self.assertEqual(self.client.get(self.url, {"q": "4"}).json(), {"results": []})
        self.assertEqual(self.client.get(self.url, {"q": "x" * 81}).json(), {"results": []})
        for n in range(20):
            ClaveSAT.objects.create(clave=f"5555{n:04d}", descripcion="Prueba de límite")
        self.assertLessEqual(len(self.client.get(self.url, {"q": "5555"}).json()["results"]), 12)

    def test_clave_oculta_sigue_validandose_con_modelchoice(self):
        form = PrefacturaConceptoForm(data={
            "descripcion": "Servicio de prueba",
            "clave_sat_catalogo": str(self.clave_sat.pk),
            "unidad_sat_catalogo": str(self.unidad_sat.pk),
            "cantidad": "1",
            "valor_unitario": "100",
            "tratamiento_fiscal": "IVA_16",
        })
        self.assertTrue(form.fields["clave_sat_catalogo"].widget.is_hidden)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["clave_sat_catalogo"], self.clave_sat)
        self.assertEqual(form.clave_sat_seleccionada["clave"], "43231500")


    @patch("apps.ventas.services.sat_catalog_search.buscar_claves_sat_local")
    def test_busqueda_inteligente_reutiliza_motor_sin_activar_claves(self, motor):
        CatalogoClaveSAT.objects.get_or_create(clave=self.clave_sat.clave, defaults={"descripcion": "Software"})
        CatalogoClaveSAT.objects.create(clave="43231599", descripcion="Otra clave")
        motor.return_value = [
            {"clave": self.clave_sat.clave, "descripcion": "Software", "motivo": "Contexto"},
            {"clave": "43231599", "descripcion": "Otra clave"},
        ]
        self.client.force_login(self.actor)
        response = self.client.get(self.url, {
            "q": "programa", "modo": "inteligente", "descripcion": "Software administrativo",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["id"], self.clave_sat.pk)
        self.assertIsNone(response.json()["results"][1]["id"])
        self.assertFalse(ClaveSAT.objects.filter(clave="43231599").exists())
        self.assertEqual(motor.call_args.kwargs["descripcion"], "Software administrativo")

    def test_alias_unidades_no_permite_unidad_inactiva(self):
        import json
        unidad = UnidadSAT.objects.create(clave="MTR", descripcion="Metro", activo=False)
        form = PrefacturaConceptoForm(data={
            "descripcion": "Cable", "clave_sat_catalogo": str(self.clave_sat.pk),
            "unidad_sat_catalogo": str(unidad.pk), "cantidad": "1",
            "valor_unitario": "100", "tratamiento_fiscal": "IVA_16",
        })
        aliases = json.loads(form.fields["unidad_sat_catalogo"].widget.attrs["data-unidad-aliases"])
        self.assertEqual(aliases["MTS"], "MTR")
        self.assertFalse(form.is_valid())
        self.assertIn("unidad_sat_catalogo", form.errors)
