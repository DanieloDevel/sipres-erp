"""INC 5A: las recepciones físicas no crean inventario."""
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from apps.almacen.models import PaqueteAlmacen, MovimientoInventarioAlmacen
from apps.sistema.models import ModuloSistema, PermisoUsuarioModulo
from .models import PartidaRecepcionCompra, RecepcionCompra, ConfirmacionProveedorCompra
from .services.adquisiciones import registrar_envio
from .services.recepciones import registrar_recepcion_compra
from .test_incremento4 import ComprasIncrementoCuatroTests


class ComprasIncrementoCincoTests(ComprasIncrementoCuatroTests):
    def setUp(self):
        super().setUp()
        modulo, _ = ModuloSistema.objects.get_or_create(clave="ALMACEN", defaults={"nombre": "Almacén"})
        PermisoUsuarioModulo.objects.update_or_create(
            perfil=self.compras.perfil_sistema, modulo=modulo,
            defaults={"puede_ver": True, "puede_preparar_material": True},
        )

    def preparar_envio(self):
        orden = self.crear_orden()
        ConfirmacionProveedorCompra.objects.create(orden=orden, registrado_por=self.compras, pago_reconocido=True, pedido_confirmado=True)
        partida = orden.partidas.first()
        envio = registrar_envio(
            orden_id=orden.pk, usuario=self.compras,
            estado="ENVIADO", partidas=[(partida, partida.cantidad, Decimal("0"))],
        )
        return envio, envio.partidas.get()

    def paquete(self):
        return PaqueteAlmacen.objects.create(
            clasificacion=PaqueteAlmacen.Clasificacion.REABASTECIMIENTO,
            almacen_receptor=self.almacen, recibido_por=self.compras,
        )

    def test_recepcion_parcial_y_reintento_sin_inventario(self):
        envio, partida = self.preparar_envio()
        paquete = self.paquete()
        inventario_antes = MovimientoInventarioAlmacen.objects.count()
        r = registrar_recepcion_compra(
            envio_id=envio.pk, paquete_id=paquete.pk, usuario=self.compras,
            partidas={partida.pk: ("1", "0.75", "0.25")},
        )
        self.assertEqual(r.partidas.get().cantidad_aceptada, Decimal("0.75"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), inventario_antes)
        with self.assertRaises(ValidationError):
            registrar_recepcion_compra(
                envio_id=envio.pk, paquete_id=paquete.pk, usuario=self.compras,
                partidas={partida.pk: ("1", "1", "0")},
            )
        self.assertEqual(RecepcionCompra.objects.count(), 1)
        self.assertEqual(PartidaRecepcionCompra.objects.count(), 1)

    def test_no_permite_exceso_recepcion_ni_aceptacion_inconsistente(self):
        envio, partida = self.preparar_envio()
        with self.assertRaises(ValidationError):
            registrar_recepcion_compra(
                envio_id=envio.pk, paquete_id=self.paquete().pk, usuario=self.compras,
                partidas={partida.pk: (str(partida.cantidad_enviada + 1), "1", "0")},
            )
        with self.assertRaises(ValidationError):
            registrar_recepcion_compra(
                envio_id=envio.pk, paquete_id=self.paquete().pk, usuario=self.compras,
                partidas={partida.pk: ("1", "1", "1")},
            )

    def test_permiso_almacen_obligatorio(self):
        envio, partida = self.preparar_envio()
        with self.assertRaises(PermissionDenied):
            registrar_recepcion_compra(
                envio_id=envio.pk, paquete_id=self.paquete().pk, usuario=self.sin_permiso,
                partidas={partida.pk: ("1", "1", "0")},
            )
    
    def test_paquete_vinculado_no_puede_ingresar_inventario_sin_conciliacion(self):
        from apps.sistema.models import PermisoUsuarioModulo

        permiso = PermisoUsuarioModulo.objects.get(
            perfil=self.compras.perfil_sistema,
            modulo__clave="ALMACEN",
        )
        permiso.puede_ajustar_inventario = True
        permiso.save(update_fields=["puede_ajustar_inventario"])

        from apps.almacen.services.paqueteria import (
            ErrorPaqueteria,
            ingresar_reabastecimiento,
        )

        envio, partida = self.preparar_envio()
        paquete = self.paquete()

        registrar_recepcion_compra(
            envio_id=envio.pk,
            paquete_id=paquete.pk,
            usuario=self.compras,
            partidas={partida.pk: ("1", "1", "0")},
        )

        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(
                paquete_id=paquete.pk,
                usuario=self.compras,
            )

        self.assertEqual(
            MovimientoInventarioAlmacen.objects.count(), 0
        )
