from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.finanzas.services.prefacturas import _conceptos_desde_cotizacion
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente
from apps.ventas.models import CatalogoClaveSAT

D = Decimal
IMPORTES = tuple(map(D, "26122.50 2468.40 17.55 1134.00 1085.40 10754.48 21870.00 3645.00 1726.65 270.00 3600.00 1500.00 18000.00 2900.00".split()))
ESPERADOS = (D("95093.98"), D("15215.04"), D("110309.02"))


class PrecisionIVATests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()

    def test_independiente_conserva_impuesto_preciso_en_bd(self):
        conceptos = [self.concepto(cantidad=D("1"), valor_unitario=x) for x in IMPORTES]
        pf = self.crear(conceptos=conceptos)
        pf.refresh_from_db()
        self.assertEqual((pf.subtotal, pf.total_impuestos_trasladados, pf.total), ESPERADOS)
        impuestos = [c.impuestos.get().importe for c in pf.conceptos.order_by("numero")]
        self.assertEqual(len(impuestos), 14)
        self.assertEqual(sum(impuestos), D("15215.036800"))
        self.assertEqual(impuestos[5], D("1720.716800"))

    def cotizacion_simulada(self):
        CatalogoClaveSAT.objects.get_or_create(clave=self.clave_sat.clave, defaults={"descripcion": "Prueba"})
        detalles = [SimpleNamespace(pk=i, partida=i, cantidad=D("1"), precio_unitario=x,
                    importe=x, descripcion="Concepto de prueba", nombre_concepto="")
                    for i, x in enumerate(IMPORTES, 1)]
        manager = Mock()
        manager.filter.return_value.order_by.return_value = detalles
        cot = SimpleNamespace(detalles=manager, iva_porcentaje=D("16.00"),
                              subtotal=ESPERADOS[0], iva=ESPERADOS[1], total=ESPERADOS[2])
        seleccion = {str(d.pk): {"clave_sat": self.clave_sat.clave, "unidad_sat": self.unidad_sat.clave} for d in detalles}
        return cot, seleccion, detalles

    def test_importacion_vinculada_reproduce_cotizacion_piloto(self):
        cot, seleccion, detalles = self.cotizacion_simulada()
        conceptos, *totales = _conceptos_desde_cotizacion(cot, selecciones_fiscales=seleccion)
        self.assertEqual(tuple(totales), ESPERADOS)
        self.assertEqual([c["importe"] for c in conceptos], list(IMPORTES))
        self.assertEqual(sum(c["impuesto"] for c in conceptos), D("15215.036800"))
        # El subtotal e IVA originales no se modifican.
        self.assertEqual((cot.subtotal, cot.iva, cot.total), ESPERADOS)

    def test_no_oculta_diferencia_real_en_totales(self):
        cot, seleccion, _ = self.cotizacion_simulada()
        cot.iva -= D("0.01")
        cot.total -= D("0.01")
        with self.assertRaisesMessage(ValidationError, "no reproducen subtotal"):
            _conceptos_desde_cotizacion(cot, selecciones_fiscales=seleccion)

    def test_no_oculta_importe_de_partida_incorrecto(self):
        cot, seleccion, detalles = self.cotizacion_simulada()
        detalles[0].importe -= D("0.01")
        with self.assertRaisesMessage(ValidationError, "importe comercial aprobado"):
            _conceptos_desde_cotizacion(cot, selecciones_fiscales=seleccion)
