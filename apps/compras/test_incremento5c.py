"""INC 5C.1: pruebas funcionales de asignación de destinos en MariaDB aislada.

Este módulo reutiliza las fixtures ya verificadas de INC 5B sin heredar clases
que contienen tests (para evitar ejecutar pruebas duplicadas por herencia).
"""

from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from apps.almacen.models import EntradaInventarioPaquete
from apps.almacen.services.paqueteria import ErrorPaqueteria, ingresar_reabastecimiento
from apps.compras.models import (
    AsignacionDestinoContenidoCompra,
    DestinoSolicitudCompra,
    PartidaSolicitudCompra,
)
from apps.compras.services.conciliaciones import conciliar_contenido_compra
from apps.compras.services.destinos_recepcion import _cantidad, asignar_contenido_a_destino
from apps.sistema.models import ModuloSistema, PermisoUsuarioModulo

from . import test_incremento3 as inc3
from . import test_incremento4 as inc4
from . import test_incremento5 as inc5
from . import test_incremento5b as inc5b


class ComprasIncrementoCincoCPruebas(TestCase):
    enviar = inc3.ComprasIncrementoTresTests.enviar
    autorizacion_aprobada = inc4.ComprasIncrementoCuatroTests.autorizacion_aprobada
    crear_orden = inc4.ComprasIncrementoCuatroTests.crear_orden
    preparar_envio = inc5.ComprasIncrementoCincoTests.preparar_envio
    paquete = inc5.ComprasIncrementoCincoTests.paquete
    preparar_recepcion_con_contenido = (
        inc5b.ComprasIncrementoCincoBTests.preparar_recepcion_con_contenido
    )

    def setUp(self):
        # Reproduce la configuración usada por el test de concurrencia INC 5B.
        inc3.ComprasIncrementoTresTests.setUpTestData.__func__(type(self))
        inc3.ComprasIncrementoTresTests.setUp(self)
        modulo, _ = ModuloSistema.objects.get_or_create(
            clave="ALMACEN", defaults={"nombre": "Almacén"}
        )
        permiso, _ = PermisoUsuarioModulo.objects.get_or_create(
            perfil=self.compras.perfil_sistema, modulo=modulo
        )
        permiso.puede_preparar_material = True
        permiso.puede_ajustar_inventario = True
        permiso.save(update_fields=["puede_preparar_material", "puede_ajustar_inventario"])

    def escenario(self, cantidad_autorizada="1.00"):
        paquete, partida_recepcion, contenido = self.preparar_recepcion_con_contenido()
        partida_orden = partida_recepcion.partida_envio.partida_orden
        cantidad_autorizada = Decimal(cantidad_autorizada)
        destino, _ = DestinoSolicitudCompra.objects.update_or_create(
            partida=partida_orden.partida_solicitud,
            almacen_destino=self.almacen,
            defaults={
                "tipo": DestinoSolicitudCompra.Tipo.STOCK,
                "detalle_requisicion": None,
                "cantidad_asignada": cantidad_autorizada,
            },
        )
        partida_orden.destino_snapshot = [
            {
                "tipo": "STOCK",
                "cantidad": str(cantidad_autorizada),
                "almacen_id": self.almacen.pk,
                "detalle_requisicion_id": None,
            }
        ]
        partida_orden.save(update_fields=["destino_snapshot"])
        conciliacion = conciliar_contenido_compra(
            partida_recepcion_id=partida_recepcion.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )
        return paquete, partida_recepcion, contenido, conciliacion, destino

    def asignar(self, conciliacion, destino, cantidad="1.00", clave=None, usuario=None):
        return asignar_contenido_a_destino(
            conciliacion_id=conciliacion.pk,
            destino_id=destino.pk,
            cantidad=cantidad,
            usuario=usuario or self.compras,
            clave_idempotencia=clave or uuid4(),
        )

    def test_cantidad_rechaza_entradas_invalidas(self):
        for valor in ("0", "-1", "NaN", "Infinity", "-Infinity", "0.001",
                      "10000000000", "1e1000", "no es numero"):
            with self.subTest(valor=valor), self.assertRaises(ValidationError):
                _cantidad(valor)
        self.assertEqual(_cantidad("9999999999.99"), Decimal("9999999999.99"))

    def test_asignacion_valida_no_modifica_inventario(self):
        _, _, _, conciliacion, destino = self.escenario()
        entradas_antes = EntradaInventarioPaquete.objects.count()
        asignacion, creada = self.asignar(conciliacion, destino)
        self.assertTrue(creada)
        self.assertEqual(asignacion.cantidad_asignada, Decimal("1.00"))
        self.assertEqual(asignacion.destino_id, destino.pk)
        self.assertEqual(EntradaInventarioPaquete.objects.count(), entradas_antes)

    def test_permite_asignaciones_parciales_sin_duplicar_stock(self):
        _, _, _, conciliacion, destino = self.escenario()
        primera, creada_primera = self.asignar(conciliacion, destino, "0.40")
        segunda, creada_segunda = self.asignar(conciliacion, destino, "0.60")
        self.assertTrue(creada_primera)
        self.assertTrue(creada_segunda)
        self.assertNotEqual(primera.pk, segunda.pk)
        total = sum(
            AsignacionDestinoContenidoCompra.objects.filter(
                conciliacion=conciliacion
            ).values_list("cantidad_asignada", flat=True),
            Decimal("0"),
        )
        self.assertEqual(total, Decimal("1.00"))

    def test_reintento_identico_es_idempotente(self):
        _, _, _, conciliacion, destino = self.escenario()
        clave = uuid4()
        primera, creada = self.asignar(conciliacion, destino, clave=clave)
        segunda, creada_otra_vez = self.asignar(conciliacion, destino, clave=clave)
        self.assertTrue(creada)
        self.assertFalse(creada_otra_vez)
        self.assertEqual(primera.pk, segunda.pk)
        self.assertEqual(AsignacionDestinoContenidoCompra.objects.count(), 1)

    def test_clave_idempotente_reutilizada_con_otros_datos_rechazada(self):
        _, _, _, conciliacion, destino = self.escenario()
        clave = uuid4()
        self.asignar(conciliacion, destino, "0.50", clave=clave)
        with self.assertRaises(ValidationError):
            self.asignar(conciliacion, destino, "0.60", clave=clave)
        self.assertEqual(AsignacionDestinoContenidoCompra.objects.count(), 1)

    def test_impide_asignar_mas_de_lo_conciliado(self):
        _, _, _, conciliacion, destino = self.escenario(cantidad_autorizada="2.00")
        with self.assertRaises(ValidationError):
            self.asignar(conciliacion, destino, "1.01")
        self.assertFalse(AsignacionDestinoContenidoCompra.objects.exists())

    def test_impide_superar_destino_autorizado_en_asignaciones_sucesivas(self):
        _, _, _, conciliacion, destino = self.escenario(cantidad_autorizada="0.60")
        self.asignar(conciliacion, destino, "0.50")
        with self.assertRaises(ValidationError):
            self.asignar(conciliacion, destino, "0.20")
        self.assertEqual(AsignacionDestinoContenidoCompra.objects.count(), 1)

    def test_rechaza_destino_de_otra_partida(self):
        _, _, _, conciliacion, destino = self.escenario()
        partida_original = destino.partida
        ajena = PartidaSolicitudCompra.objects.create(
            solicitud=partida_original.solicitud,
            producto=partida_original.producto,
            descripcion_snapshot="Partida ajena de prueba",
            unidad_snapshot=partida_original.unidad_snapshot,
            cantidad_solicitada=Decimal("1.00"),
            orden=999,
        )
        destino_ajeno = DestinoSolicitudCompra.objects.create(
            partida=ajena,
            tipo=DestinoSolicitudCompra.Tipo.STOCK,
            almacen_destino=self.almacen,
            cantidad_asignada=Decimal("1.00"),
        )
        with self.assertRaises(ValidationError):
            self.asignar(conciliacion, destino_ajeno)
        self.assertFalse(AsignacionDestinoContenidoCompra.objects.exists())

    def test_rechaza_destino_alterado_despues_de_orden(self):
        _, _, _, conciliacion, destino = self.escenario()
        destino.cantidad_asignada = Decimal("2.00")
        destino.save(update_fields=["cantidad_asignada"])
        with self.assertRaises(ValidationError):
            self.asignar(conciliacion, destino)

    def test_rechaza_usuario_sin_permiso(self):
        _, _, _, conciliacion, destino = self.escenario()
        with self.assertRaises(PermissionDenied):
            self.asignar(conciliacion, destino, usuario=self.sin_permiso)
        self.assertFalse(AsignacionDestinoContenidoCompra.objects.exists())

    def test_ingreso_de_stock_conciliado_continua_permitido(self):
        paquete, _, _, conciliacion, destino = self.escenario()
        self.asignar(conciliacion, destino)
        entradas_antes = EntradaInventarioPaquete.objects.count()
        ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.compras)
        self.assertEqual(EntradaInventarioPaquete.objects.count(), entradas_antes + 1)

    def test_bloquea_ingreso_libre_si_snapshot_es_para_servicio(self):
        paquete, partida_recepcion, _, _, _ = self.escenario()
        orden_partida = partida_recepcion.partida_envio.partida_orden
        orden_partida.destino_snapshot = [
            {"tipo": "SERVICIO", "cantidad": "1.00", "almacen_id": None,
             "detalle_requisicion_id": 987654321}
        ]
        orden_partida.save(update_fields=["destino_snapshot"])
        entradas_antes = EntradaInventarioPaquete.objects.count()
        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.compras)
        self.assertEqual(EntradaInventarioPaquete.objects.count(), entradas_antes)
