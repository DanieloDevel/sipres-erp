from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from apps.proyectos.services.requisiciones import cotizacion_detalle_es_material
from apps.ventas.forms import CotizacionDetalleManualForm
from apps.ventas.models import Cliente, Cotizacion, CotizacionDetalle, ExpedienteServicio
from apps.ventas.services.cotizacion_validator import (
    cotizacion_admite_total_cero,
    validar_cotizacion,
)


class ServiciosSinCostoCotizacionTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="cotizador-sin-costo",
            email="sin-costo@example.com",
            password="prueba",
        )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente sin costo")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Trabajo adicional en sitio",
            requiere_site_survey=False,
            cotizador_responsable=self.usuario,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización adicional",
            creada_por=self.usuario,
        )
        self.client.force_login(self.usuario)

    def crear_servicio(self, **cambios):
        datos = {
            "cotizacion": self.cotizacion,
            "partida": 1,
            "tipo": CotizacionDetalle.TipoConcepto.SERVICIO,
            "cantidad": Decimal("1.00"),
            "nombre_concepto": "Configuración adicional",
            "descripcion": "Configuración realizada durante el servicio",
            "unidad": "SERV",
            "clave_sat": "81111800",
            "unidad_sat": "E48",
            "costo_unitario": Decimal("250.00"),
            "porcentaje_ganancia": Decimal("35.00"),
            "sin_costo_adicional": True,
        }
        datos.update(cambios)
        return CotizacionDetalle.objects.create(**datos)

    def test_servicio_marcado_se_persiste_con_precio_e_importes_en_cero(self):
        detalle = self.crear_servicio(cantidad=Decimal("2.00"))
        self.cotizacion.recalcular_totales()

        self.assertEqual(detalle.precio_unitario, Decimal("0.00"))
        self.assertEqual(detalle.importe, Decimal("0.00"))
        self.assertEqual(self.cotizacion.subtotal, Decimal("0.00"))
        self.assertEqual(self.cotizacion.iva, Decimal("0.00"))
        self.assertEqual(self.cotizacion.total, Decimal("0.00"))
        self.assertEqual(self.cotizacion.costo_total, Decimal("500.00"))
        self.assertTrue(cotizacion_admite_total_cero(self.cotizacion))
        codigos = {item["codigo"] for item in validar_cotizacion(self.cotizacion)["errores"]}
        self.assertNotIn("PRECIO_CERO", codigos)

    def test_precio_cero_no_explicito_y_material_siguen_bloqueados(self):
        servicio = self.crear_servicio(sin_costo_adicional=False, costo_unitario=0)
        codigos = {item["codigo"] for item in validar_cotizacion(self.cotizacion)["errores"]}
        self.assertIn("PRECIO_CERO", codigos)

        servicio.delete()
        material = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad=1,
            descripcion="Material de prueba",
            unidad="PZA",
            clave_sat="26121600",
            unidad_sat="H87",
            costo_unitario=100,
            porcentaje_ganancia=10,
            sin_costo_adicional=True,
        )
        self.assertGreater(material.precio_unitario, 0)
        codigos = {item["codigo"] for item in validar_cotizacion(self.cotizacion)["errores"]}
        self.assertIn("SIN_COSTO_TIPO_INVALIDO", codigos)
        self.assertTrue(cotizacion_detalle_es_material(material))

    def test_formulario_exige_cantidad_descripcion_y_tipo_servicio(self):
        base = {
            "tipo": "SERVICIO",
            "cantidad": "1",
            "descripcion": "Ajuste sin cargo",
            "unidad": "SERV",
            "clave_sat": "81111800",
            "unidad_sat": "E48",
            "costo_unitario": "0",
            "porcentaje_ganancia": "0",
            "sin_costo_adicional": "on",
        }
        self.assertTrue(CotizacionDetalleManualForm(base).is_valid())
        self.assertFalse(CotizacionDetalleManualForm({**base, "cantidad": "0"}).is_valid())
        self.assertFalse(CotizacionDetalleManualForm({**base, "descripcion": ""}).is_valid())
        material = CotizacionDetalleManualForm({**base, "tipo": "MATERIAL"})
        self.assertFalse(material.is_valid())
        self.assertIn("sin_costo_adicional", material.errors)

    def test_combinacion_solo_cobra_material(self):
        self.crear_servicio()
        material = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=2,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad=Decimal("2.00"),
            descripcion="Conector adicional",
            unidad="PZA",
            clave_sat="39121400",
            unidad_sat="H87",
            costo_unitario=Decimal("100.00"),
            porcentaje_ganancia=Decimal("25.00"),
        )
        self.cotizacion.recalcular_totales()
        self.assertEqual(material.importe, Decimal("250.0000"))
        self.assertEqual(self.cotizacion.subtotal, Decimal("250.00"))
        self.assertEqual(self.cotizacion.iva, Decimal("40.00"))
        self.assertEqual(self.cotizacion.total, Decimal("290.00"))
        self.assertFalse(cotizacion_admite_total_cero(self.cotizacion))

    def test_cotizacion_total_cero_puede_enviarse_al_flujo_normal(self):
        self.crear_servicio(costo_unitario=0)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_enviar_revision", args=[self.cotizacion.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        self.cotizacion.refresh_from_db()
        self.assertEqual(
            self.cotizacion.estado,
            Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        )

    def test_editor_detalle_historial_y_pdf_identifican_sin_costo(self):
        detalle = self.crear_servicio()
        detalle_html = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        ).content.decode()
        self.assertIn("Sin costo adicional", detalle_html)

        pdf_html = render_to_string(
            "ventas/cotizaciones/pdf/cotizacion_pdf.html",
            {"cotizacion": self.cotizacion, "detalles": [detalle]},
        )
        revision_html = render_to_string(
            "ventas/cotizaciones/pdf/cotizacion_revision_pdf.html",
            {
                "cotizacion": self.cotizacion,
                "detalles": [detalle],
                "costo_subtotal": Decimal("250.00"),
                "costo_iva": Decimal("40.00"),
                "costo_total_con_iva": Decimal("290.00"),
                "ganancia_con_iva": Decimal("-290.00"),
            },
        )
        self.assertIn("Sin costo adicional", pdf_html)
        self.assertIn("Sin costo adicional", revision_html)
