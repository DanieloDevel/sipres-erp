import uuid
from django.test import TestCase
from django.core.exceptions import PermissionDenied
from apps.finanzas.services.cfdi_nucleo import ErrorFiscal
from apps.finanzas.services.cfdi_preparacion import preparar_desde_prefactura
from apps.finanzas.services.prefacturas import crear_prefactura_independiente
from apps.finanzas.services.receptores import versionar_datos_fiscales_cliente
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente

class PreparacionCFDIIntegracionTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()
    def crear_completa(self):
        versionar_datos_fiscales_cliente(actor=self.actor,cliente_id=self.cliente.pk,datos={'rfc':'BBB010101BBB','razon_social':'RECEPTOR DE PRUEBA','regimen_fiscal':'601','codigo_postal_fiscal':'91000','domicilio_fiscal':'Prueba','correo_facturacion':'fiscal@example.invalid'},motivo='Prueba RC2')
        return crear_prefactura_independiente(actor=self.actor,cliente_id=self.cliente.pk,area_id=self.area.pk,configuracion_id=self.configuracion.pk,conceptos=[self.concepto()],clave_idempotencia=uuid.uuid4(),condiciones_pago={'metodo_pago':'PUE','forma_pago':'03','uso_cfdi':'G03'},completar=True)
    def test_preparacion_desde_modelo(self):
        pf = self.crear_completa()
        doc = preparar_desde_prefactura(actor=self.actor,prefactura_id=pf.pk,version_esperada=pf.version_contenido)
        self.assertEqual(doc.total,pf.total)
        self.assertEqual(doc.conceptos[0].clave,self.clave_sat.clave)
        pf.refresh_from_db()
        self.assertEqual(pf.version_contenido,doc.version)
    def test_permiso_y_alcance(self):
        pf = self.crear_completa()
        for actor in (self.otro,self.sin_permiso):
            with self.subTest(actor=actor.pk), self.assertRaises(PermissionDenied):
                preparar_desde_prefactura(actor=actor,prefactura_id=pf.pk,version_esperada=pf.version_contenido)
    def test_borrador_y_version(self):
        pf = self.crear()
        with self.assertRaises(ErrorFiscal):
            preparar_desde_prefactura(actor=self.actor,prefactura_id=pf.pk,version_esperada=pf.version_contenido)
        pf = self.crear_completa()
        with self.assertRaises(ErrorFiscal):
            preparar_desde_prefactura(actor=self.actor,prefactura_id=pf.pk,version_esperada=pf.version_contenido+1)
