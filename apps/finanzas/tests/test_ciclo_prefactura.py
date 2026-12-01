from django.test import TestCase
from django.urls import reverse
from apps.finanzas.models import Prefactura
from apps.finanzas.services.formato_pdf_facturacion import documento_prefactura
from . import test_prefacturas as fixture

PAGO = {"metodo_pago": "PUE", "forma_pago": "03", "uso_cfdi": "S01"}

class CicloPrefacturaTests(fixture.BasePrefacturaIndependiente, TestCase):
    _datos_formulario_http = fixture.PrefacturaIndependienteTests._datos_formulario_http

    def setUp(self):
        self.crear_contexto()
        self.client.force_login(self.actor)

    def test_acciones_y_finalizacion_directa(self):
        url = reverse("finanzas:prefactura_nueva")
        respuesta = self.client.get(url)
        for texto in ("Guardar borrador", "Guardar y ver PDF preliminar", "Completar prefactura"):
            self.assertContains(respuesta, texto)
        datos = dict(self._datos_formulario_http(), accion="finalizar", **PAGO)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        pf = Prefactura.objects.get()
        self.assertTrue(pf.lista_revision)
        self.assertEqual(pf.estado_revision, "Prefactura")
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_incompleta_no_finaliza_y_pdf_guarda_borrador(self):
        url = reverse("finanzas:prefactura_nueva")
        datos = self._datos_formulario_http()
        self.assertContains(self.client.post(url, dict(datos, accion="finalizar")), "Completa método de pago")
        self.assertFalse(Prefactura.objects.exists())
        respuesta = self.client.post(url, dict(datos, accion="pdf"))
        pf = Prefactura.objects.get()
        self.assertRedirects(respuesta, reverse("finanzas:prefactura_pdf", args=[pf.pk]), fetch_redirect_response=False)
        self.assertFalse(pf.lista_revision)
        self.assertIn("BORRADOR", documento_prefactura(pf, pf.conceptos.all())["marca"])

    def test_completar_y_editar_mismo_folio(self):
        pf = self.crear()
        url = reverse("finanzas:prefactura_editar", args=[pf.pk])
        def datos(**extras):
            return dict(self._datos_formulario_http(initial_forms=1, clave=pf.clave_idempotencia, version=pf.version_contenido), **PAGO, **extras)
        self.assertEqual(self.client.post(url, datos(accion="finalizar")).status_code, 302)
        pf.refresh_from_db()
        self.assertTrue(pf.lista_revision)
        self.assertEqual(pf.version_contenido, 2)
        self.assertContains(self.client.get(url), "Guardar cambios de prefactura")
        self.assertEqual(self.client.post(url, datos(accion="guardar")).status_code, 302)
        pf.refresh_from_db()
        self.assertTrue(pf.lista_revision)
        self.assertEqual(Prefactura.objects.count(), 1)
        self.assertEqual(pf.conceptos.count(), 1)
        self.assertEqual(str(pf.total), "232.00")
