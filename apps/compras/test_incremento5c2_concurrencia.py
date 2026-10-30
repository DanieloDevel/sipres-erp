"""Concurrencia real del ingreso protegido INC 5C.2 sobre MariaDB."""

from concurrent.futures import ThreadPoolExecutor

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import TransactionTestCase

from apps.almacen.models import EntradaInventarioPaquete, ReservaMaterialAlmacen
from apps.almacen.services.paqueteria import ErrorPaqueteria, ingresar_reabastecimiento
from apps.compras.models import IngresoProtegidoDestinoCompra
from apps.sistema.models import ModuloSistema, PermisoUsuarioModulo

from . import test_incremento3 as inc3
from . import test_incremento4 as inc4
from . import test_incremento5 as inc5
from . import test_incremento5b as inc5b
from . import test_incremento5c2 as inc5c2


class IngresoProtegidoConcurrenciaTests(TransactionTestCase):
    reset_sequences = True

    enviar = inc3.ComprasIncrementoTresTests.enviar
    autorizacion_aprobada = inc4.ComprasIncrementoCuatroTests.autorizacion_aprobada
    crear_orden = inc4.ComprasIncrementoCuatroTests.crear_orden
    preparar_envio = inc5.ComprasIncrementoCincoTests.preparar_envio
    paquete = inc5.ComprasIncrementoCincoTests.paquete
    preparar_recepcion_con_contenido = (
        inc5b.ComprasIncrementoCincoBTests.preparar_recepcion_con_contenido
    )
    _configurar_origen_servicio = (
        inc5c2.ComprasIncrementoCincoC2Tests._configurar_origen_servicio
    )
    _crear_preparacion = inc5c2.ComprasIncrementoCincoC2Tests._crear_preparacion
    escenario_servicio = inc5c2.ComprasIncrementoCincoC2Tests.escenario_servicio

    def setUp(self):
        super().setUp()
        inc3.ComprasIncrementoTresTests.setUpTestData.__func__(type(self))
        inc3.ComprasIncrementoTresTests.setUp(self)
        modulo, _ = ModuloSistema.objects.get_or_create(
            clave="ALMACEN", defaults={"nombre": "Almacén"}
        )
        permiso, _ = PermisoUsuarioModulo.objects.get_or_create(
            perfil=self.compras.perfil_sistema, modulo=modulo
        )
        permiso.puede_ver = True
        permiso.puede_preparar_material = True
        permiso.puede_ajustar_inventario = True
        permiso.save(update_fields=[
            "puede_ver", "puede_preparar_material", "puede_ajustar_inventario",
        ])
        self.escenario = self.escenario_servicio()
        self.usuario_id = self.compras.pk

    def test_dos_usuarios_no_duplican_ingreso_ni_reserva(self):
        paquete_id = self.escenario["paquete"].pk

        def ingresar():
            close_old_connections()
            try:
                usuario = get_user_model().objects.get(pk=self.usuario_id)
                try:
                    ingresar_reabastecimiento(paquete_id=paquete_id, usuario=usuario)
                    return "INGRESADO"
                except ErrorPaqueteria:
                    return "RECHAZADO"
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futuros = [executor.submit(ingresar), executor.submit(ingresar)]
            resultados = [futuro.result(timeout=30) for futuro in futuros]

        self.assertCountEqual(resultados, ["INGRESADO", "RECHAZADO"])
        self.assertEqual(EntradaInventarioPaquete.objects.count(), 1)
        self.assertEqual(ReservaMaterialAlmacen.objects.count(), 1)
        self.assertEqual(IngresoProtegidoDestinoCompra.objects.count(), 1)
