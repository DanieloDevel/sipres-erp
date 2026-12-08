"""Regresión del cierre operativo con presentaciones físicas y vales mixtos."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, SimpleTestCase

from . import test_longitudinal_operativo as escenario
from .models import ConclusionVisitaAlmacen, EvidenciaEntregaAlmacen, ValeSalidaAlmacen
from .services import cerrar_preparacion_para_entrega, confirmar_entrega_preparacion, generar_vale_preparacion
from .services.longitudinal_operativo import registrar_devolucion_longitudinal, resolver_diferencias_longitudinales
from .services.visitas import ErrorConclusionVisita, registrar_conclusion_visita, visita_logisticamente_terminada


class CierreVisitaLongitudinalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        escenario.FlujoLongitudinalOperativoTests.setUpTestData.__func__(cls)

    _reservar = escenario.FlujoLongitudinalOperativoTests._reservar

    def entregar(self):
        self._reservar(self.e["unidades"])
        cerrar_preparacion_para_entrega(self.e["preparacion"].pk, self.e["usuario"])
        vale, _ = generar_vale_preparacion(self.e["preparacion"].pk, self.e["usuario"])
        for tipo in (EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO, EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO):
            EvidenciaEntregaAlmacen.objects.create(vale=vale, tipo=tipo,
                archivo=SimpleUploadedFile(f"cierre-{tipo}.png", b"evidencia"), cargada_por=self.e["usuario"])
        confirmar_entrega_preparacion(self.e["preparacion"].pk, self.e["usuario"])
        vale.refresh_from_db()
        self.assertFalse(vale.detalles.exists())
        principal = vale.detalles_longitudinales.get(unidad=self.e["unidades"][0])
        respaldo = vale.detalles_longitudinales.get(unidad=self.e["unidades"][1])
        self.assertEqual(respaldo.metraje_requerido, Decimal("0"))
        return vale, principal, respaldo

    def devolver(self, vale, detalle, metros, destino="PENDIENTE"):
        registrar_devolucion_longitudinal(vale.pk, self.e["usuario"], uuid.uuid4(), {
            detalle.pk: {"metraje_recuperado": metros, "existencia_destino_id": self.e["existencia"].pk,
                "destino_diferencia": destino, "observaciones": "Prueba de cierre"},
        })
        vale.refresh_from_db()

    def concluir(self, vale):
        return registrar_conclusion_visita(vale.pk, self.e["usuario"],
            ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO, "", "", None)

    def test_vale_exclusivamente_longitudinal_con_respaldo_concluye(self):
        vale, principal, respaldo = self.entregar()
        self.devolver(vale, principal, "10.000")
        self.devolver(vale, respaldo, "1.500", "CONSUMIDO")
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.VISITA_TERMINADA)
        self.assertTrue(visita_logisticamente_terminada(vale))
        self.e["existencia"].refresh_from_db()
        antes = self.e["existencia"].cantidad_total
        self.assertEqual(self.concluir(vale).resultado, ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO)
        self.e["existencia"].refresh_from_db()
        self.assertEqual(self.e["existencia"].cantidad_total, antes)

    def test_respaldo_no_recibido_bloquea_aunque_requerimiento_cubierto(self):
        vale, principal, respaldo = self.entregar()
        self.devolver(vale, principal, "10.000")
        self.assertFalse(visita_logisticamente_terminada(vale))
        with self.assertRaisesMessage(ErrorConclusionVisita, "Primero deben resolverse todas las partidas"):
            self.concluir(vale)
        self.assertFalse(ConclusionVisitaAlmacen.objects.filter(vale=vale).exists())

    def test_diferencia_real_pendiente_bloquea_hasta_justificacion(self):
        vale, principal, respaldo = self.entregar()
        self.devolver(vale, principal, "9.000")
        self.devolver(vale, respaldo, "4.500")
        self.assertFalse(visita_logisticamente_terminada(vale))
        with self.assertRaisesMessage(ErrorConclusionVisita, "Primero deben resolverse todas las partidas"):
            self.concluir(vale)
        resolver_diferencias_longitudinales(vale.pk, self.e["usuario"], {
            principal.pk: {"destino_diferencia": "CONSUMIDO", "observaciones": "1 m instalado"},
        })
        vale.refresh_from_db()
        self.assertTrue(visita_logisticamente_terminada(vale))
        self.concluir(vale)


class ReglaCierreMixtoTests(SimpleTestCase):
    def test_matriz_convencional_mixto_y_vacio(self):
        for convencionales, longitudinales, esperado in [
            ([], [], False), ([0], [], True), ([1], [], False),
            ([0], [0], True), ([0], [1], False), ([1], [0], False),
        ]:
            with self.subTest(convencionales=convencionales, longitudinales=longitudinales):
                vale = SimpleNamespace(detalles=SimpleNamespace(all=lambda: convencionales),
                    detalles_longitudinales=SimpleNamespace(all=lambda: longitudinales))
                with patch("apps.almacen.services.visitas.cantidad_disponible_devolucion_detalle", side_effect=lambda x: Decimal(x)), \
                     patch("apps.almacen.services.longitudinal_operativo.metraje_pendiente_devolucion_longitudinal", side_effect=lambda x: Decimal(x)):
                    self.assertEqual(visita_logisticamente_terminada(vale), esperado)
