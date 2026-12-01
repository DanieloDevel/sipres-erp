import uuid
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from apps.finanzas.models import Prefactura
from apps.finanzas.services.condiciones_pago import normalizar_condiciones
from apps.finanzas.services.prefacturas import (
    crear_prefactura_independiente, actualizar_condiciones_pago,
)
from apps.finanzas.services.formato_pdf_facturacion import documento_prefactura
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente
from apps.finanzas.tests import test_prefacturacion_vinculada as fixture
from apps.finanzas.services.preparacion_vinculada import guardar_preparacion, finalizar_preparacion
from apps.ventas.models import CatalogoClaveSAT

RECEPTOR = {"rfc": "XAXX010101000", "regimen_fiscal": "616"}
PPD = {"metodo_pago": "PPD", "forma_pago": "99", "uso_cfdi": "S01"}
PUE = {"metodo_pago": "PUE", "forma_pago": "03", "uso_cfdi": "S01"}

class ValidacionCondicionesTests(SimpleTestCase):
    def test_ppd_normaliza_99(self):
        self.assertEqual(normalizar_condiciones({"metodo_pago": "PPD", "uso_cfdi": "S01"}, RECEPTOR, completas=True), PPD)

    def test_rechaza_combinaciones_invalidas(self):
        for cambios in ({"forma_pago": "03"}, {"metodo_pago": "PUE"}, {"uso_cfdi": "G03"}, {"uso_cfdi": "CP01"}, {"forma_pago": "30"}, {"metodo_pago": "XYZ"}):
            with self.subTest(cambios=cambios), self.assertRaises(ValidationError):
                normalizar_condiciones(dict(PPD, **cambios), RECEPTOR, completas=True)

    def test_borrador_parcial_y_finalizacion(self):
        self.assertEqual(normalizar_condiciones({}, None), {})
        with self.assertRaises(ValidationError):
            normalizar_condiciones({}, RECEPTOR, completas=True)
        receptor = {"rfc": "ABC010101AAA", "regimen_fiscal": "601"}
        self.assertEqual(normalizar_condiciones(dict(PUE, uso_cfdi="G03"), receptor)["uso_cfdi"], "G03")
        with self.assertRaises(ValidationError):
            normalizar_condiciones(dict(PUE, uso_cfdi="D01"), receptor)

class CondicionesIndependienteTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()

    def test_creacion_idempotente_y_pdf(self):
        datos = dict(actor=self.actor, cliente_id=self.cliente.pk, area_id=self.area.pk,
                     configuracion_id=self.configuracion.pk, conceptos=[self.concepto()],
                     clave_idempotencia=uuid.uuid4(), condiciones_pago=PPD)
        pf = crear_prefactura_independiente(**datos)
        pf.refresh_from_db()
        self.assertEqual(pf.condiciones_pago, PPD)
        self.assertEqual(crear_prefactura_independiente(**datos).pk, pf.pk)
        with self.assertRaises(ValidationError):
            crear_prefactura_independiente(**dict(datos, condiciones_pago=PUE))
        doc = documento_prefactura(pf, pf.conceptos.all())
        self.assertTrue(doc["metodo_pago"].startswith("PPD"))
        self.assertTrue(doc["forma_pago"].startswith("99"))
        self.assertTrue(doc["receptor"]["uso"].startswith("S01"))
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_actualizar_documento_existente_sin_recrear_conceptos(self):
        pf = self.crear()
        originales = list(pf.conceptos.values_list("pk", "importe"))
        total = pf.total
        v = pf.version_contenido
        resultado = actualizar_condiciones_pago(actor=self.actor, prefactura_id=pf.pk, version_esperada=v, datos=PUE)
        self.assertEqual(resultado.condiciones_pago, PUE)
        self.assertEqual(resultado.version_contenido, v + 1)
        self.assertEqual(resultado.total, total)
        self.assertEqual(list(resultado.conceptos.values_list("pk", "importe")), originales)
        with self.assertRaises(ValidationError):
            actualizar_condiciones_pago(actor=self.actor, prefactura_id=pf.pk, version_esperada=v, datos=PPD)
        with self.assertRaises(PermissionDenied):
            actualizar_condiciones_pago(actor=self.otro, prefactura_id=pf.pk, version_esperada=v+1, datos=PPD)

class CondicionesVinculadaTests(TestCase):
    setUp = fixture.PrefacturacionVinculadaTests.setUp
    autorizar = fixture.PrefacturacionVinculadaTests.autorizar

    def test_preparacion_finaliza_y_edita_sin_duplicar(self):
        self.autorizar()
        CatalogoClaveSAT.objects.get_or_create(clave=self.clave_sat.clave, defaults={"descripcion": "Servicio de prueba"})
        selecciones = {str(d.pk): {"clave_sat": self.clave_sat.clave, "unidad_sat": self.unidad_sat.clave}
                       for d in self.cotizacion.detalles.filter(activo=True)}
        datos = dict(actor=self.facturador, cotizacion_id=self.cotizacion.pk,
                     configuracion_id=self.configuracion.pk, selecciones=selecciones, observaciones="")
        preparacion = guardar_preparacion(**datos, version_esperada=0)
        with self.assertRaises(ValidationError):
            finalizar_preparacion(actor=self.facturador, preparacion_id=preparacion.pk)
        preparacion = guardar_preparacion(**datos, version_esperada=preparacion.version_control, condiciones_pago=PPD)
        pf = finalizar_preparacion(actor=self.facturador, preparacion_id=preparacion.pk)
        self.assertEqual(pf.condiciones_pago, PPD)
        self.assertEqual(pf.total, self.cotizacion.total)
        originales = list(pf.conceptos.values_list("pk", "importe"))
        self.client.force_login(self.facturador)
        url = reverse("finanzas:prefactura_detalle", kwargs={"pk": pf.pk})
        respuesta = self.client.post(url, dict(PUE, version_contenido=pf.version_contenido))
        self.assertEqual(respuesta.status_code, 302)
        pf.refresh_from_db()
        self.assertEqual(pf.condiciones_pago, PUE)
        self.assertEqual(list(pf.conceptos.values_list("pk", "importe")), originales)
        self.assertEqual(pf.total, self.cotizacion.total)
        self.assertEqual(Prefactura.objects.count(), 1)
