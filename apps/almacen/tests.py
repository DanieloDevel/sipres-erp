from decimal import Decimal
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.almacen.forms import ExistenciaAlmacenForm
from apps.almacen.models import (
    AlmacenFisico,
    BajaAlmacen,
    CategoriaAlmacen,
    ConclusionVisitaAlmacen,
    CorreccionDevolucionAlmacen,
    CorreccionValidacionAlmacen,
    CuarentenaAlmacen,
    DevolucionAlmacenDetalle,
    ExistenciaAlmacen,
    EvidenciaEntregaAlmacen,
    IncidenciaDevolucionAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
    ValidacionRequisicionAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services import (
    ErrorCierrePreparacion,
    ErrorReservaMaterial,
    ErrorEntregaAlmacen,
    ErrorDevolucionAlmacen,
    ErrorResolucionAlmacen,
    ErrorBajaAlmacen,
    ErrorConclusionVisita,
    aplicar_baja,
    cargar_formato_baja,
    cerrar_preparacion_para_entrega,
    liberar_reservas_detalle,
    generar_vale_preparacion,
    confirmar_entrega_preparacion,
    crear_preparacion_siguiente_visita,
    cerrar_servicio_desde_visita,
    cantidad_consumida_detalle,
    cantidad_disponible_devolucion_detalle,
    registrar_devolucion_vale,
    registrar_conclusion_visita,
    solicitar_correccion_devolucion,
    resolver_correccion_devolucion,
    reservar_material_detalle,
    resolver_cuarentena,
    resolver_incidencia,
    generar_formato_baja,
    solicitar_baja,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
)
from apps.almacen.views import generar_preparacion_servicio


class FlujoDecisionProyectosTests(TestCase):
    def setUp(self):
        modulo, _ = ModuloSistema.objects.get_or_create(
            clave="PROYECTOS", defaults={"nombre": "Proyectos"},
        )
        rol, _ = RolSistema.objects.get_or_create(
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
            defaults={"nombre": "Proyectos - Operativo pruebas"},
        )
        PermisoRolModulo.objects.update_or_create(
            rol=rol, modulo=modulo,
            defaults={"puede_ver": True, "puede_crear": True, "puede_editar": True},
        )
        self.proyectos = get_user_model().objects.create_user("proyectos-prueba", password="prueba")
        PerfilUsuarioSistema.objects.create(usuario=self.proyectos, rol=rol)
        self.sin_permiso = get_user_model().objects.create_user("ventas-sin-proyectos", password="prueba")
        self.admin_almacen = get_user_model().objects.create_superuser("admin-almacen", "admin@test", "prueba")

        cliente = Cliente.objects.create(nombre_comercial="Cliente decisión técnica")
        expediente = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Servicio técnico")
        cotizacion = Cotizacion.objects.create(expediente=expediente, cliente=cliente, asunto="Cotización", estado="ACEPTADA")
        self.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=expediente, cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES,
            resultado_almacen_enviado=True,
        )
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=self.requisicion, partida=1, tipo="MATERIAL",
            descripcion="Material solicitado", cantidad_requerida=Decimal("2.00"),
        )
        almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén técnico")
        ubicacion = UbicacionAlmacen.objects.create(almacen=almacen, nombre="Rack técnico")
        categoria = CategoriaAlmacen.objects.create(nombre="Alternativas técnicas")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza técnica", clave="PZT")
        self.original = ProductoAlmacen.objects.create(
            codigo="TEC-ORIG", nombre="Producto original", categoria=categoria,
            unidad=unidad, tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        self.alternativa = ProductoAlmacen.objects.create(
            codigo="TEC-ALT", nombre="Producto alternativo", categoria=categoria,
            unidad=unidad, tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
            ubicacion_predeterminada=ubicacion,
        )
        ExistenciaAlmacen.objects.create(
            producto=self.alternativa, ubicacion=ubicacion, cantidad_total=Decimal("5.00"),
        )
        self.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=self.requisicion, detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA,
            producto_exacto=self.original, producto_alternativo=self.alternativa,
            cantidad_requerida=Decimal("2.00"), cantidad_disponible_alternativa=Decimal("5.00"),
            cantidad_cubierta=Decimal("2.00"),
        )
        self.url_resultado = reverse("ventas:proyectos_resultado_almacen", args=[self.requisicion.pk])
        self.url_decidir = reverse(
            "ventas:requisicion_material_decidir_validacion_proyectos",
            args=[self.requisicion.pk, self.validacion.pk],
        )
        self.url_confirmar = reverse(
            "ventas:requisicion_material_confirmar_decisiones_proyectos",
            args=[self.requisicion.pk],
        )

    def decidir(self, decision):
        self.client.force_login(self.proyectos)
        return self.client.post(self.url_decidir, {"decision_proyectos": decision})

    def test_permisos_separan_ventas_de_proyectos(self):
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(self.url_resultado).status_code, 403)
        self.assertEqual(self.client.post(self.url_decidir, {"decision_proyectos": "ACEPTAR_ALTERNATIVA"}).status_code, 403)
        self.assertEqual(self.client.post(self.url_confirmar).status_code, 403)
        self.client.force_login(self.proyectos)
        self.assertEqual(self.client.get(self.url_resultado).status_code, 200)

    def test_alternativa_inicia_pendiente_y_no_permite_preparacion(self):
        self.assertEqual(self.validacion.decision_proyectos, "PENDIENTE")
        with self.assertRaisesMessage(ValueError, "Proyectos todavía no termina"):
            generar_preparacion_servicio(self.requisicion, self.proyectos)

    def test_almacen_envia_resultado_a_proyectos(self):
        self.requisicion.resultado_almacen_enviado = False
        self.requisicion.save(update_fields=["resultado_almacen_enviado"])
        self.client.force_login(self.admin_almacen)

        respuesta = self.client.post(
            reverse(
                "almacen:finalizar_validacion_requisicion",
                args=[self.requisicion.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)
        self.requisicion.refresh_from_db()
        self.assertTrue(self.requisicion.resultado_almacen_enviado)
        self.assertEqual(
            self.requisicion.resultado_almacen_enviado_por,
            self.admin_almacen,
        )
        self.assertFalse(self.requisicion.proyectos_reviso_resultado_almacen)
        self.assertIn("enviada a Proyectos", self.requisicion.observaciones)

    def test_proyectos_acepta_alternativa_y_llega_a_preparacion(self):
        self.decidir("ACEPTAR_ALTERNATIVA")
        self.client.post(self.url_confirmar)
        self.requisicion.refresh_from_db()
        self.assertTrue(self.requisicion.proyectos_reviso_resultado_almacen)
        preparacion, _ = generar_preparacion_servicio(self.requisicion, self.proyectos)
        partida = preparacion.detalles.get()
        self.assertEqual(partida.producto, self.alternativa)
        self.assertEqual(partida.cantidad_objetivo, Decimal("2.00"))

    def test_proyectos_descarta_alternativa_y_orienta_original_a_compra(self):
        self.decidir("COMPRAR_SOLICITADO")
        self.client.post(self.url_confirmar)
        self.requisicion.refresh_from_db()
        self.assertEqual(self.requisicion.estado, RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS)
        preparacion, _ = generar_preparacion_servicio(self.requisicion, self.proyectos)
        partida = preparacion.detalles.get()
        self.assertEqual(partida.producto, self.original)
        self.assertEqual(partida.estado, PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL)

    def test_confirmar_dos_veces_no_reescribe_auditoria(self):
        self.decidir("ACEPTAR_ALTERNATIVA")
        self.client.post(self.url_confirmar)
        self.requisicion.refresh_from_db()
        fecha = self.requisicion.fecha_revision_resultado_proyectos
        self.client.post(self.url_confirmar)
        self.requisicion.refresh_from_db()
        self.assertEqual(self.requisicion.fecha_revision_resultado_proyectos, fecha)

    def test_reapertura_invalida_decision_de_proyectos(self):
        self.decidir("ACEPTAR_ALTERNATIVA")
        self.client.force_login(self.admin_almacen)
        self.client.post(
            reverse("almacen:reabrir_validacion_requisicion", args=[self.requisicion.pk, self.validacion.pk]),
            {"motivo": "Cambió la propuesta técnica"},
        )
        self.validacion.refresh_from_db()
        self.requisicion.refresh_from_db()
        self.assertEqual(self.validacion.decision_proyectos, "PENDIENTE")
        self.assertFalse(self.requisicion.proyectos_reviso_resultado_almacen)


class ExistenciaAlmacenInvariantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Principal pruebas",
        )
        ubicacion = UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre="Rack pruebas",
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Categoría pruebas")
        unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza",
            clave="PZA-TEST",
        )
        producto = ProductoAlmacen.objects.create(
            codigo="TEST-001",
            nombre="Producto pruebas",
            categoria=categoria,
            unidad=unidad,
        )
        cls.existencia = ExistenciaAlmacen.objects.create(
            producto=producto,
            ubicacion=ubicacion,
            cantidad_total=Decimal("10.00"),
            cantidad_reservada=Decimal("3.00"),
        )

    def test_disponible_se_calcula_desde_total_y_reservado(self):
        self.assertEqual(self.existencia.cantidad_disponible, Decimal("7.00"))

    def test_modelo_rechaza_reserva_superior_al_total(self):
        self.existencia.cantidad_reservada = Decimal("11.00")

        with self.assertRaises(ValidationError):
            self.existencia.save()

    def test_constraint_rechaza_actualizacion_directa_invalida(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ExistenciaAlmacen.objects.filter(pk=self.existencia.pk).update(
                    cantidad_reservada=Decimal("11.00"),
                    cantidad_disponible=Decimal("-1.00"),
                )

    def test_formulario_ordinario_no_edita_cantidad_reservada(self):
        self.assertNotIn("cantidad_reservada", ExistenciaAlmacenForm().fields)


class ReaperturaValidacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="almacen-prueba",
            email="almacen@example.test",
            password="prueba",
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente pruebas")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de reapertura",
        )
        cotizacion = Cotizacion.objects.create(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización pruebas",
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
            resultado_almacen_enviado=True,
            proyectos_reviso_resultado_almacen=True,
        )
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion,
            partida=1,
            tipo="MATERIAL",
            descripcion="Material de prueba",
            cantidad_requerida=Decimal("1.00"),
        )
        cls.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=cls.requisicion,
            detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
            cantidad_requerida=Decimal("1.00"),
            cantidad_cubierta=Decimal("1.00"),
        )

    def test_no_reabre_despues_de_confirmacion_final_proyectos(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse(
                "almacen:reabrir_validacion_requisicion",
                args=[self.requisicion.pk, self.validacion.pk],
            ),
            {"motivo": "Intento posterior a confirmación"},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(
            CorreccionValidacionAlmacen.objects.filter(
                validacion=self.validacion,
            ).exists()
        )
        self.requisicion.refresh_from_db()
        self.assertTrue(self.requisicion.proyectos_reviso_resultado_almacen)


class ReservaMaterialServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="reservas-prueba",
            email="reservas@example.test",
            password="prueba",
        )
        almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén reservas",
        )
        cls.ubicacion_secundaria = UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre="Rack secundario",
        )
        cls.ubicacion_preferida = UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre="Rack preferido",
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Reservas")
        unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza",
            clave="PZA-RES",
        )
        cls.producto = ProductoAlmacen.objects.create(
            codigo="RES-001",
            nombre="Producto reservable",
            categoria=categoria,
            unidad=unidad,
            ubicacion_predeterminada=cls.ubicacion_preferida,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cls.existencia_secundaria = ExistenciaAlmacen.objects.create(
            producto=cls.producto,
            ubicacion=cls.ubicacion_secundaria,
            cantidad_total=Decimal("3.00"),
        )
        cls.existencia_preferida = ExistenciaAlmacen.objects.create(
            producto=cls.producto,
            ubicacion=cls.ubicacion_preferida,
            cantidad_total=Decimal("2.00"),
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente reservas")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de reservas",
        )
        cotizacion = Cotizacion.objects.create(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización reservas",
        )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
            resultado_almacen_enviado=True,
            proyectos_reviso_resultado_almacen=True,
        )
        cls.preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,
            iniciada_por=cls.usuario,
        )
        cls.detalle = PreparacionServicioDetalle.objects.create(
            preparacion=cls.preparacion,
            producto=cls.producto,
            origen=PreparacionServicioDetalle.Origen.EXTRA,
            cantidad_objetivo=Decimal("4.00"),
            agregado_por=cls.usuario,
        )
        area = Area.objects.create(nombre="Técnicos")
        puesto = Puesto.objects.create(nombre="Operativo de área")
        cls.instalador = Trabajador.objects.create(
            nombre="Iván",
            apellido_paterno="Instalador",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="TEST000101HVZRRS01",
            rfc="TEST000101AA1",
            area=area,
            puesto=puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )
        site_survey = SiteSurveyEntrada.objects.create(
            folio_externo="SS-ALMACEN-PRUEBA",
            titulo_proyecto="Prueba de entrega",
            cliente_nombre=cliente.nombre_comercial,
            cliente_direccion="Dirección de prueba",
            expediente=expediente,
            cotizacion=cotizacion,
        )
        SiteSurveyInstaladorAsignado.objects.create(
            site_survey=site_survey,
            trabajador=cls.instalador,
            nombre_snapshot=cls.instalador.nombre_completo,
        )

    def test_reserva_por_ubicacion_prioriza_predeterminada(self):
        resultado = reservar_material_detalle(self.detalle.pk, self.usuario)

        self.assertTrue(resultado.completa)
        self.assertEqual(resultado.cantidad_modificada, Decimal("4.00"))
        reservas = {
            reserva.existencia_id: reserva.cantidad
            for reserva in ReservaMaterialAlmacen.objects.filter(
                detalle_preparacion=self.detalle,
                estado=ReservaMaterialAlmacen.Estado.ACTIVA,
            )
        }
        self.assertEqual(reservas[self.existencia_preferida.pk], Decimal("2.00"))
        self.assertEqual(reservas[self.existencia_secundaria.pk], Decimal("2.00"))

        self.detalle.refresh_from_db()
        self.existencia_preferida.refresh_from_db()
        self.existencia_secundaria.refresh_from_db()
        self.assertEqual(
            self.detalle.estado,
            PreparacionServicioDetalle.Estado.APARTADO,
        )
        self.assertEqual(
            self.existencia_preferida.cantidad_disponible,
            Decimal("0.00"),
        )
        self.assertEqual(
            self.existencia_secundaria.cantidad_disponible,
            Decimal("1.00"),
        )

    def test_reservar_dos_veces_no_duplica(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        segundo_resultado = reservar_material_detalle(self.detalle.pk, self.usuario)

        self.assertTrue(segundo_resultado.sin_cambios)
        self.assertEqual(
            ReservaMaterialAlmacen.objects.filter(
                detalle_preparacion=self.detalle,
                estado=ReservaMaterialAlmacen.Estado.ACTIVA,
            ).count(),
            2,
        )
        self.assertEqual(self.producto.stock_reservado, Decimal("4.00"))

    def test_stock_insuficiente_genera_reserva_parcial(self):
        self.detalle.cantidad_objetivo = Decimal("7.00")
        self.detalle.save(update_fields=["cantidad_objetivo", "actualizado_en"])

        resultado = reservar_material_detalle(self.detalle.pk, self.usuario)

        self.assertFalse(resultado.completa)
        self.assertEqual(resultado.cantidad_reservada, Decimal("5.00"))
        self.assertEqual(resultado.cantidad_pendiente, Decimal("2.00"))
        self.detalle.refresh_from_db()
        self.assertEqual(
            self.detalle.estado,
            PreparacionServicioDetalle.Estado.PARCIAL,
        )

        repetido = reservar_material_detalle(self.detalle.pk, self.usuario)
        self.assertTrue(repetido.sin_cambios)
        self.assertEqual(self.producto.stock_reservado, Decimal("5.00"))

    def test_liberar_restaura_existencias_y_es_idempotente(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)

        resultado = liberar_reservas_detalle(self.detalle.pk, self.usuario)

        self.assertEqual(resultado.cantidad_modificada, Decimal("4.00"))
        self.assertEqual(self.producto.stock_reservado, Decimal("0.00"))
        self.assertEqual(self.producto.stock_disponible, Decimal("5.00"))
        self.assertFalse(
            ReservaMaterialAlmacen.objects.filter(
                detalle_preparacion=self.detalle,
                estado=ReservaMaterialAlmacen.Estado.ACTIVA,
            ).exists()
        )
        self.assertEqual(
            ReservaMaterialAlmacen.objects.filter(
                detalle_preparacion=self.detalle,
                estado=ReservaMaterialAlmacen.Estado.LIBERADA,
            ).count(),
            2,
        )

        repetido = liberar_reservas_detalle(self.detalle.pk, self.usuario)
        self.assertTrue(repetido.sin_cambios)

    def test_dos_partidas_no_pueden_sobreapartar_la_misma_existencia(self):
        segundo_detalle = PreparacionServicioDetalle.objects.create(
            preparacion=self.preparacion,
            producto=self.producto,
            origen=PreparacionServicioDetalle.Origen.EXTRA,
            cantidad_objetivo=Decimal("2.00"),
        )
        reservar_material_detalle(self.detalle.pk, self.usuario)

        resultado = reservar_material_detalle(segundo_detalle.pk, self.usuario)

        self.assertEqual(resultado.cantidad_modificada, Decimal("1.00"))
        self.assertEqual(resultado.cantidad_pendiente, Decimal("1.00"))
        self.assertEqual(self.producto.stock_reservado, Decimal("5.00"))
        self.assertEqual(self.producto.stock_disponible, Decimal("0.00"))

    def test_error_intermedio_revierte_toda_la_reserva(self):
        guardado_original = ExistenciaAlmacen.save
        llamadas = 0

        def fallar_en_segunda_existencia(instancia, *args, **kwargs):
            nonlocal llamadas
            llamadas += 1
            if llamadas == 2:
                raise RuntimeError("Fallo simulado")
            return guardado_original(instancia, *args, **kwargs)

        with patch.object(ExistenciaAlmacen, "save", fallar_en_segunda_existencia):
            with self.assertRaises(RuntimeError):
                reservar_material_detalle(self.detalle.pk, self.usuario)

        self.assertFalse(
            ReservaMaterialAlmacen.objects.filter(
                detalle_preparacion=self.detalle,
            ).exists()
        )
        self.assertEqual(self.producto.stock_reservado, Decimal("0.00"))
        self.assertEqual(self.producto.stock_disponible, Decimal("5.00"))

    def test_no_modifica_preparacion_cerrada(self):
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.LISTA_ENTREGA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])

        with self.assertRaises(ErrorReservaMaterial):
            reservar_material_detalle(self.detalle.pk, self.usuario)

        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        self.assertEqual(self.producto.stock_disponible, Decimal("5.00"))

    def test_endpoint_aparta_y_libera_material(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:actualizar_apartado_preparacion",
            args=[self.preparacion.pk, self.detalle.pk],
        )

        respuesta = self.client.post(url, {"accion": "reservar"})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.producto.stock_reservado, Decimal("4.00"))

        respuesta = self.client.post(url, {"accion": "liberar"})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.producto.stock_reservado, Decimal("0.00"))

    def test_endpoint_solo_acepta_post(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse(
                "almacen:actualizar_apartado_preparacion",
                args=[self.preparacion.pk, self.detalle.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 405)

    def test_no_reserva_partida_que_espera_compra_con_stock_disponible(self):
        self.detalle.estado = PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL
        self.detalle.save(update_fields=["estado", "actualizado_en"])
        with self.assertRaisesMessage(ErrorReservaMaterial, "espera material adquirido"):
            reservar_material_detalle(self.detalle.pk, self.usuario)
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        self.assertEqual(self.producto.stock_reservado, Decimal("0.00"))
        self.assertEqual(self.producto.stock_disponible, Decimal("5.00"))
        self.detalle.refresh_from_db()
        self.assertEqual(self.detalle.estado, PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL)

    def test_post_directo_no_reserva_partida_que_espera_compra(self):
        self.detalle.estado = PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL
        self.detalle.save(update_fields=["estado", "actualizado_en"])
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse(
                "almacen:actualizar_apartado_preparacion",
                args=[self.preparacion.pk, self.detalle.pk],
            ),
            {"accion": "reservar"},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        self.assertEqual(self.producto.stock_reservado, Decimal("0.00"))
        self.detalle.refresh_from_db()
        self.assertEqual(self.detalle.estado, PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL)

    def test_pantalla_muestra_control_y_desglose_de_reservas(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Reservado: 4.00")
        self.assertContains(respuesta, self.ubicacion_preferida.nombre)
        self.assertContains(respuesta, self.ubicacion_secundaria.nombre)
        self.assertContains(
            respuesta,
            reverse(
                "almacen:actualizar_apartado_preparacion",
                args=[self.preparacion.pk, self.detalle.pk],
            ),
        )

    def test_cierre_bloquea_preparacion_incompleta(self):
        with self.assertRaises(ErrorCierrePreparacion):
            cerrar_preparacion_para_entrega(self.preparacion.pk, self.usuario)

        self.preparacion.refresh_from_db()
        self.assertEqual(
            self.preparacion.estado,
            PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        )
        self.assertIsNone(self.preparacion.fecha_lista_entrega)

    def test_cierre_deja_reservas_sin_descontar_existencia(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)

        resultado = cerrar_preparacion_para_entrega(
            self.preparacion.pk,
            self.usuario,
        )

        self.assertFalse(resultado.sin_cambios)
        self.assertEqual(resultado.total_partidas, 1)
        self.assertEqual(resultado.total_reservado, Decimal("4.00"))
        self.preparacion.refresh_from_db()
        self.existencia_preferida.refresh_from_db()
        self.existencia_secundaria.refresh_from_db()
        self.assertEqual(
            self.preparacion.estado,
            PreparacionServicioAlmacen.Estado.LISTA_ENTREGA,
        )
        self.assertEqual(self.preparacion.lista_entrega_por, self.usuario)
        self.assertIsNotNone(self.preparacion.fecha_lista_entrega)
        self.assertEqual(
            self.existencia_preferida.cantidad_total,
            Decimal("2.00"),
        )
        self.assertEqual(
            self.existencia_secundaria.cantidad_total,
            Decimal("3.00"),
        )
        self.assertEqual(self.producto.stock_reservado, Decimal("4.00"))

    def test_cierre_es_idempotente(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        cerrar_preparacion_para_entrega(self.preparacion.pk, self.usuario)
        self.preparacion.refresh_from_db()
        fecha_cierre = self.preparacion.fecha_lista_entrega

        repetido = cerrar_preparacion_para_entrega(
            self.preparacion.pk,
            self.usuario,
        )

        self.assertTrue(repetido.sin_cambios)
        self.preparacion.refresh_from_db()
        self.assertEqual(self.preparacion.fecha_lista_entrega, fecha_cierre)
        self.assertEqual(self.producto.stock_reservado, Decimal("4.00"))

    def test_cierre_rechaza_reserva_parcial(self):
        self.detalle.cantidad_objetivo = Decimal("7.00")
        self.detalle.save(update_fields=["cantidad_objetivo", "actualizado_en"])
        reservar_material_detalle(self.detalle.pk, self.usuario)

        with self.assertRaises(ErrorCierrePreparacion):
            cerrar_preparacion_para_entrega(self.preparacion.pk, self.usuario)

        self.preparacion.refresh_from_db()
        self.assertEqual(
            self.preparacion.estado,
            PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        )

    def test_endpoint_cierra_y_pantalla_bloquea_controles(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        self.client.force_login(self.usuario)
        url_cierre = reverse(
            "almacen:finalizar_preparacion_entrega",
            args=[self.preparacion.pk],
        )

        respuesta = self.client.post(url_cierre)

        self.assertEqual(respuesta.status_code, 302)
        self.preparacion.refresh_from_db()
        self.assertEqual(
            self.preparacion.estado,
            PreparacionServicioAlmacen.Estado.LISTA_ENTREGA,
        )

        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
        )
        self.assertContains(respuesta, "Preparación cerrada y lista para entrega")
        self.assertNotContains(respuesta, "Cerrar preparación")
        self.assertNotContains(respuesta, "Agregar material o herramienta")

    def test_endpoint_cierre_solo_acepta_post(self):
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse(
                "almacen:finalizar_preparacion_entrega",
                args=[self.preparacion.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 405)

    def _generar_vale_listo(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        cerrar_preparacion_para_entrega(self.preparacion.pk, self.usuario)
        vale, _ = generar_vale_preparacion(
            self.preparacion.pk,
            self.usuario,
        )
        return vale

    def test_generar_vale_no_descuenta_inventario(self):
        vale = self._generar_vale_listo()
        self.existencia_preferida.refresh_from_db()
        self.existencia_secundaria.refresh_from_db()
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.BORRADOR)
        self.assertEqual(vale.instaladores.count(), 1)
        self.assertEqual(vale.detalles.count(), 2)
        self.assertEqual(self.existencia_preferida.cantidad_total, Decimal("2.00"))
        self.assertEqual(self.existencia_secundaria.cantidad_total, Decimal("3.00"))
        self.assertEqual(self.producto.stock_reservado, Decimal("4.00"))

    def test_confirmar_entrega_exige_evidencias(self):
        self._generar_vale_listo()
        with self.assertRaises(ErrorEntregaAlmacen):
            confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        self.assertEqual(self.producto.stock_reservado, Decimal("4.00"))

    def test_confirmar_con_evidencias_descuenta_una_sola_vez(self):
        vale = self._generar_vale_listo()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile("evidencia.jpg", b"imagen", content_type="image/jpeg"),
                cargada_por=self.usuario,
            )
        resultado = confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        self.assertFalse(resultado.sin_cambios)
        self.assertEqual(self.producto.stock_reservado, Decimal("0.00"))
        self.assertEqual(self.producto.stock_total, Decimal("1.00"))
        repetido = confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        self.assertTrue(repetido.sin_cambios)
        self.assertEqual(self.producto.stock_total, Decimal("1.00"))

    def test_entrega_confirmada_muestra_acceso_al_vale_firmado(self):
        vale = self._generar_vale_listo()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    f"{tipo.lower()}.jpg",
                    b"imagen",
                    content_type="image/jpeg",
                ),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
        )

        evidencia_firmada = vale.evidencias.get(
            tipo=EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO
        )
        self.assertContains(respuesta, "Ver vale firmado")
        self.assertContains(respuesta, evidencia_firmada.archivo.url)

    def test_requisicion_entregada_muestra_estado_en_sitio(self):
        vale = self._generar_vale_listo()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    f"{tipo.lower()}.jpg",
                    b"imagen",
                    content_type="image/jpeg",
                ),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        self.client.force_login(self.usuario)

        respuesta = self.client.get(reverse("almacen:requisiciones_pendientes"))

        self.assertContains(respuesta, "En sitio / instalación")
        self.assertNotContains(respuesta, "Proyectos revisó el resultado")
        self.assertContains(respuesta, "Requisición recibida")
        self.assertContains(respuesta, "Visita / servicio terminado")
        self.assertContains(respuesta, 'aria-current="step"', count=1)

    def _habilitar_siguiente_visita(self):
        vale = self._generar_vale_listo()
        vale.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        vale.save(update_fields=["estado", "actualizado_en"])
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.ENTREGADA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])
        ConclusionVisitaAlmacen.objects.create(
            vale=vale,
            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            resumen_trabajo="La primera visita quedó incompleta.",
            pendientes="Se requiere material adicional.",
            registrada_por=self.usuario,
        )
        return vale

    def test_crea_visita_sucesiva_en_misma_requisicion(self):
        vale_primera = self._habilitar_siguiente_visita()

        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{
                "producto_id": self.producto.pk,
                "cantidad": "2.00",
                "observaciones": "Material adicional para concluir.",
            }],
            "Segunda visita operativa.",
        )

        self.assertEqual(segunda.requisicion_id, self.preparacion.requisicion_id)
        self.assertEqual(segunda.numero_visita, 2)
        self.assertEqual(segunda.detalles.count(), 1)
        detalle = segunda.detalles.get()
        self.assertEqual(detalle.origen, PreparacionServicioDetalle.Origen.EXTRA)
        self.assertEqual(detalle.cantidad_objetivo, Decimal("2.00"))
        self.assertEqual(vale_primera.preparacion.numero_visita, 1)
        self.assertEqual(segunda.requisicion.preparaciones_almacen.count(), 2)

    def test_visita_sucesiva_produce_nueva_reserva_y_nuevo_vale(self):
        vale_primera = self._habilitar_siguiente_visita()
        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )

        reservar_material_detalle(segunda.detalles.get().pk, self.usuario)
        cerrar_preparacion_para_entrega(segunda.pk, self.usuario)
        vale_segunda, repetido = generar_vale_preparacion(segunda.pk, self.usuario)

        self.assertFalse(repetido)
        self.assertNotEqual(vale_segunda.pk, vale_primera.pk)
        self.assertNotEqual(vale_segunda.folio, vale_primera.folio)
        self.assertEqual(vale_segunda.preparacion.numero_visita, 2)

    def test_no_permite_otra_visita_mientras_la_nueva_sigue_activa(self):
        self._habilitar_siguiente_visita()
        crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )

        with self.assertRaisesRegex(ErrorConclusionVisita, "visita anterior"):
            crear_preparacion_siguiente_visita(
                self.preparacion.requisicion_id,
                self.usuario,
                [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
            )

    def test_devolucion_parcial_reintegra_e_idempotente(self):
        vale = self._generar_vale_listo()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile("evidencia.jpg", b"imagen", content_type="image/jpeg"),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        total_antes = self.producto.stock_total
        detalle_vale = vale.detalles.order_by("pk").first()
        clave = uuid.uuid4()
        resultado = registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            clave,
            {detalle_vale.pk: "1.00"},
            foto_general=SimpleUploadedFile(
                "regreso.jpg", b"imagen", content_type="image/jpeg"
            ),
        )
        self.assertFalse(resultado.sin_cambios)
        total_tras_devolver = self.producto.stock_total
        self.assertEqual(total_tras_devolver, total_antes + Decimal("1.00"))
        repetido = registrar_devolucion_vale(
            vale.pk, self.usuario, clave, {detalle_vale.pk: "1.00"}
        )
        self.assertTrue(repetido.sin_cambios)
        self.assertEqual(self.producto.stock_total, total_tras_devolver)

    def test_correccion_autorizada_revierte_stock_y_reabre_cantidad(self):
        vale, detalle = self._entregar_vale_para_devolucion(retornable=True)
        stock_antes = self.producto.stock_total
        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {detalle.pk: {"cantidad": str(detalle.cantidad), "condicion": DevolucionAlmacenDetalle.Condicion.BUENO}},
            foto_general=self._foto("regreso-correccion.jpg"),
        )
        captura = DevolucionAlmacenDetalle.objects.get(detalle_vale=detalle)
        self.assertEqual(self.producto.stock_total, stock_antes + detalle.cantidad)
        solicitud = solicitar_correccion_devolucion(
            self.usuario, "Se seleccionó la partida equivocada.", detalle_id=captura.pk
        )
        autorizador = get_user_model().objects.create_user(
            username="autorizador-correccion", password="prueba"
        )
        resolver_correccion_devolucion(
            solicitud.pk, autorizador, "AUTORIZAR", "Error de captura comprobado."
        )
        captura.refresh_from_db()
        solicitud.refresh_from_db()
        vale.refresh_from_db()
        self.assertTrue(captura.anulada)
        self.assertEqual(solicitud.estado, CorreccionDevolucionAlmacen.Estado.AUTORIZADA)
        self.assertEqual(self.producto.stock_total, stock_antes)
        self.assertEqual(cantidad_disponible_devolucion_detalle(detalle), detalle.cantidad)
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.ENTREGADO)

    def _entregar_vale_para_devolucion(self, retornable=False):
        if retornable:
            self.producto.tipo_control = ProductoAlmacen.TipoControl.RETORNABLE
            self.producto.save(update_fields=["tipo_control", "actualizado_en"])

        vale = self._generar_vale_listo()
        tipos_evidencia = [
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ]
        if retornable:
            tipos_evidencia.append(
                EvidenciaEntregaAlmacen.Tipo.HERRAMIENTA_DETALLE
            )

        for tipo in tipos_evidencia:
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    "entrega.jpg", b"imagen", content_type="image/jpeg"
                ),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        return vale, vale.detalles.order_by("pk").first()

    @staticmethod
    def _foto(nombre="evidencia.jpg"):
        return SimpleUploadedFile(nombre, b"imagen", content_type="image/jpeg")

    def test_devolucion_danada_crea_cuarentena_e_incidencia_sin_stock(self):
        vale, detalle = self._entregar_vale_para_devolucion(retornable=True)
        stock_antes = self.producto.stock_total

        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                detalle.pk: {
                    "cantidad": "1.00",
                    "condicion": DevolucionAlmacenDetalle.Condicion.DANADO,
                    "observaciones": "Regresó con daño visible.",
                    "foto": self._foto("danio.jpg"),
                }
            },
            foto_general=self._foto("general-danio.jpg"),
        )

        self.assertEqual(self.producto.stock_total, stock_antes)
        self.assertTrue(CuarentenaAlmacen.objects.filter(
            detalle_devolucion__detalle_vale=detalle,
        ).exists())
        self.assertTrue(IncidenciaDevolucionAlmacen.objects.filter(
            detalle_vale=detalle,
            tipo=IncidenciaDevolucionAlmacen.Tipo.DANIO,
        ).exists())

        cuarentena = CuarentenaAlmacen.objects.get(
            detalle_devolucion__detalle_vale=detalle,
        )
        resolver_cuarentena(
            cuarentena.pk,
            "REINTEGRAR",
            self.usuario,
            "Herramienta revisada y funcional.",
        )
        self.assertEqual(self.producto.stock_total, stock_antes + Decimal("1.00"))
        self.assertEqual(
            IncidenciaDevolucionAlmacen.objects.get(
                detalle_vale=detalle,
                tipo=IncidenciaDevolucionAlmacen.Tipo.DANIO,
            ).estado,
            IncidenciaDevolucionAlmacen.Estado.RESUELTA,
        )
        with self.assertRaises(ErrorResolucionAlmacen):
            resolver_cuarentena(
                cuarentena.pk,
                "REINTEGRAR",
                self.usuario,
                "Segundo intento.",
            )

    def test_devolucion_incompleta_crea_cuarentena_e_incidencia(self):
        vale, detalle = self._entregar_vale_para_devolucion(retornable=True)

        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                detalle.pk: {
                    "cantidad": "1.00",
                    "condicion": DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
                    "observaciones": "Falta un accesorio.",
                    "foto": self._foto("incompleto.jpg"),
                }
            },
            foto_general=self._foto("general-incompleto.jpg"),
        )

        self.assertTrue(CuarentenaAlmacen.objects.filter(
            detalle_devolucion__detalle_vale=detalle,
        ).exists())
        self.assertTrue(IncidenciaDevolucionAlmacen.objects.filter(
            detalle_vale=detalle,
            tipo=IncidenciaDevolucionAlmacen.Tipo.INCOMPLETO,
        ).exists())

    def test_baja_requiere_formato_firmado_y_no_modifica_stock(self):
        vale, detalle = self._entregar_vale_para_devolucion(retornable=True)
        stock_antes = self.producto.stock_total
        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                detalle.pk: {
                    "cantidad": "1.00",
                    "condicion": DevolucionAlmacenDetalle.Condicion.DANADO,
                    "observaciones": "Herramienta irreparable.",
                    "foto": self._foto("irreparable.jpg"),
                }
            },
            foto_general=self._foto("general-baja.jpg"),
        )
        cuarentena = CuarentenaAlmacen.objects.get(
            detalle_devolucion__detalle_vale=detalle
        )
        incidencia = IncidenciaDevolucionAlmacen.objects.get(
            detalle_vale=detalle,
            tipo=IncidenciaDevolucionAlmacen.Tipo.DANIO,
        )

        with self.assertRaisesRegex(ErrorResolucionAlmacen, "requiere generar"):
            resolver_cuarentena(
                cuarentena.pk, "BAJA", self.usuario, "Baja directa inválida."
            )

        baja = solicitar_baja(
            cuarentena.pk, self.usuario, "Daño irreversible en el mecanismo."
        )
        self.assertEqual(baja.estado, BajaAlmacen.Estado.BORRADOR)
        with self.assertRaisesRegex(ErrorResolucionAlmacen, "relación de baja"):
            resolver_cuarentena(
                cuarentena.pk, "REINTEGRAR", self.usuario, "Intento inválido."
            )

        generar_formato_baja(baja.pk)
        baja.refresh_from_db()
        self.assertEqual(baja.estado, BajaAlmacen.Estado.PENDIENTE_FIRMA)
        self.assertTrue(baja.folio.startswith("BA-"))
        with self.assertRaisesRegex(ErrorBajaAlmacen, "formato firmado"):
            aplicar_baja(baja.pk, self.usuario)

        cargar_formato_baja(
            baja.pk,
            SimpleUploadedFile(
                "baja-firmada.pdf", b"%PDF-1.4 prueba", content_type="application/pdf"
            ),
            self.usuario,
        )
        aplicar_baja(baja.pk, self.usuario)

        baja.refresh_from_db()
        cuarentena.refresh_from_db()
        incidencia.refresh_from_db()
        self.assertEqual(baja.estado, BajaAlmacen.Estado.APLICADA)
        self.assertEqual(cuarentena.estado, CuarentenaAlmacen.Estado.BAJA)
        self.assertEqual(incidencia.estado, IncidenciaDevolucionAlmacen.Estado.RESUELTA)
        self.assertEqual(self.producto.stock_total, stock_antes)
        with self.assertRaises(ErrorBajaAlmacen):
            aplicar_baja(baja.pk, self.usuario)

    def test_perdida_retornable_crea_incidencia_sin_devolucion_ni_stock(self):
        vale, detalle = self._entregar_vale_para_devolucion(retornable=True)
        stock_antes = self.producto.stock_total

        resultado = registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                detalle.pk: {
                    "cantidad": "1.00",
                    "condicion": DevolucionAlmacenDetalle.Condicion.PERDIDO,
                    "observaciones": "No fue entregada físicamente.",
                    "confirmacion_perdida": True,
                }
            },
        )

        self.assertEqual(resultado.total_cantidad, Decimal("0.00"))
        self.assertEqual(self.producto.stock_total, stock_antes)
        self.assertFalse(DevolucionAlmacenDetalle.objects.filter(
            detalle_vale=detalle,
        ).exists())
        self.assertTrue(IncidenciaDevolucionAlmacen.objects.filter(
            detalle_vale=detalle,
            tipo=IncidenciaDevolucionAlmacen.Tipo.PERDIDA,
        ).exists())

        incidencia = IncidenciaDevolucionAlmacen.objects.get(
            detalle_vale=detalle,
            tipo=IncidenciaDevolucionAlmacen.Tipo.PERDIDA,
        )
        resolver_incidencia(
            incidencia.pk,
            "RESOLVER",
            self.usuario,
            "Pérdida documentada y expediente cerrado.",
        )
        incidencia.refresh_from_db()
        self.assertEqual(incidencia.estado, IncidenciaDevolucionAlmacen.Estado.RESUELTA)
        self.assertEqual(self.producto.stock_total, stock_antes)

    def test_consumible_no_puede_reportarse_como_perdido(self):
        vale, detalle = self._entregar_vale_para_devolucion()

        with self.assertRaisesRegex(
            ErrorDevolucionAlmacen,
            "material consumible",
        ):
            registrar_devolucion_vale(
                vale.pk,
                self.usuario,
                uuid.uuid4(),
                {
                    detalle.pk: {
                        "cantidad": "1.00",
                        "condicion": DevolucionAlmacenDetalle.Condicion.PERDIDO,
                        "observaciones": "Captura inválida de prueba.",
                        "confirmacion_perdida": True,
                    }
                },
            )

    def test_consumible_utilizado_resuelve_sin_reintegrar_ni_incidencia(self):
        vale, detalle = self._entregar_vale_para_devolucion()
        stock_antes = self.producto.stock_total

        resultado = registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                detalle.pk: {
                    "cantidad": str(detalle.cantidad),
                    "condicion": DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
                    "observaciones": "Material utilizado durante la instalación.",
                }
            },
        )

        detalle.refresh_from_db()
        self.assertEqual(resultado.total_cantidad, Decimal("0.00"))
        self.assertEqual(self.producto.stock_total, stock_antes)
        self.assertEqual(cantidad_consumida_detalle(detalle), detalle.cantidad)
        self.assertEqual(
            cantidad_disponible_devolucion_detalle(detalle),
            Decimal("0.00"),
        )
        self.assertFalse(IncidenciaDevolucionAlmacen.objects.filter(
            detalle_vale=detalle,
        ).exists())
        vale.refresh_from_db()
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.ENTREGADO)

        restantes = vale.detalles.exclude(pk=detalle.pk)
        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                partida.pk: {
                    "cantidad": str(partida.cantidad),
                    "condicion": DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
                    "observaciones": "Material utilizado durante la visita.",
                }
                for partida in restantes
            },
        )
        vale.refresh_from_db()
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.VISITA_TERMINADA)
        self.assertIsNotNone(vale.fecha_visita_terminada)
        self.assertEqual(vale.visita_terminada_por, self.usuario)
        self.assertNotEqual(
            vale.preparacion.requisicion.expediente.estado,
            ExpedienteServicio.EstadoExpediente.CERRADO,
        )
        conclusion = registrar_conclusion_visita(
            vale.pk,
            self.usuario,
            ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            "",
            "",
            None,
        )
        self.assertEqual(
            conclusion.resultado,
            ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
        )
        self.assertEqual(
            conclusion.resumen_trabajo,
            "Definición operativa registrada por Proyectos.",
        )
        expediente = cerrar_servicio_desde_visita(vale.pk, self.usuario)
        self.assertEqual(expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO)

    def test_retornable_no_puede_marcarse_como_consumido(self):
        vale, detalle = self._entregar_vale_para_devolucion(retornable=True)

        with self.assertRaisesRegex(
            ErrorDevolucionAlmacen,
            "herramienta retornable",
        ):
            registrar_devolucion_vale(
                vale.pk,
                self.usuario,
                uuid.uuid4(),
                {
                    detalle.pk: {
                        "cantidad": "1.00",
                        "condicion": DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
                    }
                },
            )

# Create your tests here.
