"""INC 5C.1: concurrencia real con dos conexiones independientes a MariaDB."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections
from django.db.utils import OperationalError
from django.test import TransactionTestCase

from apps.almacen.models import ContenidoReabastecimientoPaquete, UbicacionAlmacen
from apps.compras.models import (
    AsignacionDestinoContenidoCompra,
    DestinoSolicitudCompra,
    PartidaRecepcionCompra,
)
from apps.compras.services.conciliaciones import conciliar_contenido_compra
from apps.compras.services.destinos_recepcion import asignar_contenido_a_destino
from apps.sistema.models import ModuloSistema, PermisoUsuarioModulo
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from . import test_incremento3 as inc3
from . import test_incremento4 as inc4
from . import test_incremento5 as inc5
from . import test_incremento5b as inc5b


class ComprasIncrementoCincoCConcurrenciaTests(TransactionTestCase):
    enviar = inc3.ComprasIncrementoTresTests.enviar
    autorizacion_aprobada = inc4.ComprasIncrementoCuatroTests.autorizacion_aprobada
    crear_orden = inc4.ComprasIncrementoCuatroTests.crear_orden
    preparar_envio = inc5.ComprasIncrementoCincoTests.preparar_envio
    paquete = inc5.ComprasIncrementoCincoTests.paquete
    preparar_recepcion_con_contenido = (
        inc5b.ComprasIncrementoCincoBTests.preparar_recepcion_con_contenido
    )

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
        permiso.puede_preparar_material = True
        permiso.puede_ajustar_inventario = True
        permiso.save(update_fields=["puede_preparar_material", "puede_ajustar_inventario"])

    def test_dos_conciliaciones_no_sobreasignan_el_mismo_destino(self):
        paquete, partida, contenido_a = self.preparar_recepcion_con_contenido()
        # Ambas conciliaciones son individualmente válidas; compiten por un
        # destino con límite global de una unidad.
        PartidaRecepcionCompra.objects.filter(pk=partida.pk).update(
            cantidad_recibida=Decimal("2"), cantidad_aceptada=Decimal("2")
        )
        contenido_a.cantidad = Decimal("1")
        contenido_a.save(update_fields=["cantidad"])
        ubicacion_b = UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Concurrencia INC5C B",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.AREA,
            activo=True,
        )
        contenido_b = ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete,
            producto=contenido_a.producto,
            cantidad=Decimal("1"),
            ubicacion_destino=ubicacion_b,
        )
        conciliaciones = [
            conciliar_contenido_compra(
                partida_recepcion_id=partida.pk,
                contenido_id=contenido.pk,
                usuario=self.compras,
            )
            for contenido in (contenido_a, contenido_b)
        ]
        partida_orden = partida.partida_envio.partida_orden
        destino = DestinoSolicitudCompra.objects.create(
            partida=partida_orden.partida_solicitud,
            tipo=DestinoSolicitudCompra.Tipo.STOCK,
            almacen_destino=self.almacen,
            cantidad_asignada=Decimal("1"),
        )
        partida_orden.destino_snapshot = [
            {"tipo": "STOCK", "cantidad": "1.00", "almacen_id": self.almacen.pk,
             "detalle_requisicion_id": None}
        ]
        partida_orden.save(update_fields=["destino_snapshot"])

        barrera = Barrier(2)

        def permiso_sincronizado(usuario, modulo, accion):
            permitido = usuario_tiene_permiso(usuario, modulo, accion)
            # Generar deliberadamente un snapshot anterior al bloqueo, como
            # ocurría en el error de concurrencia reparado en INC 5B.
            AsignacionDestinoContenidoCompra.objects.count()
            barrera.wait(timeout=10)
            return permitido

        def asignar_en_hilo(conciliacion_id):
            close_old_connections()
            try:
                usuario = get_user_model().objects.get(pk=self.compras.pk)
                with connection.cursor() as cursor:
                    cursor.execute("SET SESSION innodb_lock_wait_timeout = 5")
                try:
                    asignar_contenido_a_destino(
                        conciliacion_id=conciliacion_id,
                        destino_id=destino.pk,
                        cantidad=Decimal("0.75"),
                        usuario=usuario,
                        clave_idempotencia=uuid4(),
                    )
                    return "CONFIRMADA"
                except ValidationError:
                    return "RECHAZADA"
                except OperationalError:
                    return "BLOQUEO"
            finally:
                connections["default"].close()

        with patch(
            "apps.compras.services.destinos_recepcion.usuario_tiene_permiso",
            side_effect=permiso_sincronizado,
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                futuros = [
                    executor.submit(asignar_en_hilo, conciliacion.pk)
                    for conciliacion in conciliaciones
                ]
                resultados = [f.result(timeout=20) for f in futuros]

        asignaciones = list(
            AsignacionDestinoContenidoCompra.objects.filter(destino=destino)
        )
        total = sum((a.cantidad_asignada for a in asignaciones), Decimal("0"))
        self.assertLessEqual(total, Decimal("1"))
        self.assertCountEqual(
            resultados,
            ["CONFIRMADA", "RECHAZADA"],
            f"Resultados concurrentes inesperados: {resultados}",
        )
        self.assertEqual(len(asignaciones), 1)
