from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from apps.ventas.forms import CotizacionForm
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio


class MembretesCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="membretes-admin", password="prueba", email="membretes@test.local"
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente membretes")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio para probar membretes",
            requiere_site_survey=False,
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def crear_cotizacion(self, membrete=Cotizacion.Membrete.GDS, estado=None):
        return crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización con membrete",
            membrete=membrete,
            estado=estado or Cotizacion.EstadoCotizacion.BORRADOR,
        )

    def render_cliente(self, cotizacion):
        return render_to_string(
            "ventas/cotizaciones/pdf/cotizacion_pdf.html",
            {"cotizacion": cotizacion, "detalles": [], "contacto_principal": None, "direccion_principal": None},
        )

    def test_historicas_y_formulario_nuevo_utilizan_gds_por_defecto(self):
        cotizacion = self.crear_cotizacion()
        self.assertEqual(cotizacion.membrete, Cotizacion.Membrete.GDS)
        self.assertEqual(CotizacionForm().fields["membrete"].initial, Cotizacion.Membrete.GDS)

    def test_gds_conserva_ambos_logos_y_footer_actual(self):
        html = self.render_cliente(self.crear_cotizacion())
        self.assertIn("logo_gds.png", html)
        self.assertIn("logo_bits.png", html)
        self.assertIn("Grupo Desarrollador de Sistemas", html)
        self.assertNotIn("footer_osfra.png", html)

    def test_osfra_usa_solo_sus_recursos_y_suprime_footer_gds(self):
        html = self.render_cliente(self.crear_cotizacion(Cotizacion.Membrete.OSFRA))
        self.assertIn("logo_osfra.png", html)
        self.assertIn("footer_osfra.png", html)
        self.assertNotIn("logo_gds.png", html)
        self.assertNotIn("logo_bits.png", html)
        self.assertNotIn("ventas@gdsmx.com", html)

    def test_preview_y_revision_respetan_membrete_persistido(self):
        cotizacion = self.crear_cotizacion(Cotizacion.Membrete.OSFRA)
        preview = self.client.get(reverse("ventas:cotizacion_preview", args=[cotizacion.pk]))
        self.assertContains(preview, "logo_osfra.png")
        self.assertNotContains(preview, "logo_bits.png")
        revision = render_to_string(
            "ventas/cotizaciones/pdf/cotizacion_revision_pdf.html",
            {"cotizacion": cotizacion, "detalles": []},
        )
        self.assertIn("logo_osfra.png", revision)
        self.assertIn("footer_osfra.png", revision)
        self.assertNotIn("logo_gds.png", revision)

    def test_engranaje_actualiza_solo_la_cotizacion_editada(self):
        osfra = self.crear_cotizacion(Cotizacion.Membrete.OSFRA)
        gds = self.crear_cotizacion(Cotizacion.Membrete.GDS)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_configuracion_ajax", args=[gds.pk]),
            {
                "asunto": gds.asunto,
                "membrete": Cotizacion.Membrete.OSFRA,
                "condicion_pago": gds.condicion_pago,
                "porcentaje_ganancia": "35.00",
                "iva_porcentaje": "16.00",
                "vigencia_dias_habiles": "10",
                "tiempo_entrega": "Programado",
                "condiciones_comerciales": gds.condiciones_comerciales,
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        gds.refresh_from_db()
        osfra.refresh_from_db()
        self.assertEqual(gds.membrete, Cotizacion.Membrete.OSFRA)
        self.assertEqual(osfra.membrete, Cotizacion.Membrete.OSFRA)

    def test_nueva_version_conserva_membrete(self):
        original = self.crear_cotizacion(
            Cotizacion.Membrete.OSFRA, Cotizacion.EstadoCotizacion.RECHAZADA
        )
        respuesta = self.client.post(
            reverse("ventas:cotizacion_copiar_nueva_version", args=[original.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        nueva = Cotizacion.objects.exclude(pk=original.pk).get(consecutivo=original.consecutivo)
        self.assertEqual(nueva.membrete, Cotizacion.Membrete.OSFRA)
