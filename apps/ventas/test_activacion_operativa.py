from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.ventas.models import (
    Cliente,
    ControlAnticipoCotizacion,
    Cotizacion,
    ExpedienteServicio,
    SolicitudInicioOperacion,
    RequisicionMaterialVenta,
)
from apps.almacen.models import PreparacionServicioAlmacen, ReservaMaterialAlmacen
from apps.ventas.services.activacion_operativa import (
    decidir_inicio_excepcional,
    operacion_habilitada,
)
from apps.ventas.services.pagos import registrar_pago_cotizacion


class ActivacionOperativaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="ventas-pagos")
        self.direccion = get_user_model().objects.create_user(username="direccion-decide")
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente operativo")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio",
            requiere_site_survey=False,
            creado_por=self.usuario,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Servicio de prueba",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            total=Decimal("1000.00"),
            creada_por=self.usuario,
        )
        self.control = ControlAnticipoCotizacion.objects.create(
            cotizacion=self.cotizacion,
            porcentaje_requerido=Decimal("40.00"),
            monto_requerido=Decimal("400.00"),
        )

    def pagar(self, monto):
        return registrar_pago_cotizacion(
            self.cotizacion.pk,
            self.usuario,
            Decimal(monto),
            timezone.localdate(),
            "Transferencia",
            f"ACTIVACION-{monto}",
        )

    def test_pago_insuficiente_crea_una_sola_solicitud(self):
        self.pagar("100.00")
        self.pagar("50.00")
        solicitud = SolicitudInicioOperacion.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(solicitud.estado, solicitud.Estado.PENDIENTE)
        self.assertEqual(SolicitudInicioOperacion.objects.count(), 1)
        self.cotizacion.refresh_from_db()
        self.assertIsNone(self.cotizacion.fecha_envio_proyectos)
        self.assertFalse(RequisicionMaterialVenta.objects.exists())
        self.assertFalse(PreparacionServicioAlmacen.objects.exists())
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())

    def test_pagos_acumulados_activan_una_sola_vez_y_superan_solicitud(self):
        self.pagar("150.00")
        self.pagar("250.00")
        self.cotizacion.refresh_from_db()
        solicitud = SolicitudInicioOperacion.objects.get(cotizacion=self.cotizacion)
        self.assertIsNotNone(self.cotizacion.fecha_envio_proyectos)
        self.assertEqual(solicitud.estado, solicitud.Estado.SUPERADA)
        requisicion = RequisicionMaterialVenta.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(requisicion.estado, requisicion.EstadoRequisicion.ENVIADA_ALMACEN)
        self.assertEqual(requisicion.preparaciones_almacen.count(), 1)
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        fecha = self.cotizacion.fecha_envio_proyectos
        self.pagar("10.00")
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.fecha_envio_proyectos, fecha)
        self.assertEqual(RequisicionMaterialVenta.objects.count(), 1)
        self.assertEqual(PreparacionServicioAlmacen.objects.count(), 1)

    def test_direccion_autoriza_excepcion_con_motivo(self):
        self.pagar("100.00")
        solicitud = SolicitudInicioOperacion.objects.get(cotizacion=self.cotizacion)
        decidir_inicio_excepcional(solicitud.pk, self.direccion, "AUTORIZAR", "Cliente institucional.")
        solicitud.refresh_from_db()
        self.cotizacion.refresh_from_db()
        self.assertEqual(solicitud.estado, solicitud.Estado.AUTORIZADA)
        self.assertEqual(solicitud.decidida_por, self.direccion)
        self.assertTrue(operacion_habilitada(self.cotizacion))
        self.assertEqual(RequisicionMaterialVenta.objects.filter(cotizacion=self.cotizacion).count(), 1)

    def test_direccion_rechaza_y_no_activa(self):
        self.pagar("100.00")
        solicitud = SolicitudInicioOperacion.objects.get(cotizacion=self.cotizacion)
        decidir_inicio_excepcional(solicitud.pk, self.direccion, "RECHAZAR", "Anticipo indispensable.")
        self.cotizacion.refresh_from_db()
        self.assertFalse(operacion_habilitada(self.cotizacion))
        self.assertIsNone(self.cotizacion.fecha_envio_proyectos)
        self.assertFalse(RequisicionMaterialVenta.objects.exists())

    def test_rechazo_no_impide_activacion_posterior_por_pago_completo(self):
        self.pagar("100.00")
        solicitud = SolicitudInicioOperacion.objects.get(cotizacion=self.cotizacion)
        decidir_inicio_excepcional(solicitud.pk, self.direccion, "RECHAZAR", "Esperar anticipo")
        self.pagar("300.00")
        self.cotizacion.refresh_from_db()
        solicitud.refresh_from_db()
        self.assertIsNotNone(self.cotizacion.fecha_envio_proyectos)
        self.assertEqual(solicitud.estado, solicitud.Estado.RECHAZADA)
        self.assertEqual(RequisicionMaterialVenta.objects.count(), 1)

    def test_decision_exige_motivo_y_es_idempotente(self):
        self.pagar("100.00")
        solicitud = SolicitudInicioOperacion.objects.get(cotizacion=self.cotizacion)
        with self.assertRaises(ValidationError):
            decidir_inicio_excepcional(solicitud.pk, self.direccion, "AUTORIZAR", "")
        decidir_inicio_excepcional(solicitud.pk, self.direccion, "RECHAZAR", "No procede")
        with self.assertRaises(ValidationError):
            decidir_inicio_excepcional(solicitud.pk, self.direccion, "AUTORIZAR", "Segundo intento")

    def test_umbral_no_es_setenta_por_ciento_universal(self):
        self.pagar("400.00")
        self.cotizacion.refresh_from_db()
        self.assertIsNotNone(self.cotizacion.fecha_envio_proyectos)
        self.assertEqual(RequisicionMaterialVenta.objects.filter(cotizacion=self.cotizacion).count(), 1)

    def test_cero_sin_condicion_explicita_no_activa(self):
        self.control.monto_requerido = Decimal("0.00")
        self.control.porcentaje_requerido = Decimal("0.00")
        self.control.save()
        self.pagar("10.00")
        self.cotizacion.refresh_from_db()
        self.assertIsNone(self.cotizacion.fecha_envio_proyectos)
