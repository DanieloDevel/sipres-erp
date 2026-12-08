from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from datetime import timedelta
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from unittest.mock import patch
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import (
    AlmacenFisico,
    CategoriaAlmacen,
    DevolucionLongitudinalAlmacenDetalle,
    ExistenciaAlmacen,
    EvidenciaEntregaAlmacen,
    MovimientoLongitudinalAlmacen,
    MovimientoInventarioAlmacen,
    PlanInventarioLongitudinal,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaLongitudinalAlmacen,
    UbicacionAlmacen,
    UnidadLongitudinalAlmacen,
    UnidadMedidaAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services import (
    ErrorReservaMaterial,
    cerrar_preparacion_para_entrega,
    confirmar_entrega_preparacion,
    generar_vale_preparacion,
    reservar_material_detalle,
)
from apps.almacen.services.conciliacion_materiales import obtener_conciliacion_visita
from apps.almacen.services.longitudinal_operativo import (
    ErrorOperacionLongitudinal,
    activar_control_longitudinal,
    liberar_reservas_longitudinales,
    metraje_pendiente_devolucion_longitudinal,
    registrar_devolucion_longitudinal,
    reservar_unidades_longitudinales,
)
from apps.almacen.services.inventario_longitudinal_preparatorio import (
    modificar_unidad,
    registrar_unidad,
)
from apps.almacen.services.entradas_inventario import (
    ErrorEntradaInventario,
    registrar_entrada_manual,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.ventas.models import Cliente, ExpedienteServicio, RequisicionMaterialVenta
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


def crear_escenario(sufijo="A", *, activar=True, unidades=("10.000", "4.500")):
    usuario = get_user_model().objects.create_superuser(
        username=f"longitudinal-{sufijo}", email=f"long-{sufijo}@example.test"
    )
    almacen = AlmacenFisico.objects.create(
        empresa=AlmacenFisico.Empresa.GDS, nombre=f"Almacén long {sufijo}"
    )
    ubicacion = UbicacionAlmacen.objects.create(
        almacen=almacen, nombre=f"Rack long {sufijo}"
    )
    ubicacion_dos = UbicacionAlmacen.objects.create(
        almacen=almacen, nombre=f"Rack regreso {sufijo}"
    )
    categoria = CategoriaAlmacen.objects.create(nombre=f"Longitudinal {sufijo}")
    metro = UnidadMedidaAlmacen.objects.create(
        nombre=f"Metro {sufijo}", clave="M" if sufijo == "A" else f"M-{sufijo}"
    )
    if metro.clave != "M":
        metro.clave = "M"
        # En escenarios concurrentes se usa una base nueva por prueba; si ya
        # existe M se reutiliza para conservar la regla institucional.
        existente = UnidadMedidaAlmacen.objects.filter(clave="M").first()
        if existente:
            metro.delete()
            metro = existente
        else:
            metro.save(update_fields=["clave"])
    producto = ProductoAlmacen.objects.create(
        codigo=f"LON-{sufijo}",
        nombre=f"Cable longitudinal {sufijo}",
        categoria=categoria,
        unidad=metro,
        ubicacion_predeterminada=ubicacion,
        tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        modalidad_inventario=ProductoAlmacen.ModalidadInventario.LONGITUDINAL,
    )
    plan = PlanInventarioLongitudinal.objects.create(
        producto=producto,
        fotografia={
            "origen": "prueba aislada",
            "unidad_id": metro.pk,
            "unidad": metro.nombre,
            "posiciones": [],
        },
        registrado_por=usuario,
    )
    unidades_creadas = [
        UnidadLongitudinalAlmacen.objects.create(
            plan_preparatorio=plan,
            ubicacion_preparatoria=ubicacion,
            presentacion=UnidadLongitudinalAlmacen.Presentacion.BOBINA,
            estado_uso=UnidadLongitudinalAlmacen.EstadoUso.NUEVO,
            metraje_inicial=Decimal(metraje),
            metraje_actual=Decimal(metraje),
            creado_por=usuario,
        )
        for metraje in unidades
    ]
    if activar:
        activar_control_longitudinal(producto.pk, usuario)
        producto.refresh_from_db()
        for unidad in unidades_creadas:
            unidad.refresh_from_db()
    existencia = ExistenciaAlmacen.objects.filter(
        producto=producto, ubicacion=ubicacion
    ).first()
    existencia_dos = None
    if activar:
        existencia_dos = ExistenciaAlmacen(
            producto=producto,
            ubicacion=ubicacion_dos,
            cantidad_total=Decimal("0.000"),
        )
        existencia_dos._sincronizacion_longitudinal_autorizada = True
        existencia_dos.save()
    cliente = Cliente.objects.create(nombre_comercial=f"Cliente long {sufijo}")
    expediente = ExpedienteServicio.objects.create(
        cliente=cliente, descripcion_solicitud="Prueba longitudinal"
    )
    cotizacion = crear_cotizacion_con_folio_prueba(
        expediente=expediente, cliente=cliente, asunto="Servicio longitudinal"
    )
    requisicion = RequisicionMaterialVenta.objects.create(
        cotizacion=cotizacion,
        expediente=expediente,
        cliente=cliente,
        estado=RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
        resultado_almacen_enviado=True,
        proyectos_reviso_resultado_almacen=True,
    )
    preparacion = PreparacionServicioAlmacen.objects.create(
        requisicion=requisicion,
        estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        iniciada_por=usuario,
        fecha_programada=timezone.localdate() - timedelta(days=1),
    )
    detalle = PreparacionServicioDetalle.objects.create(
        preparacion=preparacion,
        producto=producto,
        origen=PreparacionServicioDetalle.Origen.EXTRA,
        cantidad_objetivo=Decimal("6.000"),
        agregado_por=usuario,
    )
    return {
        "usuario": usuario,
        "almacen": almacen,
        "ubicacion": ubicacion,
        "ubicacion_dos": ubicacion_dos,
        "producto": producto,
        "plan": plan,
        "unidades": unidades_creadas,
        "existencia": existencia,
        "existencia_dos": existencia_dos,
        "preparacion": preparacion,
        "detalle": detalle,
    }


class FlujoLongitudinalOperativoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.e = crear_escenario("A")
        area = Area.objects.create(nombre="Técnicos longitudinales")
        puesto = Puesto.objects.create(nombre="Instalador longitudinal")
        cls.instalador = Trabajador.objects.create(
            nombre="Iván",
            apellido_paterno="Longitudinal",
            sexo=Trabajador.Sexo.MASCULINO,
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
            curp="LOAI000101HVZRRS01",
            rfc="LOAI000101AA1",
            area=area,
            puesto=puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            puede_realizar_instalaciones=True,
        )
        rol, _ = RolSistema.objects.get_or_create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.TECNICOS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            defaults={
                "nombre": "Técnicos - Operativo de área",
                "area": RolSistema.AreaSistema.TECNICOS,
                "jerarquia": RolSistema.Jerarquia.OPERATIVO_AREA,
            },
        )
        usuario_instalador = get_user_model().objects.create_user(
            username="instalador-longitudinal"
        )
        cls.instalador.usuario = usuario_instalador
        cls.instalador.save(update_fields=["usuario", "actualizado_en"])
        PerfilUsuarioSistema.objects.create(
            usuario=usuario_instalador,
            trabajador=cls.instalador,
            rol=rol,
            activo=True,
        )
        cls.e["preparacion"].instaladores_programados.add(cls.instalador)

    def _reservar(self, unidades=None, clave=None):
        return reservar_unidades_longitudinales(
            self.e["detalle"].pk,
            [u.pk for u in (unidades or self.e["unidades"])],
            self.e["usuario"],
            clave or uuid.uuid4(),
        )

    def _vale(self):
        self._reservar([self.e["unidades"][0]])
        cerrar_preparacion_para_entrega(
            self.e["preparacion"].pk, self.e["usuario"]
        )
        vale, _ = generar_vale_preparacion(
            self.e["preparacion"].pk, self.e["usuario"]
        )
        return vale

    def _vale_entregado(self):
        vale = self._vale()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(f"{tipo}.png", b"evidencia"),
                cargada_por=self.e["usuario"],
            )
        confirmar_entrega_preparacion(
            self.e["preparacion"].pk, self.e["usuario"]
        )
        vale.refresh_from_db()
        return vale

    def test_modalidad_no_se_infiere_por_nombre(self):
        producto = ProductoAlmacen.objects.create(
            codigo="BOB-NO-INFERIR",
            nombre="Bobina cable rollo",
            categoria=self.e["producto"].categoria,
            unidad=self.e["producto"].unidad,
        )
        self.assertEqual(
            producto.modalidad_inventario,
            ProductoAlmacen.ModalidadInventario.CONVENCIONAL,
        )

    def test_activacion_explicita_concilia_saldo_con_unidades(self):
        self.assertTrue(self.e["producto"].control_longitudinal)
        self.assertIsNotNone(self.e["producto"].activacion_longitudinal_en)
        self.assertEqual(self.e["existencia"].cantidad_total, Decimal("14.500"))
        self.assertEqual(
            sum((u.metraje_actual for u in self.e["unidades"]), Decimal("0.000")),
            Decimal("14.500"),
        )

    def _bobinas_para_convertir(self):
        bobina = UnidadMedidaAlmacen.objects.create(nombre="Bobina", clave="BOB")
        producto = ProductoAlmacen.objects.create(
            codigo="CONVERTIR-BOBINAS", nombre="Cable medido", categoria=self.e["producto"].categoria,
            unidad=bobina, modalidad_inventario="CONVENCIONAL",
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        usuario = self.e["usuario"]
        ubicacion = self.e["ubicacion"]
        entrada = registrar_entrada_manual(
            producto_id=producto.pk, ubicacion_id=ubicacion.pk, cantidad="2.000",
            motivo="Ingreso de dos bobinas", usuario=usuario, clave_idempotencia=uuid.uuid4(),
        )
        producto.modalidad_inventario = "LONGITUDINAL"
        producto.save(update_fields=["modalidad_inventario", "actualizado_en"])
        unidades = [registrar_unidad(
            producto_id=producto.pk, usuario=usuario, estado=estado, metraje=metros,
            ubicacion_id=ubicacion.pk, motivo="Medición física", clave=uuid.uuid4(),
        )[0] for estado, metros in [("NUEVO", "305.000"), ("USADO", "150.000")]]
        return producto, bobina, entrada, unidades

    def test_conversion_atomica_bobinas_a_metros_con_historial(self):
        producto, bobina, entrada, unidades = self._bobinas_para_convertir()
        plan = PlanInventarioLongitudinal.objects.get(producto=producto)
        fotografia = plan.fotografia
        ids = [u.identificador for u in unidades]
        movimiento = MovimientoInventarioAlmacen.objects.get(pk=entrada.movimiento.pk)
        self.assertEqual(movimiento.unidad_historica, bobina.nombre)
        self.assertEqual(entrada.existencia.cantidad_total, Decimal("2.000"))
        producto, nueva = activar_control_longitudinal(producto.pk, self.e["usuario"])
        self.assertTrue(nueva)
        producto.refresh_from_db()
        self.assertEqual(producto.unidad.clave, "M")
        self.assertEqual(producto.stock_total, Decimal("455.000"))
        self.assertEqual(producto.stock_disponible, Decimal("455.000"))
        entrada.existencia.refresh_from_db()
        self.assertEqual(entrada.existencia.cantidad_total, Decimal("455.000"))
        self.assertEqual(entrada.existencia.cantidad_reservada, Decimal("0.000"))
        plan.refresh_from_db()
        self.assertEqual(plan.fotografia, fotografia)
        self.assertEqual(plan.fotografia["unidad_id"], bobina.pk)
        movimiento.refresh_from_db()
        self.assertEqual(movimiento.unidad_historica, bobina.nombre)
        self.assertEqual(movimiento.saldo_total_posterior, Decimal("2.000"))
        self.client.force_login(self.e["usuario"])
        respuesta = self.client.get(reverse("almacen:existencia_detail", args=[entrada.existencia.pk]))
        self.assertContains(respuesta, "Bobina")
        for u, identificador in zip(unidades, ids):
            u.refresh_from_db()
            self.assertEqual(u.identificador, identificador)
            self.assertEqual(u.existencia_id, entrada.existencia.pk)
            self.assertIsNone(u.plan_preparatorio_id)
        cuenta = MovimientoLongitudinalAlmacen.objects.filter(unidad__in=unidades).count()
        self.assertFalse(activar_control_longitudinal(producto.pk, self.e["usuario"])[1])
        self.assertEqual(MovimientoLongitudinalAlmacen.objects.filter(unidad__in=unidades).count(), cuenta)
        producto.unidad = bobina
        with self.assertRaises(ValidationError):
            producto.save(update_fields=["unidad"])
        producto.refresh_from_db()
        self.assertEqual(producto.unidad.clave, "M")
        metro = producto.unidad
        metro.clave = "OTRA"
        with self.assertRaises(ValidationError):
            metro.save(update_fields=["clave"])
        metro.refresh_from_db()
        self.assertEqual(metro.clave, "M")

    def test_conversion_revierte_unidad_saldo_y_movimientos_si_falla_auditoria(self):
        producto, bobina, entrada, unidades = self._bobinas_para_convertir()
        cuenta = MovimientoLongitudinalAlmacen.objects.filter(unidad__in=unidades).count()
        with patch("apps.almacen.services.longitudinal_operativo.registrar_evento_inventario", side_effect=ValidationError("Fallo simulado")):
            with self.assertRaises(ValidationError):
                activar_control_longitudinal(producto.pk, self.e["usuario"])
        producto.refresh_from_db()
        entrada.existencia.refresh_from_db()
        self.assertEqual(producto.unidad_id, bobina.pk)
        self.assertFalse(producto.control_longitudinal)
        self.assertIsNone(producto.activacion_longitudinal_en)
        self.assertEqual(entrada.existencia.cantidad_total, Decimal("2.000"))
        for u in unidades:
            u.refresh_from_db()
            self.assertIsNotNone(u.plan_preparatorio_id)
            self.assertIsNone(u.existencia_id)
        self.assertEqual(MovimientoLongitudinalAlmacen.objects.filter(unidad__in=unidades).count(), cuenta)

    def test_conversion_bloquea_cambio_previo_de_unidad(self):
        producto, bobina, entrada, unidades = self._bobinas_para_convertir()
        producto.unidad = self.e["producto"].unidad
        with self.assertRaises(ValidationError):
            producto.save(update_fields=["unidad"])
        producto.refresh_from_db()
        self.assertEqual(producto.unidad_id, bobina.pk)

    def test_activacion_requiere_administrador(self):
        from django.core.exceptions import PermissionDenied
        actor = get_user_model().objects.create_user(username="longitudinal-sin-activacion")
        with self.assertRaises(PermissionDenied):
            activar_control_longitudinal(self.e["producto"].pk, actor)

    def test_activacion_rechaza_modalidad_convencional(self):
        producto = ProductoAlmacen.objects.create(
            codigo="CONV-1",
            nombre="Convencional",
            categoria=self.e["producto"].categoria,
            unidad=self.e["producto"].unidad,
        )
        with self.assertRaisesRegex(ErrorOperacionLongitudinal, "modalidad"):
            activar_control_longitudinal(producto.pk, self.e["usuario"])

    def test_identificadores_fisicos_estables(self):
        self.assertTrue(all(u.identificador.startswith("BOB-") for u in self.e["unidades"]))
        self.assertEqual(len({u.identificador for u in self.e["unidades"]}), 2)

    def test_reserva_unidad_completa_no_descuenta_metraje(self):
        unidad = self.e["unidades"][0]
        resultado = self._reservar([unidad])
        unidad.refresh_from_db()
        reserva = ReservaLongitudinalAlmacen.objects.get(unidad=unidad)
        self.assertTrue(resultado.completa)
        self.assertEqual(reserva.metraje_fisico, Decimal("10.000"))
        self.assertEqual(reserva.metraje_aplicado, Decimal("6.000"))
        self.e["existencia"].refresh_from_db()
        self.assertEqual(self.e["existencia"].cantidad_reservada, Decimal("10.000"))
        self.assertEqual(self.e["existencia"].cantidad_disponible, Decimal("4.500"))
        self.assertEqual(unidad.metraje_actual, Decimal("10.000"))

    def test_alta_ajuste_traslado_operativos_y_barrera_convencional(self):
        unidad, nueva = registrar_unidad(
            producto_id=self.e["producto"].pk,
            usuario=self.e["usuario"],
            estado="PEDACERIA",
            metraje="2.500",
            ubicacion_id=self.e["ubicacion"].pk,
            motivo="Alta operativa controlada",
            clave=uuid.uuid4(),
        )
        self.assertTrue(nueva)
        identificador = unidad.identificador
        version = unidad.movimientos.order_by("-pk").values_list("pk", flat=True).first()
        modificar_unidad(
            producto_id=self.e["producto"].pk,
            codigo=unidad.codigo,
            usuario=self.e["usuario"],
            tipo="AJUSTE",
            metraje="2.000",
            motivo="Remedición",
            clave=uuid.uuid4(),
            version=version,
        )
        unidad.refresh_from_db()
        version = unidad.movimientos.order_by("-pk").values_list("pk", flat=True).first()
        modificar_unidad(
            producto_id=self.e["producto"].pk,
            codigo=unidad.codigo,
            usuario=self.e["usuario"],
            tipo="TRASLADO",
            ubicacion_id=self.e["ubicacion_dos"].pk,
            motivo="Reubicación física",
            clave=uuid.uuid4(),
            version=version,
        )
        unidad.refresh_from_db()
        self.assertEqual(unidad.identificador, identificador)
        self.assertEqual(unidad.metraje_actual, Decimal("2.000"))
        self.assertEqual(unidad.existencia.ubicacion_id, self.e["ubicacion_dos"].pk)
        with self.assertRaises(ErrorEntradaInventario):
            registrar_entrada_manual(
                producto_id=self.e["producto"].pk,
                ubicacion_id=self.e["ubicacion"].pk,
                cantidad="1",
                motivo="Vía convencional prohibida",
                usuario=self.e["usuario"],
                clave_idempotencia=uuid.uuid4(),
            )

        self._reservar([self.e["unidades"][0]])
        reservada = self.e["unidades"][0]
        version = reservada.movimientos.order_by("-pk").values_list("pk", flat=True).first()
        with self.assertRaises(ValidationError):
            modificar_unidad(
                producto_id=self.e["producto"].pk,
                codigo=reservada.codigo,
                usuario=self.e["usuario"],
                tipo="AJUSTE",
                metraje="9.000",
                motivo="No permitido",
                clave=uuid.uuid4(),
                version=version,
            )

    def test_caso_305_reserva_80_y_devolucion_218_500(self):
        escenario = crear_escenario(
            "FINAL", unidades=("305.000", "150.000")
        )
        escenario["detalle"].cantidad_objetivo = Decimal("80.000")
        escenario["detalle"].save(update_fields=["cantidad_objetivo", "actualizado_en"])
        escenario["preparacion"].instaladores_programados.add(self.instalador)
        unidad = escenario["unidades"][0]

        reservar_unidades_longitudinales(
            escenario["detalle"].pk,
            [unidad.pk],
            escenario["usuario"],
            uuid.uuid4(),
        )
        escenario["existencia"].refresh_from_db()
        self.assertEqual(escenario["existencia"].cantidad_total, Decimal("455.000"))
        self.assertEqual(escenario["existencia"].cantidad_reservada, Decimal("305.000"))
        self.assertEqual(escenario["existencia"].cantidad_disponible, Decimal("150.000"))

        cerrar_preparacion_para_entrega(
            escenario["preparacion"].pk, escenario["usuario"]
        )
        vale, _ = generar_vale_preparacion(
            escenario["preparacion"].pk, escenario["usuario"]
        )
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(f"final-{tipo}.png", b"evidencia"),
                cargada_por=escenario["usuario"],
            )
        confirmar_entrega_preparacion(
            escenario["preparacion"].pk, escenario["usuario"]
        )
        detalle_vale = vale.detalles_longitudinales.get()
        identificador = detalle_vale.unidad.identificador
        registrar_devolucion_longitudinal(
            vale.pk,
            escenario["usuario"],
            uuid.uuid4(),
            {
                detalle_vale.pk: {
                    "metraje_recuperado": "218.500",
                    "existencia_destino_id": escenario["existencia"].pk,
                    "crear_tramo_recuperado": False,
                    "destino_diferencia": "CONSUMIDO",
                    "observaciones": "86.500 m utilizados y conciliados en el servicio.",
                }
            },
        )
        detalle_vale.unidad.refresh_from_db()
        retorno = DevolucionLongitudinalAlmacenDetalle.objects.get(
            detalle_vale=detalle_vale
        )
        self.assertEqual(detalle_vale.unidad.identificador, identificador)
        self.assertEqual(detalle_vale.unidad.metraje_actual, Decimal("218.500"))
        self.assertEqual(retorno.metraje_diferencia, Decimal("86.500"))
        escenario["existencia"].refresh_from_db()
        self.assertEqual(escenario["existencia"].cantidad_total, Decimal("368.500"))

    def test_varias_unidades_cubren_requerimiento(self):
        self.e["detalle"].cantidad_objetivo = Decimal("12.000")
        self.e["detalle"].save(update_fields=["cantidad_objetivo", "actualizado_en"])
        resultado = self._reservar()
        self.assertTrue(resultado.completa)
        self.assertEqual(resultado.total_unidades, 2)
        self.assertEqual(resultado.metraje_fisico, Decimal("14.500"))
        self.assertEqual(resultado.metraje_aplicado, Decimal("12.000"))

    def test_respaldo_tres_presentaciones_en_misma_operacion(self):
        extra, _ = registrar_unidad(producto_id=self.e["producto"].pk,
            usuario=self.e["usuario"], estado="PEDACERIA", metraje="3.000",
            ubicacion_id=self.e["ubicacion"].pk, motivo="Prueba respaldo", clave=uuid.uuid4())
        resultado = self._reservar([*self.e["unidades"], extra])
        self.assertEqual(resultado.total_unidades, 3)
        self.assertEqual(resultado.metraje_aplicado, Decimal("6.000"))
        self.assertEqual(resultado.metraje_fisico, Decimal("17.500"))
        self.assertEqual(ReservaLongitudinalAlmacen.objects.filter(metraje_aplicado=0).count(), 2)
        self.e["existencia"].refresh_from_db()
        self.assertEqual(self.e["existencia"].cantidad_reservada, Decimal("17.500"))

    def test_agregar_respaldo_despues_de_apartado_e_idempotencia(self):
        primera, segunda = self.e["unidades"]
        self._reservar([primera])
        clave = uuid.uuid4()
        resultado = self._reservar([segunda], clave)
        self.assertEqual(resultado.total_unidades, 2)
        self.assertEqual(resultado.metraje_aplicado, Decimal("0"))
        self.assertTrue(self._reservar([segunda], clave).sin_cambios)
        self.assertEqual(ReservaLongitudinalAlmacen.objects.count(), 2)
        liberar_reservas_longitudinales(self.e["detalle"].pk, self.e["usuario"])
        self.e["existencia"].refresh_from_db()
        self.assertEqual(self.e["existencia"].cantidad_disponible, Decimal("14.500"))

    def test_respaldo_invalido_no_deja_reserva_parcial(self):
        primera, segunda = self.e["unidades"]
        with self.assertRaises(ErrorOperacionLongitudinal):
            self._reservar([primera, primera])
        with self.assertRaises(ErrorOperacionLongitudinal):
            reservar_unidades_longitudinales(self.e["detalle"].pk,
                [primera.pk, 999999999], self.e["usuario"], uuid.uuid4())
        self.assertFalse(ReservaLongitudinalAlmacen.objects.exists())
        self._reservar([primera])
        with self.assertRaises(ErrorOperacionLongitudinal):
            self._reservar([segunda, primera])
        segunda.refresh_from_db()
        self.assertEqual(segunda.estado_operativo, UnidadLongitudinalAlmacen.EstadoOperativo.DISPONIBLE)
        self.assertEqual(ReservaLongitudinalAlmacen.objects.count(), 1)

    def test_respaldo_entrega_y_retorno_individual(self):
        primera, segunda = self.e["unidades"]
        self._reservar([primera, segunda])
        cierre = cerrar_preparacion_para_entrega(self.e["preparacion"].pk, self.e["usuario"])
        self.assertEqual(cierre.total_reservado, Decimal("6"))
        vale, _ = generar_vale_preparacion(self.e["preparacion"].pk, self.e["usuario"])
        self.assertEqual(vale.detalles_longitudinales.count(), 2)
        principal = vale.detalles_longitudinales.get(unidad=primera)
        respaldo = vale.detalles_longitudinales.get(unidad=segunda)
        self.assertEqual(principal.metraje_requerido, Decimal("6"))
        self.assertEqual(respaldo.metraje_requerido, Decimal("0"))
        for tipo in (EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO, EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO):
            EvidenciaEntregaAlmacen.objects.create(vale=vale, tipo=tipo,
                archivo=SimpleUploadedFile(f"respaldo-{tipo}.png", b"evidencia"), cargada_por=self.e["usuario"])
        confirmar_entrega_preparacion(self.e["preparacion"].pk, self.e["usuario"])
        self.e["existencia"].refresh_from_db()
        self.assertEqual(self.e["existencia"].cantidad_total, Decimal("0"))
        estado = segunda.estado_uso
        registrar_devolucion_longitudinal(vale.pk, self.e["usuario"], uuid.uuid4(), {
            principal.pk: {"metraje_recuperado": "4.000", "existencia_destino_id": self.e["existencia"].pk,
                "destino_diferencia": "CONSUMIDO", "observaciones": "6 metros utilizados"},
            respaldo.pk: {"metraje_recuperado": "4.500", "existencia_destino_id": self.e["existencia"].pk,
                "destino_diferencia": "PENDIENTE"},
        })
        segunda.refresh_from_db()
        self.assertEqual(segunda.estado_uso, estado)
        self.assertEqual(segunda.metraje_actual, Decimal("4.500"))
        self.assertEqual(respaldo.detalle_devolucion.metraje_diferencia, Decimal("0"))
        self.e["existencia"].refresh_from_db()
        self.assertEqual(self.e["existencia"].cantidad_total, Decimal("8.500"))

    def test_reserva_idempotente(self):
        clave = uuid.uuid4()
        self._reservar([self.e["unidades"][0]], clave)
        repetida = self._reservar([self.e["unidades"][0]], clave)
        self.assertTrue(repetida.sin_cambios)
        self.assertEqual(ReservaLongitudinalAlmacen.objects.count(), 1)

    def test_no_reserva_unidad_dos_veces(self):
        self._reservar([self.e["unidades"][0]])
        segundo = PreparacionServicioDetalle.objects.create(
            preparacion=self.e["preparacion"],
            producto=self.e["producto"],
            origen=PreparacionServicioDetalle.Origen.EXTRA,
            cantidad_objetivo=Decimal("1.000"),
            agregado_por=self.e["usuario"],
        )
        with self.assertRaisesRegex(ErrorOperacionLongitudinal, "disponible"):
            reservar_unidades_longitudinales(
                segundo.pk,
                [self.e["unidades"][0].pk],
                self.e["usuario"],
                uuid.uuid4(),
            )

    def test_liberacion_restituye_unidad_e_idempotencia(self):
        self._reservar([self.e["unidades"][0]])
        liberar_reservas_longitudinales(self.e["detalle"].pk, self.e["usuario"])
        repetida = liberar_reservas_longitudinales(
            self.e["detalle"].pk, self.e["usuario"]
        )
        self.e["unidades"][0].refresh_from_db()
        self.assertTrue(repetida.sin_cambios)
        self.assertEqual(
            self.e["unidades"][0].estado_operativo,
            UnidadLongitudinalAlmacen.EstadoOperativo.DISPONIBLE,
        )

    def test_servicio_convencional_no_opera_producto_longitudinal(self):
        with self.assertRaisesRegex(ErrorReservaMaterial, "unidades físicas"):
            reservar_material_detalle(self.e["detalle"].pk, self.e["usuario"])

    def test_cierre_usa_metraje_aplicado(self):
        self._reservar([self.e["unidades"][0]])
        resultado = cerrar_preparacion_para_entrega(
            self.e["preparacion"].pk, self.e["usuario"]
        )
        self.assertEqual(resultado.total_reservado, Decimal("6.000"))

    def test_vale_congela_metraje_fisico_y_requerido(self):
        vale = self._vale()
        detalle = vale.detalles_longitudinales.get()
        self.assertEqual(detalle.metraje_fisico, Decimal("10.000"))
        self.assertEqual(detalle.metraje_requerido, Decimal("6.000"))
        self.assertEqual(detalle.identificador, self.e["unidades"][0].identificador)

    def test_generar_vale_no_cambia_unidad(self):
        self._vale()
        self.e["unidades"][0].refresh_from_db()
        self.assertEqual(self.e["unidades"][0].metraje_actual, Decimal("10.000"))
        self.assertEqual(
            self.e["unidades"][0].estado_operativo,
            UnidadLongitudinalAlmacen.EstadoOperativo.RESERVADO,
        )

    def test_entrega_no_consume_metraje(self):
        self._vale_entregado()
        self.e["unidades"][0].refresh_from_db()
        self.assertEqual(self.e["unidades"][0].metraje_actual, Decimal("10.000"))
        self.assertEqual(
            self.e["unidades"][0].estado_operativo,
            UnidadLongitudinalAlmacen.EstadoOperativo.ENTREGADO,
        )

    def test_entrega_idempotente(self):
        vale = self._vale_entregado()
        resultado = confirmar_entrega_preparacion(
            self.e["preparacion"].pk, self.e["usuario"]
        )
        self.assertTrue(resultado.sin_cambios)
        self.assertEqual(vale.detalles_longitudinales.count(), 1)

    def test_devolucion_parcial_preserva_identificador(self):
        vale = self._vale_entregado()
        detalle = vale.detalles_longitudinales.get()
        registrar_devolucion_longitudinal(
            vale.pk,
            self.e["usuario"],
            uuid.uuid4(),
            {
                detalle.pk: {
                    "metraje_recuperado": "3.500",
                    "existencia_destino_id": self.e["existencia_dos"].pk,
                    "destino_diferencia": "CONSUMIDO",
                    "observaciones": "Aplicado al servicio",
                }
            },
        )
        unidad = self.e["unidades"][0]
        unidad.refresh_from_db()
        self.assertEqual(unidad.metraje_actual, Decimal("3.500"))
        self.assertEqual(unidad.existencia_id, self.e["existencia_dos"].pk)
        self.assertEqual(unidad.identificador, detalle.identificador)

    def test_devolucion_como_pedaceria_conserva_origen(self):
        vale = self._vale_entregado()
        detalle = vale.detalles_longitudinales.get()
        registrar_devolucion_longitudinal(
            vale.pk,
            self.e["usuario"],
            uuid.uuid4(),
            {
                detalle.pk: {
                    "metraje_recuperado": "2.250",
                    "existencia_destino_id": self.e["existencia_dos"].pk,
                    "crear_tramo_recuperado": True,
                    "destino_diferencia": "CONSUMIDO",
                    "observaciones": "Tramo separado recuperado",
                }
            },
        )
        retorno = DevolucionLongitudinalAlmacenDetalle.objects.get(
            detalle_vale=detalle
        )
        self.assertTrue(retorno.unidad_recuperada.identificador.startswith("PED-"))
        self.assertEqual(retorno.unidad_recuperada.unidad_origen_id, detalle.unidad_id)

    def test_diferencia_pendiente_no_cierra_vale(self):
        vale = self._vale_entregado()
        detalle = vale.detalles_longitudinales.get()
        registrar_devolucion_longitudinal(
            vale.pk,
            self.e["usuario"],
            uuid.uuid4(),
            {
                detalle.pk: {
                    "metraje_recuperado": "2.000",
                    "existencia_destino_id": self.e["existencia"].pk,
                    "destino_diferencia": "PENDIENTE",
                }
            },
        )
        vale.refresh_from_db()
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.ENTREGADO)
        self.assertEqual(metraje_pendiente_devolucion_longitudinal(detalle), Decimal("8.000"))

    def test_diferencia_explicita_cierra_vale(self):
        vale = self._vale_entregado()
        detalle = vale.detalles_longitudinales.get()
        registrar_devolucion_longitudinal(
            vale.pk,
            self.e["usuario"],
            uuid.uuid4(),
            {
                detalle.pk: {
                    "metraje_recuperado": "2.000",
                    "existencia_destino_id": self.e["existencia"].pk,
                    "destino_diferencia": "CONSUMIDO",
                    "observaciones": "Uso confirmado por Almacén",
                }
            },
        )
        vale.refresh_from_db()
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.VISITA_TERMINADA)

    def test_devolucion_idempotente(self):
        vale = self._vale_entregado()
        detalle = vale.detalles_longitudinales.get()
        clave = uuid.uuid4()
        datos = {
            detalle.pk: {
                "metraje_recuperado": "10.000",
                "existencia_destino_id": self.e["existencia"].pk,
            }
        }
        registrar_devolucion_longitudinal(
            vale.pk, self.e["usuario"], clave, datos
        )
        _, repetida = registrar_devolucion_longitudinal(
            vale.pk, self.e["usuario"], clave, datos
        )
        self.assertTrue(repetida)
        self.assertEqual(DevolucionLongitudinalAlmacenDetalle.objects.count(), 1)

    def test_conciliacion_reporta_entregado_recuperado_y_diferencia(self):
        vale = self._vale_entregado()
        detalle = vale.detalles_longitudinales.get()
        registrar_devolucion_longitudinal(
            vale.pk,
            self.e["usuario"],
            uuid.uuid4(),
            {
                detalle.pk: {
                    "metraje_recuperado": "4.000",
                    "existencia_destino_id": self.e["existencia"].pk,
                    "destino_diferencia": "CONSUMIDO",
                    "observaciones": "Uso documentado",
                }
            },
        )
        conciliacion = obtener_conciliacion_visita(self.e["preparacion"])
        metros = next(item for item in conciliacion["totales_por_unidad"] if item["unidad"] == "m")
        self.assertEqual(metros["entregado"], Decimal("10.000"))
        self.assertEqual(metros["devuelto_bueno"], Decimal("4.000"))
        self.assertEqual(metros["consumido"], Decimal("6.000"))

    def test_rbac_bloquea_post_directo(self):
        usuario = get_user_model().objects.create_user(username="sin-permiso-long")
        self.client.force_login(usuario)
        response = self.client.post(
            reverse(
                "almacen:actualizar_apartado_longitudinal",
                args=[self.e["preparacion"].pk, self.e["detalle"].pk],
            ),
            {
                "accion": "reservar",
                "unidad_id": [self.e["unidades"][0].pk],
                "clave_idempotencia": uuid.uuid4(),
            },
        )
        self.assertNotEqual(response.status_code, 200)
        self.assertFalse(ReservaLongitudinalAlmacen.objects.exists())

    def test_interfaz_muestra_modal_longitudinal(self):
        self.client.force_login(self.e["usuario"])
        response = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.e["preparacion"].pk])
        )
        self.assertContains(response, "Seleccionar unidades físicas")
        self.assertContains(response, self.e["unidades"][0].identificador)


class ConcurrenciaReservaLongitudinalTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.e = crear_escenario("C", unidades=("8.000",))
        self.segundo = PreparacionServicioDetalle.objects.create(
            preparacion=self.e["preparacion"],
            producto=self.e["producto"],
            origen=PreparacionServicioDetalle.Origen.EXTRA,
            cantidad_objetivo=Decimal("2.000"),
            agregado_por=self.e["usuario"],
        )

    def test_dos_solicitudes_simultaneas_no_sobreapartan(self):
        unidad_id = self.e["unidades"][0].pk
        usuario_id = self.e["usuario"].pk

        def ejecutar(detalle_id):
            close_old_connections()
            usuario = get_user_model().objects.get(pk=usuario_id)
            try:
                reservar_unidades_longitudinales(
                    detalle_id, [unidad_id], usuario, uuid.uuid4()
                )
                return "ok"
            except ErrorOperacionLongitudinal:
                return "bloqueada"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(
                pool.map(ejecutar, [self.e["detalle"].pk, self.segundo.pk])
            )
        self.assertEqual(sorted(resultados), ["bloqueada", "ok"])
        self.assertEqual(
            ReservaLongitudinalAlmacen.objects.filter(
                estado=ReservaLongitudinalAlmacen.Estado.ACTIVA
            ).count(),
            1,
        )
