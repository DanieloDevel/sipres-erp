from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from apps.finanzas.models import PreparacionPrefacturaVinculada, Prefactura
from apps.finanzas.services.preparacion_vinculada import (
    guardar_preparacion, finalizar_preparacion, leer_preparacion,
)
from apps.finanzas.tests.test_prefacturacion_vinculada import PrefacturacionVinculadaTests as Fixture
from apps.ventas.models import Cotizacion


class PreparacionesRC1C2Tests(TestCase):
    setUp = Fixture.setUp
    autorizar = Fixture.autorizar

    def guardar(self):
        self.autorizar()
        selecciones = {str(d.pk): {"clave_sat": "", "unidad_sat": ""}
                       for d in self.cotizacion.detalles.filter(activo=True)}
        return guardar_preparacion(actor=self.facturador, cotizacion_id=self.cotizacion.pk,
            configuracion_id=self.configuracion.pk, selecciones=selecciones,
            observaciones="Historial de prueba", version_esperada=0)

    def reemplazar(self):
        return Cotizacion.objects.create(consecutivo=self.cotizacion.consecutivo,
            version=2, expediente=self.expediente, cliente=self.cliente,
            asunto="Versión posterior", estado=Cotizacion.EstadoCotizacion.BORRADOR, activo=True)

    def test_version_reemplazada_bloquea_guardado_y_finalizacion(self):
        p = self.guardar(); self.reemplazar()
        with self.assertRaises(ValidationError):
            guardar_preparacion(actor=self.facturador, cotizacion_id=self.cotizacion.pk,
                configuracion_id=self.configuracion.pk, selecciones=p.selecciones_fiscales,
                observaciones="No modificar", version_esperada=p.version_control)
        with self.assertRaises(ValidationError):
            finalizar_preparacion(actor=self.facturador, preparacion_id=p.pk)
        with self.assertRaises(ValidationError):
            leer_preparacion(actor=self.facturador, cotizacion=self.cotizacion)
        anterior = PreparacionPrefacturaVinculada.objects.get(pk=p.pk)
        self.assertEqual(anterior.observaciones, "Historial de prueba")
        self.assertEqual(anterior.version_control, p.version_control)
        self.assertEqual(anterior.selecciones_fiscales, p.selecciones_fiscales)
        self.assertFalse(Prefactura.objects.exists())

    def test_bandeja_historica_y_pdf_bloqueado(self):
        p = self.guardar(); self.reemplazar()
        self.client.force_login(self.facturador)
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertContains(respuesta, "Obsoleta")
        self.assertContains(respuesta, "Histórico sin edición")
        self.assertEqual(respuesta.context["total_obsoletas"], 1)
        self.assertEqual(respuesta.context["total_borradores"], 0)
        url = reverse("finanzas:prefactura_vinculada_borrador_pdf", args=[p.pk])
        self.assertNotContains(respuesta, url)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_nueva_version_no_hereda_avance(self):
        p = self.guardar(); nueva = self.reemplazar()
        self.assertIsNone(leer_preparacion(actor=self.facturador, cotizacion=nueva))
        self.assertFalse(PreparacionPrefacturaVinculada.objects.filter(cotizacion=nueva).exists())
        self.assertTrue(PreparacionPrefacturaVinculada.objects.filter(pk=p.pk).exists())

    def test_inactiva_no_es_borrador_operativo(self):
        p = self.guardar()
        Cotizacion.objects.filter(pk=self.cotizacion.pk).update(activo=False)
        self.client.force_login(self.facturador)
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertContains(respuesta, "La cotización ya no está activa y aceptada.")
        self.assertEqual(respuesta.context["total_obsoletas"], 1)
        self.assertEqual(self.client.get(reverse("finanzas:prefactura_vinculada_borrador_pdf", args=[p.pk])).status_code, 404)
