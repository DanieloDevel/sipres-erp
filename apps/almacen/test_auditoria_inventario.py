from decimal import Decimal
import uuid
from unittest.mock import patch

from django.test import TestCase

from apps.sistema.models import EventoOperativo

from .models import ExistenciaAlmacen, MovimientoInventarioAlmacen
from .services.entradas_inventario import registrar_entrada_manual
from .services.movimientos_inventario import ajustar_inventario, trasladar_inventario
from .test_entradas_inventario import BaseEntradaInventario
from .test_movimientos_inventario import BaseMovimientosInventario


class AuditoriaEntradaInventarioTests(BaseEntradaInventario, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.crear_catalogos()

    def test_entrada_y_reintento_generan_un_solo_evento(self):
        clave = uuid.uuid4()
        self.entrada(clave_idempotencia=clave)
        self.entrada(clave_idempotencia=clave)
        eventos = EventoOperativo.objects.filter(accion="ENTRADA_MANUAL_INVENTARIO")
        self.assertEqual(eventos.count(), 1)
        evento = eventos.get()
        self.assertEqual(evento.referencias["producto_id"], self.producto.pk)
        self.assertNotIn("motivo", evento.metadatos)

    def test_fallo_de_auditoria_revierte_entrada_y_movimiento(self):
        with patch(
            "apps.almacen.services.entradas_inventario.registrar_evento_inventario",
            side_effect=RuntimeError("auditoría no disponible"),
        ), self.assertRaises(RuntimeError):
            self.entrada()
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())


class AuditoriaMovimientosInventarioTests(BaseMovimientosInventario, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.crear_datos()

    def test_ajustes_registran_delta_sin_motivo_libre(self):
        ajustar_inventario(
            existencia_id=self.existencia.pk, conteo_fisico="12", saldo_esperado="10",
            motivo="Texto privado de prueba", usuario=self.usuario,
            clave_idempotencia=uuid.uuid4(),
        )
        evento = EventoOperativo.objects.get(accion="AJUSTE_INVENTARIO")
        self.assertEqual(evento.metadatos["delta"], "2.000")
        self.assertNotIn("Texto privado", str(evento.metadatos))

    def test_traslado_crea_un_evento_resumen_no_dos(self):
        clave = uuid.uuid4()
        trasladar_inventario(
            existencia_origen_id=self.existencia.pk,
            ubicacion_destino_id=self.destino_ubicacion.pk,
            cantidad="4", saldo_esperado="10", motivo="Reorganización",
            usuario=self.usuario, clave_idempotencia=clave,
        )
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 2)
        self.assertEqual(
            EventoOperativo.objects.filter(accion="TRASLADO_INVENTARIO").count(), 1
        )

    def test_traslado_oculto_registra_visibilidad_correlacionada(self):
        self.existencia.cantidad_reservada = Decimal("0")
        self.existencia.save(update_fields=["cantidad_reservada", "cantidad_disponible"])
        trasladar_inventario(
            existencia_origen_id=self.existencia.pk,
            ubicacion_destino_id=self.destino_ubicacion.pk,
            cantidad="10", saldo_esperado="10", motivo="Vaciar",
            usuario=self.usuario, clave_idempotencia=uuid.uuid4(),
            ocultar_origen_vacio=True,
        )
        traslado = EventoOperativo.objects.get(accion="TRASLADO_INVENTARIO")
        visibilidad = EventoOperativo.objects.get(accion="POSICION_VISIBILIDAD_CAMBIADA")
        self.assertEqual(traslado.correlacion_id, visibilidad.correlacion_id)

    def test_fallo_de_auditoria_revierte_ajuste(self):
        with patch(
            "apps.almacen.services.movimientos_inventario.registrar_evento_inventario",
            side_effect=RuntimeError("auditoría no disponible"),
        ), self.assertRaises(RuntimeError):
            ajustar_inventario(
                existencia_id=self.existencia.pk, conteo_fisico="12",
                saldo_esperado="10", motivo="Conteo", usuario=self.usuario,
                clave_idempotencia=uuid.uuid4(),
            )
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("10.00"))
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())
