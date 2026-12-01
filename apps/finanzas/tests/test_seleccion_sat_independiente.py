from datetime import timedelta
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.finanzas.forms import PrefacturaConceptoForm
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente
from apps.ventas.models import CatalogoClaveSAT, ClaveSAT


class SeleccionSATIndependienteTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()
        self.catalogada = CatalogoClaveSAT.objects.create(clave="26121609", descripcion="Cable de prueba")
        self.url = reverse("finanzas:buscar_claves_sat")

    def datos_form(self, token):
        return {"descripcion": "Cable", "clave_sat_catalogo": token,
                "unidad_sat_catalogo": str(self.unidad_sat.pk), "cantidad": "1",
                "valor_unitario": "100", "tratamiento_fiscal": "IVA_16"}

    def test_busqueda_y_formulario_no_crean_referencias(self):
        self.client.force_login(self.actor)
        resultado = self.client.get(self.url, {"q": "26121609", "origen": "independiente"})
        self.assertEqual(resultado.status_code, 200)
        self.assertEqual(resultado.json()["results"][0]["id"], "sat:26121609")
        form = PrefacturaConceptoForm(data=self.datos_form("sat:26121609"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["clave_sat_catalogo"].pk)
        self.assertFalse(ClaveSAT.objects.filter(clave="26121609").exists())

    def test_guardado_crea_referencia_inactiva_y_reutiliza(self):
        datos = self.concepto(clave_sat_catalogo_id=None, codigo_clave_sat="26121609")
        pf = self.crear(conceptos=[datos, datos])
        ref = ClaveSAT.objects.get(clave="26121609")
        self.assertFalse(ref.activo)
        self.assertEqual(set(pf.conceptos.values_list("clave_sat_catalogo_id", flat=True)), {ref.pk})
        pf2 = self.crear(conceptos=[self.concepto(clave_sat_catalogo_id=ref.pk)])
        self.assertEqual(pf2.conceptos.get().clave_sat_catalogo_id, ref.pk)

    def test_invalida_vencida_inactiva_o_futura(self):
        hoy = timezone.localdate()
        for codigo, kwargs in (("26121601", {"activo": False}),
            ("26121602", {"fecha_fin_vigencia": hoy - timedelta(days=1)}),
            ("26121603", {"fecha_inicio_vigencia": hoy + timedelta(days=1)})):
            CatalogoClaveSAT.objects.create(clave=codigo, descripcion="No vigente", **kwargs)
        self.client.force_login(self.actor)
        for codigo in ("26121601", "26121602", "26121603", "99999999"):
            with self.subTest(codigo=codigo):
                self.assertFalse(PrefacturaConceptoForm(data=self.datos_form("sat:" + codigo)).is_valid())
                self.assertEqual(self.client.get(self.url, {"q": codigo, "origen": "independiente"}).json()["results"], [])
                with self.assertRaises(ValidationError):
                    self.crear(conceptos=[self.concepto(clave_sat_catalogo_id=None, codigo_clave_sat=codigo)])
                self.assertFalse(ClaveSAT.objects.filter(clave=codigo).exists())

    def test_pk_no_elude_catalogo_y_rollback(self):
        ref = ClaveSAT.objects.create(clave="99999999", descripcion="Fuera del catálogo", activo=True)
        with self.assertRaises(ValidationError):
            self.crear(conceptos=[self.concepto(clave_sat_catalogo_id=ref.pk)])
        with self.assertRaises(ValidationError):
            self.crear(conceptos=[self.concepto(clave_sat_catalogo_id=None, codigo_clave_sat="26121609"), self.concepto(clave_sat_catalogo_id=ref.pk)])
        self.assertFalse(ClaveSAT.objects.filter(clave="26121609").exists())

    def test_post_real_y_edicion_precargada(self):
        from apps.finanzas.models import Prefactura
        from apps.finanzas.tests.test_prefacturas import PrefacturaIndependienteTests
        self.client.force_login(self.actor)
        datos = PrefacturaIndependienteTests._datos_formulario_http(self)
        datos["conceptos-0-clave_sat_catalogo"] = "sat:26121609"
        response = self.client.post(reverse("finanzas:prefactura_nueva"), datos)
        self.assertEqual(response.status_code, 302)
        pf = Prefactura.objects.get()
        self.assertEqual(pf.conceptos.get().clave_sat, "26121609")
        self.assertFalse(pf.conceptos.get().clave_sat_catalogo.activo)
        response = self.client.get(reverse("finanzas:prefactura_editar", args=(pf.pk,)))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "26121609")

    def test_unidad_inactiva_sin_lote_sigue_rechazada(self):
        self.unidad_sat.activo = False
        self.unidad_sat.save(update_fields=["activo"])
        self.assertFalse(PrefacturaConceptoForm(data=self.datos_form("sat:26121609")).is_valid())
        with self.assertRaises(ValidationError):
            self.crear(conceptos=[self.concepto(clave_sat_catalogo_id=None, codigo_clave_sat="26121609")])

    def test_unidades_promovidas_sin_activar_ventas(self):
        from apps.finanzas.models import LoteCatalogoSAT, RegistroCatalogoSATStaging, Prefactura
        from apps.ventas.models import UnidadSAT
        from apps.finanzas.tests.test_prefacturas import PrefacturaIndependienteTests
        hoy = timezone.localdate()
        lote = LoteCatalogoSAT.objects.create(
            tipo=LoteCatalogoSAT.Tipo.CLAVE_UNIDAD, estado=LoteCatalogoSAT.Estado.PROMOVIDO,
            archivo="pruebas/unidades.csv", nombre_archivo="unidades.csv", sha256="a" * 64,
            origen_url="https://example.invalid/catalogo", version_fuente="4.0",
            fecha_publicacion=hoy, cargado_por=self.actor,
        )
        self.unidad_sat.activo = False
        self.unidad_sat.save(update_fields=["activo"])
        c62 = UnidadSAT.objects.create(clave="C62", descripcion="Uno", activo=False)
        vencida = UnidadSAT.objects.create(clave="MTR", descripcion="Metro", activo=True)
        futura = UnidadSAT.objects.create(clave="H87", descripcion="Pieza", activo=False)
        sin_lote = UnidadSAT.objects.create(clave="LTR", descripcion="Litro", activo=True)
        for n, (unidad, fechas) in enumerate(((self.unidad_sat, {}), (c62, {}),
                (vencida, {"fecha_fin_vigencia": hoy - timedelta(days=1)}),
                (futura, {"fecha_inicio_vigencia": hoy + timedelta(days=1)})), 1):
            RegistroCatalogoSATStaging.objects.create(lote=lote, numero_fila=n,
                clave=unidad.clave, descripcion=unidad.descripcion, **fechas)
        form = PrefacturaConceptoForm(data=dict(self.datos_form("sat:26121609"), unidad_sat_catalogo=str(c62.pk)))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(set(form.fields["unidad_sat_catalogo"].queryset.values_list("clave", flat=True)), {"C62", "E48"})
        self.client.force_login(self.actor)
        datos = PrefacturaIndependienteTests._datos_formulario_http(self)
        datos["conceptos-0-clave_sat_catalogo"] = "sat:26121609"
        datos["conceptos-0-unidad_sat_catalogo"] = str(c62.pk)
        response = self.client.post(reverse("finanzas:prefactura_nueva"), datos)
        self.assertEqual(response.status_code, 302)
        pf = Prefactura.objects.get()
        self.assertEqual(pf.conceptos.get().unidad_sat_catalogo_id, c62.pk)
        c62.refresh_from_db()
        self.assertFalse(c62.activo)
        response = self.client.get(reverse("finanzas:prefactura_editar", args=(pf.pk,)))
        self.assertContains(response, "C62 - Uno")
        self.assertContains(response, "data-unidad-picker")
        self.assertContains(response, "data-unidad-resultados")
        self.assertContains(response, "data-unidad-buscar")
        for pk in (vencida.pk, futura.pk, sin_lote.pk, 999999):
            with self.subTest(pk=pk):
                form = PrefacturaConceptoForm(data=dict(self.datos_form("sat:26121609"), unidad_sat_catalogo=str(pk)))
                self.assertFalse(form.is_valid())
                with self.assertRaises(ValidationError):
                    self.crear(conceptos=[self.concepto(unidad_sat_catalogo_id=pk)])
