"""INC 5B: pruebas de conciliación concurrente sobre MariaDB."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections
from django.db.utils import OperationalError
from django.test import TransactionTestCase

from apps.almacen.models import (
    ContenidoReabastecimientoPaquete,
    UbicacionAlmacen,
)
from apps.sistema.models import ModuloSistema, PermisoUsuarioModulo
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from .models import ConciliacionContenidoCompra, PartidaRecepcionCompra
from .services.conciliaciones import conciliar_contenido_compra
from . import test_incremento3 as pruebas_inc3
from . import test_incremento4 as pruebas_inc4
from . import test_incremento5 as pruebas_inc5
from . import test_incremento5b as pruebas_inc5b


class ComprasIncrementoCincoBConcurrenciaTests(TransactionTestCase):
    """Usa transacciones reales, sin heredar de Django TestCase."""

    enviar = pruebas_inc3.ComprasIncrementoTresTests.enviar
    autorizacion_aprobada = pruebas_inc4.ComprasIncrementoCuatroTests.autorizacion_aprobada
    crear_orden = pruebas_inc4.ComprasIncrementoCuatroTests.crear_orden
    preparar_envio = pruebas_inc5.ComprasIncrementoCincoTests.preparar_envio
    paquete = pruebas_inc5.ComprasIncrementoCincoTests.paquete
    preparar_recepcion_con_contenido = (
        pruebas_inc5b.ComprasIncrementoCincoBTests.preparar_recepcion_con_contenido
    )

    def setUp(self):
        super().setUp()

        # Reutilizar datos de prueba, no el aislamiento de TestCase.
        pruebas_inc3.ComprasIncrementoTresTests.setUpTestData.__func__(type(self))
        pruebas_inc3.ComprasIncrementoTresTests.setUp(self)

        modulo, _ = ModuloSistema.objects.get_or_create(
            clave="ALMACEN",
            defaults={"nombre": "Almacén"},
        )
        permiso, _ = PermisoUsuarioModulo.objects.get_or_create(
            perfil=self.compras.perfil_sistema,
            modulo=modulo,
        )
        permiso.puede_preparar_material = True
        permiso.puede_ajustar_inventario = True
        permiso.save(
            update_fields=[
                "puede_preparar_material",
                "puede_ajustar_inventario",
            ]
        )

    def test_concurrencia_no_excede_cantidad_aceptada(self):
        paquete, partida, contenido_a = (
            self.preparar_recepcion_con_contenido()
        )

        self.assertEqual(
            partida.partida_envio.cantidad_enviada,
            Decimal("2"),
        )

        # Ampliar la recepción de prueba a las 2 unidades enviadas.
        PartidaRecepcionCompra.objects.filter(pk=partida.pk).update(
            cantidad_recibida=Decimal("2"),
            cantidad_aceptada=Decimal("2"),
        )

        contenido_a.cantidad = Decimal("1.50")
        contenido_a.save(update_fields=["cantidad"])

        ubicacion_b = UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Concurrencia INC5B B",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.AREA,
            activo=True,
        )

        contenido_b = ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete,
            producto=contenido_a.producto,
            cantidad=Decimal("1.50"),
            ubicacion_destino=ubicacion_b,
        )

        barrera = Barrier(2)

        def permiso_sincronizado(usuario, modulo, accion):
            permitido = usuario_tiene_permiso(
                usuario, modulo, accion
            )

            # Establece una lectura transaccional antes del
            # bloqueo del paquete, para detectar snapshots obsoletos.
            ConciliacionContenidoCompra.objects.count()

            barrera.wait(timeout=10)
            return permitido

        def ejecutar_conciliacion(contenido_id):
            close_old_connections()
            try:
                usuario = get_user_model().objects.get(
                    pk=self.compras.pk
                )

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET SESSION innodb_lock_wait_timeout = 5"
                    )

                try:
                    conciliar_contenido_compra(
                        partida_recepcion_id=partida.pk,
                        contenido_id=contenido_id,
                        usuario=usuario,
                    )
                    return "CONFIRMADA"
                except ValidationError:
                    return "RECHAZADA"
                except OperationalError:
                    return "BLOQUEO"
            finally:
                connections["default"].close()

        with patch(
            "apps.compras.services.conciliaciones.usuario_tiene_permiso",
            side_effect=permiso_sincronizado,
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                futuros = [
                    executor.submit(ejecutar_conciliacion, contenido_a.pk),
                    executor.submit(ejecutar_conciliacion, contenido_b.pk),
                ]
                resultados = [
                    futuro.result(timeout=20)
                    for futuro in futuros
                ]

        conciliaciones = ConciliacionContenidoCompra.objects.filter(
            partida_recepcion=partida
        )

        total = sum(
            conciliaciones.values_list(
                "cantidad_conciliada", flat=True
            ),
            Decimal("0"),
        )

        self.assertLessEqual(total, Decimal("2"))
        self.assertCountEqual(
            resultados,
            ["CONFIRMADA", "RECHAZADA"],
            f"Resultados concurrentes inesperados: {resultados}",
        )
        self.assertEqual(conciliaciones.count(), 1)
