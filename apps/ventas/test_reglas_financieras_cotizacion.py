from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    PrecioProductoCotizable,
    ProductoCotizable,
    SiteSurveyEntrada,
)
from apps.ventas.services.propuestas_site_survey import presentar_propuestas
from apps.ventas.views import construir_sugerencias_desde_site_survey


class ReglasFinancierasCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="finanzas-cotizacion", password="prueba"
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente financiero")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de reglas financieras",
            requiere_site_survey=False,
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cliente,
            expediente=expediente,
            asunto="Reglas financieras",
            creada_por=cls.usuario,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def detalle(self, *, partida, tipo, cantidad, costo, precio=0, margen=35):
        return CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=partida,
            tipo=tipo,
            cantidad=Decimal(str(cantidad)),
            nombre_concepto=f"Concepto {partida}",
            descripcion=f"Descripción {partida}",
            unidad="SERV" if tipo == CotizacionDetalle.TipoConcepto.SERVICIO else "PZA",
            costo_unitario=Decimal(str(costo)),
            precio_unitario=Decimal(str(precio)),
            porcentaje_ganancia=Decimal(str(margen)),
        )

    def test_ejemplo_comercial_calcula_utilidad_antes_de_iva(self):
        cable = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad="5",
            costo="2",
        )
        modem = self.detalle(
            partida=2,
            tipo=CotizacionDetalle.TipoConcepto.EQUIPO,
            cantidad="1",
            costo="250",
        )
        servicio = self.detalle(
            partida=3,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="1",
            costo="0",
            precio="100",
        )
        self.cotizacion.refresh_from_db()

        self.assertEqual(cable.precio_unitario, Decimal("2.70"))
        self.assertEqual(cable.importe, Decimal("13.50"))
        self.assertEqual(modem.precio_unitario, Decimal("337.50"))
        self.assertEqual(servicio.precio_unitario, Decimal("100.00"))
        self.assertEqual(servicio.porcentaje_ganancia, Decimal("0.00"))
        self.assertEqual(self.cotizacion.costo_total, Decimal("260.00"))
        self.assertEqual(self.cotizacion.subtotal, Decimal("451.00"))
        self.assertEqual(self.cotizacion.iva, Decimal("72.16"))
        self.assertEqual(self.cotizacion.total, Decimal("523.16"))
        self.assertEqual(self.cotizacion.ganancia_total, Decimal("191.00"))
        self.assertTrue(self.cotizacion.costos_directos_incompletos)

    def test_servicio_conserva_precio_manual_al_cambiar_costo(self):
        servicio = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="3",
            costo="20",
            precio="100",
        )
        self.assertEqual(servicio.precio_unitario, Decimal("100.00"))
        self.assertEqual(servicio.importe, Decimal("300.00"))

        servicio.costo_unitario = Decimal("75.00")
        servicio.porcentaje_ganancia = Decimal("80.00")
        servicio.save()
        servicio.refresh_from_db()
        self.assertEqual(servicio.precio_unitario, Decimal("100.00"))
        self.assertEqual(servicio.porcentaje_ganancia, Decimal("0.00"))
        self.assertEqual(servicio.importe, Decimal("300.00"))

    def test_cantidad_decimal_y_redondeo_monetario_de_servicio(self):
        servicio = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="1.25",
            costo="0",
            precio="99.99",
        )
        self.assertEqual(servicio.importe, Decimal("124.99"))

    def test_servicio_de_catalogo_usa_precio_venta_no_recargo(self):
        producto = ProductoCotizable.objects.create(
            nombre="Instalación",
            descripcion_cotizacion="Instalación técnica",
            tipo=ProductoCotizable.TipoConcepto.SERVICIO,
            unidad_cotizacion="SERV",
        )
        PrecioProductoCotizable.objects.create(
            producto=producto,
            costo=Decimal("40.00"),
            precio_unitario=Decimal("100.00"),
        )
        respuesta = self.client.post(
            reverse("ventas:cotizacion_agregar_producto", args=[self.cotizacion.pk]),
            {"producto_id": producto.pk, "cantidad": "3"},
        )
        self.assertEqual(respuesta.status_code, 302)
        detalle = self.cotizacion.detalles.get()
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))
        self.assertEqual(detalle.importe, Decimal("300.00"))
        self.assertEqual(detalle.costo_unitario, Decimal("40.00"))

    def test_edicion_masiva_acepta_precio_directo_de_servicio(self):
        servicio = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="1",
            costo="0",
            precio="80",
        )
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_detalles_guardar_cambios_ajax",
                args=[self.cotizacion.pk],
            ),
            data=(
                '{"detalles":[{"id":%d,"cantidad":"2.50",'
                '"costo_unitario":"0","precio_unitario":"120",'
                '"porcentaje_ganancia":"35","sin_costo_adicional":false}]}'
                % servicio.pk
            ),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 200)
        servicio.refresh_from_db()
        self.assertEqual(servicio.precio_unitario, Decimal("120.00"))
        self.assertEqual(servicio.porcentaje_ganancia, Decimal("0.00"))
        self.assertEqual(servicio.importe, Decimal("300.00"))

    def test_servicio_importado_desde_site_survey_usa_precio_directo(self):
        producto = ProductoCotizable.objects.create(
            nombre="Instalación especializada",
            descripcion_cotizacion="Instalación especializada",
            tipo=ProductoCotizable.TipoConcepto.SERVICIO,
            unidad_cotizacion="SERV",
        )
        PrecioProductoCotizable.objects.create(
            producto=producto,
            costo=Decimal("0.00"),
            precio_unitario=Decimal("100.00"),
        )
        site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="prueba-financiera",
            folio_externo="SS-FIN-001",
            titulo_proyecto="Proyecto financiero",
            cliente_nombre=self.cotizacion.cliente.nombre_comercial,
            cliente_vinculado=self.cotizacion.cliente,
            expediente=self.cotizacion.expediente,
            cotizacion=self.cotizacion,
            servicios_propuestos="3 SERV Instalación especializada",
        )
        propuestas = presentar_propuestas(
            site_survey=site_survey,
            cotizacion=self.cotizacion,
            sugerencias=construir_sugerencias_desde_site_survey(site_survey),
        )
        propuesta = next(
            item for item in propuestas if item["tipo_detectado"] == "SERVICIO"
        )
        respuesta = self.client.post(
            reverse(
                "ventas:site_survey_agregar_sugerencia_cotizacion",
                args=[site_survey.pk],
            ),
            {
                "cotizacion_id": self.cotizacion.pk,
                "clave": propuesta["clave"],
                "producto_id": producto.pk,
                "cantidad": "3",
                "unidad": "SERV",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        detalle = self.cotizacion.detalles.get()
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))
        self.assertEqual(detalle.importe, Decimal("300.00"))
        self.assertEqual(detalle.porcentaje_ganancia, Decimal("0.00"))

    def test_aplicar_margen_general_no_modifica_servicios(self):
        material = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad="1",
            costo="100",
            margen="10",
        )
        servicio = self.detalle(
            partida=2,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="1",
            costo="25",
            precio="90",
        )
        respuesta = self.client.post(
            reverse("ventas:cotizacion_configuracion_ajax", args=[self.cotizacion.pk]),
            {
                "asunto": self.cotizacion.asunto,
                "condicion_pago": self.cotizacion.condicion_pago,
                "membrete": self.cotizacion.membrete,
                "porcentaje_ganancia": "50",
                "iva_porcentaje": "16",
                "vigencia_dias_habiles": "10",
                "tiempo_entrega": "Programado",
                "condiciones_comerciales": "Condiciones",
                "aplicar_ganancia_partidas": "1",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        material.refresh_from_db()
        servicio.refresh_from_db()
        self.assertEqual(material.precio_unitario, Decimal("150.00"))
        self.assertEqual(servicio.precio_unitario, Decimal("90.00"))
        self.assertEqual(servicio.porcentaje_ganancia, Decimal("0.00"))

    def test_duplicacion_preserva_precio_directo_del_servicio(self):
        servicio = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="2",
            costo="0",
            precio="175",
        )
        respuesta = self.client.post(
            reverse("ventas:cotizacion_detalle_duplicar", args=[servicio.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        copia = self.cotizacion.detalles.exclude(pk=servicio.pk).get()
        self.assertEqual(copia.precio_unitario, Decimal("175.00"))
        self.assertEqual(copia.importe, Decimal("350.00"))

    def test_precio_cliente_es_solo_lectura_y_panel_gobierna_servicio(self):
        servicio = self.detalle(
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad="1",
            costo="0",
            precio="100",
        )
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        contenido = respuesta.content.decode()
        self.assertContains(respuesta, "Ganancia")
        self.assertContains(respuesta, "No aplica")
        self.assertEqual(contenido.count('name="precio_unitario"'), 1)
        self.assertContains(respuesta, "$100.00")
        self.assertIn('aria-label="Precio base del servicio"', contenido)
        self.assertNotIn('aria-label="Precio unitario de venta del servicio"', contenido)

    def test_alta_manual_interpreta_base_de_servicio_como_precio_no_costo(self):
        respuesta = self.client.post(
            reverse("ventas:cotizacion_agregar_manual", args=[self.cotizacion.pk]),
            {
                "tipo": CotizacionDetalle.TipoConcepto.SERVICIO,
                "cantidad": "3",
                "descripcion": "Instalación manual",
                "unidad": "SERV",
                "costo_unitario": "100",
                "porcentaje_ganancia": "35",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        detalle = self.cotizacion.detalles.get()
        self.assertEqual(detalle.costo_unitario, Decimal("0.00"))
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))
        self.assertEqual(detalle.importe, Decimal("300.00"))
