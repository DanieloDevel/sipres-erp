from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import PreparacionServicioAlmacen
from apps.ventas.models import (
    Cliente, ConceptoAdicionalServicio, ControlAnticipoCotizacion, Cotizacion,
    ExpedienteServicio, RequisicionMaterialVenta,
)
from apps.ventas.services.adicionales import (
    importar_concepto_adicional,
    registrar_servicio_adicional,
    saldo_concepto,
)
from apps.ventas.services.pagos import registrar_pago_cotizacion


class AdicionalesServicioTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="ventas-adicionales")
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente adicionales")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente, descripcion_solicitud="Servicio ejecutado", creado_por=self.usuario
        )
        self.original = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente, cliente=self.cliente, asunto="Original",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA, creada_por=self.usuario,
        )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=self.original, expediente=self.expediente, cliente=self.cliente
        )
        self.preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion, numero_visita=1
        )
        self.concepto = ConceptoAdicionalServicio.objects.create(
            expediente=self.expediente, cotizacion_original=self.original,
            preparacion=self.preparacion, tipo=ConceptoAdicionalServicio.Tipo.SERVICIO,
            descripcion="Configuración adicional", cantidad=Decimal("5"), unidad="SERV",
            estado_proyectos=ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS,
        )

    def adicional(self, asunto="Adicional", **extra):
        campos = dict(
            expediente=self.expediente, cliente=self.cliente, asunto=asunto,
            tipo_cotizacion=Cotizacion.TipoCotizacion.ADICIONAL,
            cotizacion_original=self.original, creada_por=self.usuario, **extra
        )
        if campos.get("version", 1) > 1:
            # Las versiones posteriores conservan el folio base utilizado.
            return Cotizacion.objects.create(**campos)
        return crear_cotizacion_con_folio_prueba(**campos)

    def test_varias_adicionales_consumen_un_saldo_global_sin_duplicar(self):
        primera, segunda = self.adicional("A1"), self.adicional("A2")
        importar_concepto_adicional(
            cotizacion_id=primera.pk, concepto_id=self.concepto.pk,
            cantidad="2", usuario=self.usuario, sin_costo=True,
        )
        importar_concepto_adicional(
            cotizacion_id=segunda.pk, concepto_id=self.concepto.pk,
            cantidad="3", usuario=self.usuario, sin_costo=False,
        )
        self.assertEqual(saldo_concepto(self.concepto), Decimal("0"))
        with self.assertRaises(ValidationError):
            importar_concepto_adicional(
                cotizacion_id=segunda.pk, concepto_id=self.concepto.pk,
                cantidad="1", usuario=self.usuario,
            )

    def test_rechazo_v1_no_reabre_fuente_para_v2(self):
        v1 = self.adicional("A1")
        importar_concepto_adicional(
            cotizacion_id=v1.pk, concepto_id=self.concepto.pk,
            cantidad="5", usuario=self.usuario,
        )
        v1.estado = Cotizacion.EstadoCotizacion.RECHAZADA
        v1.save(update_fields=["estado"])
        self.adicional("A1 V2", consecutivo=v1.consecutivo, version=2)
        self.assertEqual(saldo_concepto(self.concepto), Decimal("0"))

    def test_cancelacion_comercial_libera_saldo(self):
        adicional = self.adicional()
        importar_concepto_adicional(
            cotizacion_id=adicional.pk, concepto_id=self.concepto.pk,
            cantidad="5", usuario=self.usuario,
        )
        adicional.estado = Cotizacion.EstadoCotizacion.CANCELADA
        adicional.save(update_fields=["estado"])
        self.assertEqual(saldo_concepto(self.concepto), Decimal("5"))

    def test_pago_adicional_no_genera_requisicion_ni_preparacion(self):
        adicional = self.adicional(estado=Cotizacion.EstadoCotizacion.ACEPTADA, total=Decimal("100"))
        ControlAnticipoCotizacion.objects.create(
            cotizacion=adicional, porcentaje_requerido=Decimal("100"),
            monto_requerido=Decimal("100"),
        )
        registrar_pago_cotizacion(
            adicional.pk, self.usuario, Decimal("100"), timezone.localdate(),
            "Transferencia", "ADICIONAL-PAGADO",
        )
        adicional.refresh_from_db()
        self.assertIsNone(adicional.fecha_envio_proyectos)
        self.assertFalse(RequisicionMaterialVenta.objects.filter(cotizacion=adicional).exists())
        self.assertEqual(PreparacionServicioAlmacen.objects.count(), 1)

    def test_endpoint_importacion_exige_permiso_ventas_editar(self):
        adicional = self.adicional()
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_adicional_importar", args=[adicional.pk, self.concepto.pk]),
            {"cantidad": "1"},
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(saldo_concepto(self.concepto), Decimal("5"))

    def test_no_registra_servicio_adicional_en_expediente_cerrado(self):
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado", "actualizado_en"])
        existentes = ConceptoAdicionalServicio.objects.count()

        with self.assertRaisesMessage(
            ValidationError,
            "No se pueden registrar servicios adicionales en un expediente cerrado.",
        ):
            registrar_servicio_adicional(
                preparacion_id=self.preparacion.pk,
                descripcion="Servicio reportado fuera de tiempo",
                cantidad="1",
                unidad="SERV",
                usuario=self.usuario,
            )

        self.assertEqual(ConceptoAdicionalServicio.objects.count(), existentes)
