from datetime import timedelta
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.finanzas.models import LoteCatalogoSAT, RegistroCatalogoSATStaging
from apps.finanzas.services.clave_sat_independiente import clave_vigente
from apps.finanzas.services.preparacion_vinculada import normalizar_captura
from apps.finanzas.services.prefacturas import actualizar_prefactura_borrador
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente
from apps.finanzas.tests import test_edicion_vinculada as fixture
from apps.ventas.models import CatalogoClaveSAT


class RespaldoIndependienteTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()

    def lote(self, tipo, codigo, sha, fecha=None):
        lote = LoteCatalogoSAT.objects.create(tipo=tipo, estado=LoteCatalogoSAT.Estado.PROMOVIDO,
            archivo='test/catalogo.csv', nombre_archivo='catalogo.csv', sha256=sha * 64,
            origen_url='https://example.invalid/catalogo', version_fuente='TEST',
            fecha_publicacion=fecha or timezone.localdate(), cargado_por=self.actor)
        fila = RegistroCatalogoSATStaging.objects.create(lote=lote, numero_fila=1,
            clave=codigo, descripcion='Descripción de lote de prueba')
        return lote, fila

    def test_documento_legado_no_recibe_respaldo_inventado(self):
        pf = self.crear()
        self.assertEqual(pf.conceptos.get().respaldo_catalogos_sat, {})
        self.lote(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, self.clave_sat.clave, 'a')
        self.assertEqual(pf.conceptos.get().respaldo_catalogos_sat, {})

    def test_snapshot_de_ambos_catalogos_no_depende_de_maestros_mutables(self):
        lote, fila = self.lote(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, self.clave_sat.clave, 'a')
        unidad, _ = self.lote(LoteCatalogoSAT.Tipo.CLAVE_UNIDAD, self.unidad_sat.clave, 'b')
        pf = self.crear()
        respaldo = pf.conceptos.get().respaldo_catalogos_sat
        self.assertEqual(respaldo['producto_servicio']['lote_id'], lote.pk)
        self.assertEqual(respaldo['producto_servicio']['registro_id'], fila.pk)
        self.assertEqual(respaldo['producto_servicio']['sha256'], 'a' * 64)
        self.assertEqual(respaldo['unidad']['lote_id'], unidad.pk)
        RegistroCatalogoSATStaging.objects.filter(pk=fila.pk).update(descripcion='Cambio posterior')
        self.assertEqual(pf.conceptos.get().respaldo_catalogos_sat, respaldo)

    def test_lote_promovido_prevalece_sobre_catalogo_amplio(self):
        CatalogoClaveSAT.objects.create(clave='12345678', descripcion='Solo legado')
        self.lote(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, self.clave_sat.clave, 'a')
        self.assertIsNone(clave_vigente('12345678'))
        self.client.force_login(self.actor)
        for origen in ('independiente', 'vinculada'):
            r = self.client.get(reverse('finanzas:buscar_claves_sat'), {'q':'12345678', 'origen':origen})
            self.assertEqual(r.json()['results'], [])
        with self.assertRaises(ValidationError):
            self.crear(conceptos=[self.concepto(clave_sat_catalogo_id=None, codigo_clave_sat='12345678')])

    def test_lote_futuro_y_registro_vencido(self):
        hoy = timezone.localdate()
        _, fila = self.lote(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, self.clave_sat.clave, 'a')
        self.lote(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, '12345678', 'b', hoy + timedelta(days=1))
        self.assertIsNotNone(clave_vigente(self.clave_sat.clave))
        RegistroCatalogoSATStaging.objects.filter(pk=fila.pk).update(fecha_fin_vigencia=hoy-timedelta(days=1))
        self.assertIsNone(clave_vigente(self.clave_sat.clave))

    def test_edicion_explicita_incorpora_respaldo_sin_duplicar(self):
        pf = self.crear()
        self.lote(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, self.clave_sat.clave, 'a')
        resultado = actualizar_prefactura_borrador(actor=self.actor, prefactura_id=pf.pk,
            configuracion_id=self.configuracion.pk, conceptos=[self.concepto()],
            observaciones=pf.observaciones, version_esperada=pf.version_contenido)
        self.assertEqual(resultado.pk, pf.pk)
        self.assertEqual(resultado.total, pf.total)
        self.assertEqual(resultado.version_contenido, pf.version_contenido+1)
        self.assertIn('producto_servicio', resultado.conceptos.get().respaldo_catalogos_sat)


class RespaldoVinculadoTests(TestCase):
    setUp = fixture.EdicionVinculadaTests.setUp
    autorizar = fixture.EdicionVinculadaTests.autorizar
    preparar = fixture.EdicionVinculadaTests.preparar

    def test_vinculada_conserva_lotes_y_rechaza_clave_fuera_de_lote(self):
        pf = self.preparar()
        for concepto in pf.conceptos.all():
            self.assertEqual(concepto.respaldo_catalogos_sat['producto_servicio']['lote_id'], self.lote_clave.pk)
            self.assertEqual(concepto.respaldo_catalogos_sat['unidad']['lote_id'], self.lote_unidad.pk)
        self.assertEqual(pf.total, self.cotizacion.total)
        CatalogoClaveSAT.objects.create(clave='12345678', descripcion='Solo legado')
        detalles = list(self.cotizacion.detalles.filter(activo=True))
        with self.assertRaises(ValidationError):
            normalizar_captura(detalles, {f'clave_{detalles[0].pk}':'12345678'})
