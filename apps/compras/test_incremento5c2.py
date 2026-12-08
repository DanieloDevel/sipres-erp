from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
"""INC 5C.2: ingreso y reservas protegidas para destinos de servicio."""

from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse

from apps.almacen.models import (
    ContenidoReabastecimientoPaquete,
    EntradaInventarioPaquete,
    ExistenciaAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ReservaMaterialAlmacen,
    ValidacionRequisicionAlmacen,
)
from apps.almacen.services.paqueteria import ErrorPaqueteria, ingresar_reabastecimiento
from apps.compras.models import (
    AsignacionDestinoContenidoCompra,
    DestinoSolicitudCompra,
    IngresoProtegidoDestinoCompra,
)
from apps.compras.services.conciliaciones import conciliar_contenido_compra
from apps.compras.services.destinos_recepcion import asignar_contenido_a_destino
from apps.compras.services.recepciones import registrar_recepcion_compra
from apps.sistema.models import ModuloSistema, PermisoUsuarioModulo
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    ProductoCotizable,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
)

from . import test_incremento3 as inc3
from . import test_incremento4 as inc4
from . import test_incremento5 as inc5
from . import test_incremento5b as inc5b


class ComprasIncrementoCincoC2Tests(TestCase):
    enviar = inc3.ComprasIncrementoTresTests.enviar
    autorizacion_aprobada = inc4.ComprasIncrementoCuatroTests.autorizacion_aprobada
    crear_orden = inc4.ComprasIncrementoCuatroTests.crear_orden
    preparar_envio = inc5.ComprasIncrementoCincoTests.preparar_envio
    paquete = inc5.ComprasIncrementoCincoTests.paquete
    preparar_recepcion_con_contenido = (
        inc5b.ComprasIncrementoCincoBTests.preparar_recepcion_con_contenido
    )

    def setUp(self):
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

    def _configurar_origen_servicio(self, *, mixto=False):
        cliente = Cliente.objects.create(nombre_comercial="Cliente INC 5C.2")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Servicio protegido INC 5C.2"
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente, cliente=cliente, asunto="Material protegido"
        )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
            resultado_almacen_enviado=True,
            proyectos_reviso_resultado_almacen=True,
        )
        concepto = ProductoCotizable.objects.create(
            nombre="Material protegido",
            descripcion_cotizacion="Material protegido",
            tipo=ProductoCotizable.TipoConcepto.MATERIAL,
            unidad_cotizacion="PZA",
        )
        detalle_requisicion = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=requisicion,
            producto_cotizable=concepto,
            partida=1,
            tipo="MATERIAL",
            descripcion="Material protegido",
            cantidad_requerida=Decimal("2.00"),
            unidad="PZA",
        )
        validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=requisicion,
            detalle_requisicion=detalle_requisicion,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            producto_exacto=self.producto,
            cantidad_requerida=Decimal("2.00"),
            cantidad_cubierta=Decimal("0.00"),
            decision_proyectos=(
                ValidacionRequisicionAlmacen.DecisionProyectos.USAR_PARCIAL_Y_COMPRAR
                if mixto
                else ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_SOLICITADO
            ),
            decision_proyectos_por=self.compras,
        )
        self.solicitud.origen = self.solicitud.Origen.SERVICIO
        self.solicitud.requisicion_origen = requisicion
        self.solicitud.almacen_solicitante = None
        self.solicitud.save(update_fields=[
            "origen", "requisicion_origen", "almacen_solicitante",
        ])
        self.partida.validacion_origen = validacion
        self.partida.save(update_fields=["validacion_origen"])
        destino_servicio = DestinoSolicitudCompra.objects.create(
            partida=self.partida,
            tipo=DestinoSolicitudCompra.Tipo.SERVICIO,
            detalle_requisicion=detalle_requisicion,
            cantidad_asignada=Decimal("1.00" if mixto else "2.00"),
        )
        destino_stock = None
        if mixto:
            destino_stock = DestinoSolicitudCompra.objects.create(
                partida=self.partida,
                tipo=DestinoSolicitudCompra.Tipo.STOCK,
                almacen_destino=self.almacen,
                cantidad_asignada=Decimal("1.00"),
            )
        return requisicion, detalle_requisicion, destino_servicio, destino_stock

    def _crear_preparacion(self, requisicion, detalle_requisicion, *, numero=1, objetivo="2"):
        preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=numero,
            estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,
            fecha_solicitud=(
                None if numero == 1 else requisicion.creado_en
            ),
        )
        return PreparacionServicioDetalle.objects.create(
            preparacion=preparacion,
            detalle_requisicion=detalle_requisicion,
            producto=self.producto,
            cantidad_cotizada=Decimal(objetivo),
            cantidad_objetivo=Decimal(objetivo),
            estado=PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL,
        )
    def escenario_servicio(self, *, crear_preparacion=True, mixto=False):
        requisicion, detalle_req, destino_servicio, destino_stock = (
            self._configurar_origen_servicio(mixto=mixto)
        )
        paquete, partida_recepcion, contenido = self.preparar_recepcion_con_contenido()
        conciliacion = conciliar_contenido_compra(
            partida_recepcion_id=partida_recepcion.pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )
        if mixto:
            asignar_contenido_a_destino(
                conciliacion_id=conciliacion.pk,
                destino_id=destino_servicio.pk,
                cantidad="0.50",
                usuario=self.compras,
                clave_idempotencia=uuid4(),
            )
            asignar_contenido_a_destino(
                conciliacion_id=conciliacion.pk,
                destino_id=destino_stock.pk,
                cantidad="0.50",
                usuario=self.compras,
                clave_idempotencia=uuid4(),
            )
        else:
            asignar_contenido_a_destino(
                conciliacion_id=conciliacion.pk,
                destino_id=destino_servicio.pk,
                cantidad="1.00",
                usuario=self.compras,
                clave_idempotencia=uuid4(),
            )
        detalle_preparacion = None
        if crear_preparacion:
            detalle_preparacion = self._crear_preparacion(
                requisicion, detalle_req, objetivo="2"
            )
        return {
            "paquete": paquete,
            "contenido": contenido,
            "conciliacion": conciliacion,
            "destino": destino_servicio,
            "requisicion": requisicion,
            "detalle_requisicion": detalle_req,
            "detalle_preparacion": detalle_preparacion,
        }

    def test_ingreso_crea_reserva_exacta_y_trazabilidad(self):
        escenario = self.escenario_servicio()
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        entrada = EntradaInventarioPaquete.objects.get(
            contenido=escenario["contenido"]
        )
        reserva = ReservaMaterialAlmacen.objects.get(
            detalle_preparacion=escenario["detalle_preparacion"]
        )
        traza = IngresoProtegidoDestinoCompra.objects.get(
            asignacion__conciliacion=escenario["conciliacion"]
        )
        self.assertEqual(entrada.cantidad, Decimal("1.00"))
        self.assertEqual(reserva.cantidad, Decimal("1.00"))
        self.assertEqual(traza.entrada_inventario, entrada)
        self.assertEqual(traza.reserva, reserva)
        entrada.existencia.refresh_from_db()
        self.assertEqual(entrada.existencia.cantidad_total, Decimal("1.00"))
        self.assertEqual(entrada.existencia.cantidad_reservada, Decimal("1.00"))
        self.assertEqual(entrada.existencia.cantidad_disponible, Decimal("0.00"))
        escenario["detalle_preparacion"].refresh_from_db()
        self.assertEqual(
            escenario["detalle_preparacion"].estado,
            PreparacionServicioDetalle.Estado.PARCIAL,
        )

    def test_paquete_mixto_reserva_servicio_y_deja_stock_disponible(self):
        escenario = self.escenario_servicio(mixto=True)
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        existencia = EntradaInventarioPaquete.objects.get(
            contenido=escenario["contenido"]
        ).existencia
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("1.00"))
        self.assertEqual(existencia.cantidad_reservada, Decimal("0.50"))
        self.assertEqual(existencia.cantidad_disponible, Decimal("0.50"))

    def test_sin_preparacion_rechaza_sin_modificar_stock(self):
        escenario = self.escenario_servicio(crear_preparacion=False)
        with self.assertRaisesRegex(ErrorPaqueteria, "preparación operativa"):
            ingresar_reabastecimiento(
                paquete_id=escenario["paquete"].pk, usuario=self.compras
            )
        self.assertFalse(EntradaInventarioPaquete.objects.exists())
        self.assertFalse(IngresoProtegidoDestinoCompra.objects.exists())

    def test_preparacion_ambigua_rechaza(self):
        escenario = self.escenario_servicio()
        self._crear_preparacion(
            escenario["requisicion"],
            escenario["detalle_requisicion"],
            numero=2,
            objetivo="2",
        )
        with self.assertRaisesRegex(ErrorPaqueteria, "varias preparaciones"):
            ingresar_reabastecimiento(
                paquete_id=escenario["paquete"].pk, usuario=self.compras
            )
        self.assertFalse(EntradaInventarioPaquete.objects.exists())

    def test_partida_ya_reservada_rechaza_sin_absorber_stock(self):
        escenario = self.escenario_servicio()
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=escenario["contenido"].ubicacion_destino,
            cantidad_total=Decimal("2.00"),
            cantidad_reservada=Decimal("2.00"),
        )
        ReservaMaterialAlmacen.objects.create(
            detalle_preparacion=escenario["detalle_preparacion"],
            existencia=existencia,
            cantidad=Decimal("2.00"),
            reservada_por=self.compras,
        )
        with self.assertRaisesRegex(ErrorPaqueteria, "pendiente real"):
            ingresar_reabastecimiento(
                paquete_id=escenario["paquete"].pk, usuario=self.compras
            )
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("2.00"))
        self.assertEqual(existencia.cantidad_reservada, Decimal("2.00"))
        self.assertFalse(EntradaInventarioPaquete.objects.exists())

    def test_rollback_total_si_falla_trazabilidad_de_reserva(self):
        escenario = self.escenario_servicio()
        with patch(
            "apps.almacen.services.ingresos_compras.IngresoProtegidoDestinoCompra.objects.create",
            side_effect=RuntimeError("fallo deliberado"),
        ):
            with self.assertRaises(RuntimeError):
                ingresar_reabastecimiento(
                    paquete_id=escenario["paquete"].pk, usuario=self.compras
                )
        self.assertFalse(EntradaInventarioPaquete.objects.exists())
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        escenario["contenido"].refresh_from_db()
        self.assertFalse(escenario["contenido"].ingresado)

    def test_reintento_no_duplica_entrada_ni_reserva(self):
        escenario = self.escenario_servicio()
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        with self.assertRaisesRegex(ErrorPaqueteria, "ya fue ingresado"):
            ingresar_reabastecimiento(
                paquete_id=escenario["paquete"].pk, usuario=self.compras
            )
        self.assertEqual(EntradaInventarioPaquete.objects.count(), 1)
        self.assertEqual(ReservaMaterialAlmacen.objects.count(), 1)
        self.assertEqual(IngresoProtegidoDestinoCompra.objects.count(), 1)

    def test_permiso_insuficiente_rechaza(self):
        escenario = self.escenario_servicio()
        with self.assertRaises(PermissionDenied):
            ingresar_reabastecimiento(
                paquete_id=escenario["paquete"].pk, usuario=self.sin_permiso
            )
        self.assertFalse(EntradaInventarioPaquete.objects.exists())

    def test_post_asignacion_destino_respeta_permiso_y_registra(self):
        escenario = self.escenario_servicio()
        AsignacionDestinoContenidoCompra.objects.all().delete()
        url = reverse(
            "almacen:paqueteria_asignar_destino",
            args=[escenario["paquete"].pk],
        )
        datos = {
            "conciliacion_id": escenario["conciliacion"].pk,
            "destino_id": escenario["destino"].pk,
            "cantidad": "1.00",
            "clave_idempotencia": str(uuid4()),
        }
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(url, datos).status_code, 403)
        self.assertFalse(AsignacionDestinoContenidoCompra.objects.exists())
        self.client.force_login(self.compras)
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(AsignacionDestinoContenidoCompra.objects.count(), 1)

    def test_detalle_muestra_destinos_y_pendientes(self):
        escenario = self.escenario_servicio()
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse(
            "almacen:paqueteria_detalle", args=[escenario["paquete"].pk]
        ))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Destinos de los contenidos")
        self.assertContains(respuesta, "Distribución completa")
        self.assertContains(respuesta, "Confirmar ingreso protegido")

    def test_dos_recepciones_parciales_completan_la_preparacion(self):
        escenario = self.escenario_servicio()
        ingresar_reabastecimiento(
            paquete_id=escenario["paquete"].pk, usuario=self.compras
        )
        primera_recepcion = escenario["conciliacion"].partida_recepcion.recepcion
        partida_envio = escenario["conciliacion"].partida_recepcion.partida_envio
        segundo_paquete = self.paquete()
        segunda_recepcion = registrar_recepcion_compra(
            envio_id=primera_recepcion.envio_id,
            paquete_id=segundo_paquete.pk,
            usuario=self.compras,
            partidas={partida_envio.pk: ("1", "1", "0")},
        )
        contenido = ContenidoReabastecimientoPaquete.objects.create(
            paquete=segundo_paquete,
            producto=self.producto,
            cantidad=Decimal("1.00"),
            ubicacion_destino=escenario["contenido"].ubicacion_destino,
        )
        conciliacion = conciliar_contenido_compra(
            partida_recepcion_id=segunda_recepcion.partidas.get().pk,
            contenido_id=contenido.pk,
            usuario=self.compras,
        )
        asignar_contenido_a_destino(
            conciliacion_id=conciliacion.pk,
            destino_id=escenario["destino"].pk,
            cantidad="1.00",
            usuario=self.compras,
            clave_idempotencia=uuid4(),
        )
        ingresar_reabastecimiento(paquete_id=segundo_paquete.pk, usuario=self.compras)
        escenario["detalle_preparacion"].refresh_from_db()
        self.assertEqual(
            escenario["detalle_preparacion"].estado,
            PreparacionServicioDetalle.Estado.APARTADO,
        )
        self.assertEqual(
            sum(
                ReservaMaterialAlmacen.objects.filter(
                    detalle_preparacion=escenario["detalle_preparacion"],
                    estado=ReservaMaterialAlmacen.Estado.ACTIVA,
                ).values_list("cantidad", flat=True),
                Decimal("0"),
            ),
            Decimal("2.00"),
        )

    def test_rc2b_servicio_guiado_reserva_solo_al_ingresar(self):
        from apps.almacen.models import PaqueteAlmacen, UbicacionAlmacen
        from apps.almacen.services.recepcion_guiada import verificar_recepcion_guiada
        requisicion, detalle_req, destino, _ = self._configurar_origen_servicio()
        self._crear_preparacion(requisicion, detalle_req, objetivo='2')
        envio, partida = self.preparar_envio()
        ubicacion = UbicacionAlmacen.objects.create(almacen=self.almacen, nombre='Servicio RC2B')
        self.producto.ubicacion_predeterminada = ubicacion
        self.producto.save(update_fields=['ubicacion_predeterminada'])
        paquete = PaqueteAlmacen.objects.create(orden_compra_esperada=envio.orden,
            clasificacion='SERVICIO', almacen_receptor=self.almacen, recibido_por=self.compras)
        recepcion, bloqueo = verificar_recepcion_guiada(paquete_id=paquete.pk, envio_id=envio.pk,
            cantidades={partida.pk:('1','0')}, usuario=self.compras)
        self.assertEqual(bloqueo, '')
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        self.client.force_login(self.compras)
        detalle = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
        self.assertContains(detalle, 'Confirmar ingreso y reserva')
        ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.compras)
        existencia = ExistenciaAlmacen.objects.get()
        self.assertEqual(existencia.cantidad_total, Decimal('1'))
        self.assertEqual(existencia.cantidad_reservada, Decimal('1'))
        self.assertEqual(existencia.cantidad_disponible, Decimal('0'))
