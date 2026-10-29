"""Pruebas INC 5B: conciliación física e ingreso controlado."""

from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.almacen.models import (
    ContenidoReabastecimientoPaquete,
    EntradaInventarioPaquete,
    ExistenciaAlmacen,
)
from apps.almacen.services.paqueteria import (
    ErrorPaqueteria,
    ingresar_reabastecimiento,
)
from apps.compras.services.conciliaciones import conciliar_contenido_compra
from apps.compras.test_incremento5 import ComprasIncrementoCincoTests


class ComprasIncrementoCincoBTests(ComprasIncrementoCincoTests):
    def setUp(self):
        super().setUp()

        from apps.sistema.models import PermisoUsuarioModulo

        permiso = PermisoUsuarioModulo.objects.get(
            perfil=self.compras.perfil_sistema,
            modulo__clave="ALMACEN",
        )
        permiso.puede_ajustar_inventario = True
        permiso.save(update_fields=["puede_ajustar_inventario"])

    def preparar_recepcion_con_contenido(self):
        envio, partida_envio = self.preparar_envio()
        paquete = self.paquete()

        from apps.compras.services.recepciones import registrar_recepcion_compra

        recepcion = registrar_recepcion_compra(
            envio_id=envio.pk,
            paquete_id=paquete.pk,
            usuario=self.compras,
            partidas={
                partida_envio.pk: ("1", "1", "0"),
            },
        )

        partida_recepcion = recepcion.partidas.get()
        producto = partida_envio.partida_orden.producto

        if producto is None:
            self.fail(
                "La fixture de Compras no tiene producto; "
                "se necesita un producto identificado para este escenario."
            )

        from apps.almacen.models import UbicacionAlmacen

        if not self.almacen.es_operativo:
            self.fail(
                "El almacén de la fixture no está operativo. "
                "Revisar su configuración antes de crear ubicaciones."
            )

        ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Ubicación recepción INC5B",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.AREA,
            activo=True,
        )

        contenido = ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete,
            producto=producto,
            cantidad=Decimal("1"),
            ubicacion_destino=ubicacion,
        )

        return paquete, partida_recepcion, contenido

    def test_conciliacion_correcta_no_crea_inventario(self):
        paquete, partida, contenido = self.preparar_recepcion_con_contenido()

        entradas_antes = EntradaInventarioPaquete.objects.count()

        conciliacion = conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        self.assertEqual(
            conciliacion.cantidad_conciliada,
            Decimal("1"),
        )
        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes,
        )

    def test_no_permite_conciliacion_duplicada(self):
        _, partida, contenido = self.preparar_recepcion_con_contenido()

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        with self.assertRaises(ValidationError):
            conciliar_contenido_compra(
                partida_recepcion_id=partida.pk,
                contenido_id=contenido.pk,
                usuario=self.compras,
            )

    def test_ingreso_sin_conciliacion_se_rechaza(self):
        paquete, _, _ = self.preparar_recepcion_con_contenido()

        entradas_antes = EntradaInventarioPaquete.objects.count()

        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(
                paquete_id=paquete.pk,
                usuario=self.compras,
            )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes,
        )

    def test_ingreso_conciliado_crea_una_sola_entrada(self):
        paquete, partida, contenido = self.preparar_recepcion_con_contenido()

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        entradas_antes = EntradaInventarioPaquete.objects.count()

        ingresar_reabastecimiento(
            paquete_id=paquete.pk,
            usuario=self.compras,
        )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes + 1,
        )

        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(
                paquete_id=paquete.pk,
                usuario=self.compras,
            )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes + 1,
        )

    def test_rechaza_producto_diferente(self):
        paquete, partida, contenido = self.preparar_recepcion_con_contenido()

        otro_producto = type(contenido.producto).objects.exclude(
            pk=contenido.producto_id
        ).first()

        if otro_producto is None:
            otro_producto = contenido.producto
            otro_producto.pk = None
            otro_producto.codigo = "INC5B-OTRO"
            otro_producto.nombre = "Producto distinto INC5B"
            otro_producto.save()

        contenido.producto = otro_producto
        contenido.save(update_fields=["producto"])

        with self.assertRaises(ValidationError):
            conciliar_contenido_compra(
                partida_recepcion_id=partida.pk,
                contenido_id=contenido.pk,
                usuario=self.compras,
            )

    def test_rechaza_cantidad_superior_aceptada(self):
        _, partida, contenido = self.preparar_recepcion_con_contenido()

        contenido.cantidad = Decimal("2")
        contenido.save(update_fields=["cantidad"])

        with self.assertRaises(ValidationError):
            conciliar_contenido_compra(
                partida_recepcion_id=partida.pk,
                contenido_id=contenido.pk,
                usuario=self.compras,
            )

    def test_rechaza_usuario_sin_permiso_conciliacion(self):
        from django.core.exceptions import PermissionDenied

        _, partida, contenido = self.preparar_recepcion_con_contenido()

        with self.assertRaises(PermissionDenied):
            conciliar_contenido_compra(
                partida_recepcion_id=partida.pk,
                contenido_id=contenido.pk,
                usuario=self.sin_permiso,
            )

    def test_rechaza_ingreso_sin_autorizacion(self):
        from django.core.exceptions import PermissionDenied
        from apps.sistema.models import PermisoUsuarioModulo

        paquete, partida, contenido = self.preparar_recepcion_con_contenido()

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        permiso = PermisoUsuarioModulo.objects.get(
            perfil=self.compras.perfil_sistema,
            modulo__clave="ALMACEN",
        )
        permiso.puede_ajustar_inventario = False
        permiso.save(update_fields=["puede_ajustar_inventario"])

        entradas_antes = EntradaInventarioPaquete.objects.count()

        with self.assertRaises(PermissionDenied):
            ingresar_reabastecimiento(
                paquete_id=paquete.pk,
                usuario=self.compras,
            )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes,
        )

    def test_rechaza_cantidad_modificada_tras_conciliacion(self):
        paquete, partida, contenido = self.preparar_recepcion_con_contenido()

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        contenido.cantidad = Decimal("2")
        contenido.save(update_fields=["cantidad"])

        entradas_antes = EntradaInventarioPaquete.objects.count()

        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(
                paquete_id=paquete.pk,
                usuario=self.compras,
            )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes,
        )

    def test_distribucion_entre_dos_ubicaciones(self):
        from apps.almacen.models import UbicacionAlmacen
        from apps.compras.services.recepciones import registrar_recepcion_compra

        envio, partida_envio = self.preparar_envio()
        paquete = self.paquete()
        producto = partida_envio.partida_orden.producto

        self.assertIsNotNone(producto)
        self.assertEqual(partida_envio.cantidad_enviada, Decimal("2"))

        recepcion = registrar_recepcion_compra(
            envio_id=envio.pk,
            paquete_id=paquete.pk,
            usuario=self.compras,
            partidas={
                partida_envio.pk: ("2", "2", "0"),
            },
        )
        partida_recepcion = recepcion.partidas.get()

        ubicacion_1 = UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Recepción INC5B - Ubicación 1",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.AREA,
            activo=True,
        )
        ubicacion_2 = UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Recepción INC5B - Ubicación 2",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.AREA,
            activo=True,
        )

        contenidos = []
        for ubicacion, cantidad in (
            (ubicacion_1, Decimal("1.25")),
            (ubicacion_2, Decimal("0.75")),
        ):
            contenido = ContenidoReabastecimientoPaquete.objects.create(
                paquete=paquete,
                producto=producto,
                cantidad=cantidad,
                ubicacion_destino=ubicacion,
            )
            contenidos.append(contenido)

            conciliar_contenido_compra(
                partida_recepcion_id=partida_recepcion.pk,
                contenido_id=contenido.pk,
                usuario=self.compras,
            )

        entradas_antes = EntradaInventarioPaquete.objects.count()

        ingresar_reabastecimiento(
            paquete_id=paquete.pk,
            usuario=self.compras,
        )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes + 2,
        )

        for ubicacion, cantidad in (
            (ubicacion_1, Decimal("1.25")),
            (ubicacion_2, Decimal("0.75")),
        ):
            existencia = ExistenciaAlmacen.objects.get(
                producto=producto,
                ubicacion=ubicacion,
            )
            self.assertEqual(existencia.cantidad_total, cantidad)
            self.assertEqual(existencia.cantidad_disponible, cantidad)

        self.assertTrue(
            all(
                EntradaInventarioPaquete.objects.filter(
                    contenido=contenido
                ).exists()
                for contenido in contenidos
            )
        )

    def test_protege_identificacion_paquete_vinculado(self):
        from apps.almacen.forms_paqueteria import PaqueteIdentificacionForm
        from apps.almacen.models import AlmacenFisico
        from apps.almacen.services.paqueteria import actualizar_identificacion

        paquete, partida, contenido = self.preparar_recepcion_con_contenido()

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        def preparar_formulario(**cambios):
            datos = {
                "clasificacion": paquete.clasificacion,
                "almacen_receptor": paquete.almacen_receptor_id,
                "trabajador_destinatario": "",
                "ubicacion_resguardo": "",
                "descripcion_contenido": "Prueba de integridad",
                "observaciones": "",
            }
            datos.update(cambios)
            formulario = PaqueteIdentificacionForm(
                data=datos,
                instance=paquete,
            )
            self.assertTrue(formulario.is_valid(), formulario.errors)
            return formulario

        with self.assertRaises(ErrorPaqueteria):
            actualizar_identificacion(
                paquete_id=paquete.pk,
                form=preparar_formulario(clasificacion="POR_IDENTIFICAR"),
                usuario=self.compras,
            )

        otro_almacen = AlmacenFisico.objects.create(
            empresa="GDS",
            nombre="Almacén alternativo INC5B",
        )

        with self.assertRaises(ErrorPaqueteria):
            actualizar_identificacion(
                paquete_id=paquete.pk,
                form=preparar_formulario(
                    almacen_receptor=otro_almacen.pk,
                ),
                usuario=self.compras,
            )

        paquete.refresh_from_db()

        self.assertEqual(
            paquete.clasificacion,
            paquete.Clasificacion.REABASTECIMIENTO,
        )
        self.assertEqual(
            paquete.almacen_receptor_id,
            self.almacen.pk,
        )

    def test_no_agrega_contenido_despues_de_ingreso(self):
        from apps.almacen.forms_paqueteria import (
            ContenidoReabastecimientoForm,
        )
        from apps.almacen.services.paqueteria import (
            agregar_contenido_reabastecimiento,
        )

        paquete, partida, contenido = (
            self.preparar_recepcion_con_contenido()
        )

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        ingresar_reabastecimiento(
            paquete_id=paquete.pk,
            usuario=self.compras,
        )

        paquete.refresh_from_db()

        self.assertEqual(
            paquete.estado,
            paquete.Estado.INGRESADO_INVENTARIO,
        )

        formulario = ContenidoReabastecimientoForm(
            data={
                "producto": contenido.producto_id,
                "cantidad": "1",
                "ubicacion_destino": contenido.ubicacion_destino_id,
            },
            paquete=paquete,
        )

        self.assertTrue(formulario.is_valid(), formulario.errors)

        cantidad_antes = (
            ContenidoReabastecimientoPaquete.objects
            .filter(paquete=paquete)
            .count()
        )

        with self.assertRaises(ErrorPaqueteria):
            agregar_contenido_reabastecimiento(
                paquete_id=paquete.pk,
                form=formulario,
                usuario=self.compras,
            )

        self.assertEqual(
            ContenidoReabastecimientoPaquete.objects
            .filter(paquete=paquete)
            .count(),
            cantidad_antes,
        )

    def test_no_ingresa_si_cambia_ubicacion_conciliada(self):
        from apps.almacen.models import UbicacionAlmacen

        paquete, partida, contenido = (
            self.preparar_recepcion_con_contenido()
        )

        conciliar_contenido_compra(
            partida_recepcion_id=partida.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )

        otra_ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Destino modificado INC5B",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.AREA,
            activo=True,
        )

        contenido.ubicacion_destino = otra_ubicacion
        contenido.save(update_fields=["ubicacion_destino"])

        entradas_antes = EntradaInventarioPaquete.objects.count()

        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(
                paquete_id=paquete.pk,
                usuario=self.compras,
            )

        self.assertEqual(
            EntradaInventarioPaquete.objects.count(),
            entradas_antes,
        )

    def test_vista_conciliacion_rechaza_partida_inexistente(self):
        from django.urls import reverse
        from apps.compras.models import ConciliacionContenidoCompra

        paquete, partida, contenido = (
            self.preparar_recepcion_con_contenido()
        )

        self.client.force_login(self.compras)

        respuesta = self.client.post(
            reverse(
                "almacen:paqueteria_conciliar_compra",
                args=[paquete.pk],
            ),
            {
                "contenido_id": contenido.pk,
                "partida_recepcion_id": 999999999,
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(
            ConciliacionContenidoCompra.objects.filter(
                contenido=contenido,
            ).exists()
        )
