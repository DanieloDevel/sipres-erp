from decimal import Decimal

from django.test import SimpleTestCase

from apps.almacen.models import PreparacionServicioDetalle, ProductoAlmacen
from apps.almacen.services.distribucion_adicionales import distribuir_conciliacion_pendiente


class DistribucionAdicionalesTests(SimpleTestCase):
    def filas(self):
        return [
            {"detalle_id": 1, "origen": PreparacionServicioDetalle.Origen.COTIZACION,
             "pendiente": "10", "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE},
            {"detalle_id": 2, "origen": PreparacionServicioDetalle.Origen.EXTRA,
             "pendiente": "5", "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE},
        ]

    def resumen(self, consumo):
        return {f["detalle_id"]: (f["consumido"], f["devuelto"])
                for f in distribuir_conciliacion_pendiente(self.filas(), consumo)}

    def test_10_mas_5_consumo_8(self):
        self.assertEqual(self.resumen(8), {1: (Decimal("8"), Decimal("2")), 2: (Decimal("0"), Decimal("5"))})

    def test_10_mas_5_consumo_10(self):
        self.assertEqual(self.resumen(10), {1: (Decimal("10"), Decimal("0")), 2: (Decimal("0"), Decimal("5"))})

    def test_10_mas_5_consumo_13(self):
        self.assertEqual(self.resumen(13), {1: (Decimal("10"), Decimal("0")), 2: (Decimal("3"), Decimal("2"))})

    def test_10_mas_5_consumo_15(self):
        self.assertEqual(self.resumen(15), {1: (Decimal("10"), Decimal("0")), 2: (Decimal("5"), Decimal("0"))})

    def test_no_agrupa_retornables(self):
        filas = self.filas()
        filas[0]["tipo_control"] = ProductoAlmacen.TipoControl.RETORNABLE
        with self.assertRaisesMessage(Exception, "retornables"):
            distribuir_conciliacion_pendiente(filas, 1)

    def test_distribuye_solo_saldos_pendientes_de_devolucion_parcial(self):
        filas = self.filas()
        filas[0]["pendiente"] = "4"  # seis unidades cotizadas ya fueron resueltas
        filas[1]["pendiente"] = "3"  # dos extras ya fueron resueltas
        resultado = {f["detalle_id"]: (f["consumido"], f["devuelto"])
                     for f in distribuir_conciliacion_pendiente(filas, 5)}
        self.assertEqual(resultado, {
            1: (Decimal("4"), Decimal("0")),
            2: (Decimal("1"), Decimal("2")),
        })

    def test_rechaza_consumo_mayor_al_saldo(self):
        with self.assertRaisesMessage(Exception, "cantidad pendiente"):
            distribuir_conciliacion_pendiente(self.filas(), 16)
