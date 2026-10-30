"""Concurrencia real de entrega para reservas protegidas (MariaDB)."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections

from apps.almacen.models import ReservaMaterialAlmacen
from apps.almacen.services.entregas import confirmar_entrega_preparacion
from apps.almacen.services.paqueteria import ingresar_reabastecimiento
from apps.compras.models import IngresoProtegidoDestinoCompra

from . import test_incremento5c2_concurrencia as inc5c2_concurrencia
from . import test_incremento5c3 as inc5c3


class EntregaProtegidaConcurrenciaTests(
    inc5c2_concurrencia.IngresoProtegidoConcurrenciaTests
):
    _tecnico_externo = inc5c3.ComprasIncrementoCincoC3Tests._tecnico_externo
    _cerrar_y_generar_vale = (
        inc5c3.ComprasIncrementoCincoC3Tests._cerrar_y_generar_vale
    )
    _agregar_evidencias = inc5c3.ComprasIncrementoCincoC3Tests._agregar_evidencias

    def test_dos_confirmaciones_consumen_una_sola_vez_reserva_protegida(self):
        detalle = self.escenario["detalle_preparacion"]
        detalle.cantidad_objetivo = Decimal("1.00")
        detalle.save(update_fields=["cantidad_objetivo", "actualizado_en"])
        self.producto.tipo_control = self.producto.TipoControl.CONSUMIBLE
        self.producto.save(update_fields=["tipo_control", "actualizado_en"])
        ingresar_reabastecimiento(
            paquete_id=self.escenario["paquete"].pk,
            usuario=self.compras,
        )
        preparacion, vale, tecnico = self._cerrar_y_generar_vale(self.escenario)
        self._agregar_evidencias(vale)
        existencia = IngresoProtegidoDestinoCompra.objects.get().entrada_inventario.existencia
        usuario_id = self.compras.pk

        def entregar():
            close_old_connections()
            try:
                usuario = get_user_model().objects.get(pk=usuario_id)
                resultado = confirmar_entrega_preparacion(
                    preparacion.pk,
                    usuario,
                    receptor_persona_id=tecnico.pk,
                )
                return resultado.sin_cambios
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = [
                futuro.result(timeout=30)
                for futuro in (executor.submit(entregar), executor.submit(entregar))
            ]

        self.assertCountEqual(resultados, [False, True])
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("0.00"))
        self.assertEqual(existencia.cantidad_reservada, Decimal("0.00"))
        self.assertEqual(
            ReservaMaterialAlmacen.objects.filter(
                estado=ReservaMaterialAlmacen.Estado.CONSUMIDA
            ).count(),
            1,
        )
        self.assertEqual(preparacion.vales_salida.count(), 1)
