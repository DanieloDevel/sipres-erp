from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.ventas.models import Cliente, Cotizacion, CotizacionDetalle, ExpedienteServicio


class AutorizacionCotizacionUiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="autorizacion-ui",
            password="prueba",
            email="autorizacion-ui@test.local",
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente interfaz")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio para revisar interfaz",
            cotizador_responsable=cls.usuario,
        )
        base = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente, expediente=cls.expediente,
            asunto="Cotización base", estado=Cotizacion.EstadoCotizacion.RECHAZADA,
        )
        cls.cotizacion = Cotizacion.objects.create(
            consecutivo=base.consecutivo,
            version=2,
            cliente=cls.cliente,
            expediente=cls.expediente,
            asunto="Cotización para interfaz",
            estado=Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        )
        CotizacionDetalle.objects.create(
            cotizacion=cls.cotizacion,
            partida=1,
            nombre_concepto="Equipo de prueba",
            descripcion="Descripción comercial",
            cantidad=2,
            unidad="PZA",
            costo_unitario=100,
            precio_unitario=150,
            importe=300,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def comprobar_pantalla(self, url, titulo, descripcion, accion, contexto):
        respuesta = self.client.get(f"{url}?embed=1")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, titulo)
        self.assertContains(respuesta, descripcion)
        self.assertContains(respuesta, "PDF de revisión interna")
        self.assertContains(respuesta, "PDF de cotización (cliente)")
        self.assertContains(
            respuesta,
            reverse("ventas:cotizacion_revision_pdf", args=[self.cotizacion.pk]),
        )
        self.assertContains(
            respuesta,
            reverse("ventas:cotizacion_pdf", args=[self.cotizacion.pk]),
        )
        self.assertContains(respuesta, accion)
        self.assertContains(respuesta, 'data-sipres-confirm="true"', count=2)
        self.assertContains(respuesta, 'data-confirm-title="Solicitar corrección"')
        self.assertContains(respuesta, 'data-confirm-button="Solicitar corrección"')
        self.assertContains(respuesta, 'data-confirm-input-required="true"')
        self.assertContains(respuesta, contexto)
        self.assertContains(respuesta, "Equipo de prueba")
        self.assertContains(respuesta, "Revisión Ventas")
        self.assertContains(respuesta, "Revisión Proyectos")
        self.assertContains(respuesta, "Revisión Dirección")

    def test_ventas_usa_diseño_compartido(self):
        self.comprobar_pantalla(
            reverse("ventas:cotizacion_revision_ventas_detail", args=[self.cotizacion.pk]),
            "AUTORIZACIÓN DE VENTAS",
            "Revisión comercial de la cotización",
            "Enviar a autorización/revisión",
            "La cotización pasará a Proyectos para su revisión.",
        )

    def test_proyectos_usa_diseño_compartido(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS
        self.cotizacion.save(update_fields=["estado"])
        self.comprobar_pantalla(
            reverse("proyectos:cotizacion_revision_detail", args=[self.cotizacion.pk]),
            "AUTORIZACIÓN DE PROYECTOS",
            "Revisión técnica de la cotización",
            "Enviar a autorización/revisión",
            "La cotización pasará a Dirección para su revisión.",
        )

    def test_direccion_usa_diseño_compartido(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION
        self.cotizacion.save(update_fields=["estado"])
        self.comprobar_pantalla(
            reverse("direccion:autorizaciones_cotizacion_detail", args=[self.cotizacion.pk]),
            "AUTORIZACIÓN DE DIRECCIÓN",
            "Revisión final de rentabilidad y autorización",
            "Autorizar cotización",
            "La cotización quedará autorizada y continuará con el flujo posterior correspondiente.",
        )
