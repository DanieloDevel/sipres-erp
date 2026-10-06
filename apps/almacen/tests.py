from decimal import Decimal
from io import StringIO
from unittest.mock import patch
import uuid

from datetime import time, timedelta

from django.utils import timezone

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.template.loader import render_to_string
from django.urls import reverse

from apps.almacen.forms import ExistenciaAlmacenForm, ProductoAlmacenForm
from apps.almacen.models import (
    AlmacenFisico,
    BajaAlmacen,
    CategoriaAlmacen,
    ConclusionVisitaAlmacen,
    CompraExternaServicio,
    CorreccionDevolucionAlmacen,
    CorreccionValidacionAlmacen,
    CuarentenaAlmacen,
    DevolucionAlmacen,
    DevolucionAlmacenDetalle,
    ExistenciaAlmacen,
    EvidenciaEntregaAlmacen,
    IncidenciaDevolucionAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    SugerenciaTomaExistenciaRequisicion,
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
    ErrorPagoPendienteServicio,
    aplicar_baja,
    cargar_formato_baja,
    cerrar_preparacion_para_entrega,
    liberar_reservas_detalle,
    generar_vale_preparacion,
    generar_salida_adicional_visita,
    conciliar_compra_externa,
    registrar_compra_externa_directa,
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
    ErrorProgramacionVisita,
    programar_visita_servicio,
    vale_operativo_preparacion,
    vales_preparacion_terminados,
    obtener_conciliacion_visita,
    obtener_conciliacion_servicio,
    enviar_visita_sucesiva_almacen,
    ErrorSolicitudPreparacion,
    ErrorCompraExterna,
)
from apps.almacen.services.imagenes_productos import (
    asignar_imagenes_referencia_ventas,
)

from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import (
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.ventas.models import (
    Cliente,
    ControlAnticipoCotizacion,
    Cotizacion,
    ExpedienteServicio,
    ProductoCotizable,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
)
from apps.ventas.services.pagos import registrar_pago_cotizacion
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


class RelacionCompletaValidacionAlmacenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="almacen-relacion-completa",
            email="relacion@example.test",
            password="prueba",
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente relación completa")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Validación física completa",
        )
        cotizacion = Cotizacion.objects.create(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización relación completa",
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        )
        almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén relación completa",
        )
        cls.ubicacion = UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre="Rack B relación completa",
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Relación completa")
        unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza relación",
            clave="PZA-RC",
        )
        cls.validaciones = []
        cls.existencias = []

        for partida in range(1, 6):
            producto = ProductoAlmacen.objects.create(
                codigo=f"RC-{partida:03d}",
                nombre=f"Material relación {partida}",
                categoria=categoria,
                unidad=unidad,
            )
            existencia = ExistenciaAlmacen.objects.create(
                producto=producto,
                ubicacion=cls.ubicacion,
                cantidad_total=Decimal("20.00") if partida < 5 else Decimal("0.00"),
            )
            detalle = RequisicionMaterialVentaDetalle.objects.create(
                requisicion=cls.requisicion,
                partida=partida,
                tipo="MATERIAL",
                descripcion=producto.nombre,
                cantidad_requerida=Decimal("10.00"),
            )
            completa = partida < 5
            validacion = ValidacionRequisicionAlmacen.objects.create(
                requisicion=cls.requisicion,
                detalle_requisicion=detalle,
                estado=(
                    ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
                    if completa
                    else ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
                ),
                producto_exacto=producto,
                cantidad_requerida=Decimal("10.00"),
                cantidad_disponible_exacta=(
                    Decimal("20.00") if completa else Decimal("0.00")
                ),
                cantidad_cubierta=Decimal("10.00") if completa else Decimal("0.00"),
                validado_por=cls.usuario,
                prevalidado_automaticamente=False,
            )
            if completa:
                SugerenciaTomaExistenciaRequisicion.objects.create(
                    validacion=validacion,
                    existencia=existencia,
                    cantidad_disponible_antes=Decimal("20.00"),
                    cantidad_sugerida_tomar=Decimal("10.00"),
                    cantidad_disponible_despues=Decimal("10.00"),
                )
            cls.validaciones.append(validacion)
            cls.existencias.append(existencia)

    def setUp(self):
        self.client.force_login(self.usuario)

    def _url_detalle(self, validacion):
        return reverse(
            "almacen:validar_requisicion_detalle",
            args=[self.requisicion.pk, validacion.pk],
        )

    def _ajustar(self, validacion, cantidad, observacion="Conteo físico distinto"):
        detalle = validacion.detalle_requisicion
        return self.client.post(
            self._url_detalle(validacion),
            {
                "modo_revision": "diferencia_fisica",
                "accion_validacion": "ajustar",
                f"estado_{detalle.pk}": validacion.estado,
                f"producto_exacto_{detalle.pk}": validacion.producto_exacto_id,
                f"producto_alternativo_{detalle.pk}": "",
                f"cantidad_disponible_exacta_{detalle.pk}": cantidad,
                f"cantidad_disponible_alternativa_{detalle.pk}": "0",
                f"cantidad_cubierta_{detalle.pk}": cantidad,
                f"observaciones_almacen_{detalle.pk}": observacion,
            },
        )

    def test_relacion_muestra_cuatro_completas_y_una_incidencia_sin_ocultarlas(self):
        respuesta = self.client.get(
            reverse("almacen:validar_requisicion", args=[self.requisicion.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["validaciones"]), 5)
        for partida in range(1, 6):
            self.assertContains(respuesta, f"Material relación {partida}")
        self.assertContains(respuesta, "Completo", count=4)
        self.assertContains(respuesta, "Reportar diferencia física", count=4)
        self.assertContains(respuesta, self.ubicacion.nombre)

    def test_diferencia_fisica_exige_observacion(self):
        validacion = self.validaciones[0]
        respuesta = self._ajustar(validacion, "0", observacion="")

        self.assertEqual(respuesta.status_code, 302)
        validacion.refresh_from_db()
        self.assertEqual(
            validacion.estado,
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
        )

    def test_ajuste_fisico_a_cero_no_mueve_inventario_ni_crea_reserva(self):
        validacion = self.validaciones[0]
        existencia = self.existencias[0]
        total_antes = existencia.cantidad_total
        reservado_antes = existencia.cantidad_reservada
        reservas_antes = ReservaMaterialAlmacen.objects.count()

        self._ajustar(validacion, "0", "El rack estaba vacío durante el conteo")

        validacion.refresh_from_db()
        existencia.refresh_from_db()
        self.assertEqual(
            validacion.estado,
            ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
        )
        self.assertEqual(validacion.cantidad_cubierta, Decimal("0.00"))
        self.assertEqual(validacion.validado_por, self.usuario)
        self.assertIsNotNone(validacion.fecha_validacion)
        self.assertEqual(
            validacion.observaciones_almacen,
            "El rack estaba vacío durante el conteo",
        )
        self.assertEqual(existencia.cantidad_total, total_antes)
        self.assertEqual(existencia.cantidad_reservada, reservado_antes)
        self.assertEqual(ReservaMaterialAlmacen.objects.count(), reservas_antes)

    def test_ajuste_fisico_parcial_recalcula_cubierto_y_faltante(self):
        validacion = self.validaciones[1]

        self._ajustar(validacion, "4", "Solo se localizaron cuatro piezas")

        validacion.refresh_from_db()
        self.assertEqual(
            validacion.estado,
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL,
        )
        self.assertEqual(validacion.cantidad_cubierta, Decimal("4.00"))
        self.assertEqual(validacion.cantidad_a_comprar, Decimal("6.00"))

    def test_correccion_posterior_al_envio_conserva_antes_y_despues(self):
        validacion = self.validaciones[2]
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(update_fields=["resultado_almacen_enviado"])

        respuesta_reapertura = self.client.post(
            reverse(
                "almacen:reabrir_validacion_requisicion",
                args=[self.requisicion.pk, validacion.pk],
            ),
            {"motivo": "El conteo físico contradice al sistema"},
        )
        self.assertIn("modo=diferencia_fisica", respuesta_reapertura.url)
        self._ajustar(validacion, "3", "Se encontraron tres piezas físicamente")

        correccion = CorreccionValidacionAlmacen.objects.get(validacion=validacion)
        self.assertEqual(correccion.estado, CorreccionValidacionAlmacen.Estado.CERRADA)
        self.assertEqual(correccion.datos_anteriores["estado"], "DISPONIBLE_EXACTO")
        self.assertEqual(correccion.datos_corregidos["estado"], "DISPONIBLE_PARCIAL")
        self.assertEqual(correccion.corregida_por, self.usuario)
        self.assertIsNotNone(correccion.fecha_correccion)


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
        cls.preparacion.fecha_programada = timezone.localdate() + timedelta(days=1)
        cls.preparacion.save(update_fields=["fecha_programada", "actualizado_en"])
        cls.preparacion.instaladores_programados.add(cls.instalador)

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

    def test_ubicacion_principal_expone_clave_de_rack_para_mapa(self):
        ubicacion = self.ubicacion_preferida
        ubicacion.almacen.nombre = "Almacén Principal"
        ubicacion.almacen.save(update_fields=["nombre", "actualizado_en"])
        ubicacion.rack = "Rack G"
        ubicacion.save(update_fields=["rack", "actualizado_en"])

        self.assertTrue(ubicacion.tiene_mapa_rack)
        self.assertEqual(ubicacion.clave_rack_mapa, "G")

    def test_preparacion_muestra_boton_y_modal_del_rack(self):
        ubicacion = self.ubicacion_preferida
        ubicacion.almacen.nombre = "Almacén Principal"
        ubicacion.almacen.save(update_fields=["nombre", "actualizado_en"])
        ubicacion.rack = "Rack A"
        ubicacion.save(update_fields=["rack", "actualizado_en"])
        reservar_material_detalle(self.detalle.pk, self.usuario)
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
        )

        self.assertContains(respuesta, "Ver mapa")
        self.assertContains(respuesta, 'data-mapa="PRINCIPAL"')
        self.assertContains(respuesta, 'data-zona="RACK-A"')
        self.assertContains(respuesta, "img/almacen/almacen_principal.png")
        self.assertContains(respuesta, "img/almacen/almacen_trasero.png")

    def test_borrador_de_proyectos_no_permite_reservar_ni_generar_vale(self):
        requisicion = self.preparacion.requisicion
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.GENERADA
        requisicion.save(update_fields=["estado", "actualizado_en"])

        with self.assertRaisesRegex(
            ErrorReservaMaterial,
            "todavía no fue enviada a Almacén",
        ):
            reservar_material_detalle(self.detalle.pk, self.usuario)

        with self.assertRaisesRegex(
            ErrorEntregaAlmacen,
            "todavía no fue enviada a Almacén",
        ):
            generar_vale_preparacion(self.preparacion.pk, self.usuario)

    def test_programar_visita_guarda_fecha_hora_e_instalador(self):
        fecha = timezone.localdate() + timedelta(days=2)
        hora = time(9, 30)

        resultado = programar_visita_servicio(
            preparacion_id=self.preparacion.pk,
            usuario=self.usuario,
            fecha_programada=fecha,
            hora_programada=hora,
            instaladores_ids=[self.instalador.pk],
            observaciones="Servicio programado para instalación.",
        )

        self.preparacion.refresh_from_db()

        self.assertEqual(resultado.pk, self.preparacion.pk)
        self.assertEqual(self.preparacion.fecha_programada, fecha)
        self.assertEqual(self.preparacion.hora_programada, hora)
        self.assertEqual(
            self.preparacion.observaciones_programacion,
            "Servicio programado para instalación.",
        )
        self.assertEqual(self.preparacion.programada_por, self.usuario)
        self.assertIsNotNone(self.preparacion.fecha_programacion)
        self.assertEqual(
            list(self.preparacion.instaladores_programados.all()),
            [self.instalador],
        )

    def test_reprogramar_visita_no_crea_otra_preparacion(self):
        primera_fecha = timezone.localdate() + timedelta(days=2)
        segunda_fecha = timezone.localdate() + timedelta(days=4)

        programar_visita_servicio(
            self.preparacion.pk,
            self.usuario,
            primera_fecha,
            time(9, 0),
            [self.instalador.pk],
        )

        total_antes = PreparacionServicioAlmacen.objects.count()

        resultado = programar_visita_servicio(
            self.preparacion.pk,
            self.usuario,
            segunda_fecha,
            time(11, 30),
            [self.instalador.pk],
            "Cambio de horario solicitado.",
        )

        self.preparacion.refresh_from_db()

        self.assertEqual(resultado.pk, self.preparacion.pk)
        self.assertEqual(
            PreparacionServicioAlmacen.objects.count(),
            total_antes,
        )
        self.assertEqual(self.preparacion.fecha_programada, segunda_fecha)
        self.assertEqual(self.preparacion.hora_programada, time(11, 30))
        self.assertEqual(
            self.preparacion.observaciones_programacion,
            "Cambio de horario solicitado.",
        )

    def test_programar_visita_exige_instalador(self):
        fecha = timezone.localdate() + timedelta(days=1)

        with self.assertRaisesRegex(
            ErrorProgramacionVisita,
            "Selecciona al menos un instalador",
        ):
            programar_visita_servicio(
                self.preparacion.pk,
                self.usuario,
                fecha,
                time(9, 0),
                [],
            )

    def test_programar_visita_rechaza_instalador_no_valido(self):
        fecha = timezone.localdate() + timedelta(days=1)

        with self.assertRaisesRegex(
            ErrorProgramacionVisita,
            "no es un técnico activo",
        ):
            programar_visita_servicio(
                self.preparacion.pk,
                self.usuario,
                fecha,
                time(9, 0),
                [99999999],
            )

    def test_programar_visita_rechaza_fecha_pasada(self):
        fecha = timezone.localdate() - timedelta(days=1)

        with self.assertRaisesRegex(
            ErrorProgramacionVisita,
            "fecha anterior a hoy",
        ):
            programar_visita_servicio(
                self.preparacion.pk,
                self.usuario,
                fecha,
                time(9, 0),
                [self.instalador.pk],
            )

    def test_programar_visita_permite_fecha_de_hoy(self):
        fecha = timezone.localdate()

        programar_visita_servicio(
            self.preparacion.pk,
            self.usuario,
            fecha,
            time(15, 0),
            [self.instalador.pk],
        )

        self.preparacion.refresh_from_db()

        self.assertEqual(self.preparacion.fecha_programada, fecha)

    def test_no_programa_visita_si_servicio_esta_cerrado(self):
        expediente = self.preparacion.requisicion.expediente
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado", "actualizado_en"])

        with self.assertRaisesRegex(
            ErrorProgramacionVisita,
            "servicio ya está cerrado",
        ):
            programar_visita_servicio(
                self.preparacion.pk,
                self.usuario,
                timezone.localdate() + timedelta(days=1),
                time(9, 0),
                [self.instalador.pk],
            )

    def test_no_reprograma_visita_si_ya_tiene_vale(self):
        vale = self._generar_vale_listo()

        self.assertIsNotNone(vale.pk)

        with self.assertRaisesRegex(
            ErrorProgramacionVisita,
            "ya tiene un vale generado",
        ):
            programar_visita_servicio(
                self.preparacion.pk,
                self.usuario,
                timezone.localdate() + timedelta(days=2),
                time(12, 0),
                [self.instalador.pk],
            )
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

    def test_generar_vale_exige_fecha_programada(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        cerrar_preparacion_para_entrega(self.preparacion.pk, self.usuario)
        self.preparacion.fecha_programada = None
        self.preparacion.save(update_fields=["fecha_programada", "actualizado_en"])

        with self.assertRaisesRegex(ErrorEntregaAlmacen, "fecha programada"):
            generar_vale_preparacion(self.preparacion.pk, self.usuario)

    def test_generar_vale_exige_instaladores_programados(self):
        reservar_material_detalle(self.detalle.pk, self.usuario)
        cerrar_preparacion_para_entrega(self.preparacion.pk, self.usuario)
        self.preparacion.instaladores_programados.clear()

        with self.assertRaisesRegex(ErrorEntregaAlmacen, "instalador programado"):
            generar_vale_preparacion(self.preparacion.pk, self.usuario)

    def test_vale_conserva_snapshot_de_instaladores_de_la_visita(self):
        instalador_reprogramado = Trabajador.objects.create(
            nombre="Laura",
            apellido_paterno="Reprogramada",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="TEST000101MVZRRP02",
            rfc="TEST000101BB2",
            area=self.instalador.area,
            puesto=self.instalador.puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )
        self.preparacion.instaladores_programados.set([instalador_reprogramado])
        vale = self._generar_vale_listo()
        snapshot = vale.instaladores.get()

        self.assertEqual(snapshot.trabajador_id, instalador_reprogramado.pk)
        self.assertEqual(
            snapshot.nombre_snapshot,
            instalador_reprogramado.nombre_completo,
        )
        self.preparacion.instaladores_programados.clear()

        self.assertEqual(vale.instaladores.count(), 1)
        self.assertEqual(
            vale.instaladores.get().nombre_snapshot,
            instalador_reprogramado.nombre_completo,
        )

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

    def test_salida_adicional_genera_segundo_vale_y_descuenta_solo_su_material(self):
        vale_inicial = self._generar_vale_listo()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale_inicial,
                tipo=tipo,
                archivo=SimpleUploadedFile("inicial.jpg", b"imagen", content_type="image/jpeg"),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)

        vale_adicional = generar_salida_adicional_visita(
            self.preparacion.pk,
            self.usuario,
            self.producto.pk,
            Decimal("1.00"),
            "Material solicitado durante la instalación.",
        )
        self.assertEqual(vale_adicional.numero_salida, 2)
        self.assertEqual(
            vale_adicional.tipo_salida,
            ValeSalidaAlmacen.TipoSalida.ADICIONAL,
        )
        self.assertEqual(self.preparacion.vales_salida.count(), 2)
        self.existencia_secundaria.refresh_from_db()
        self.assertEqual(self.existencia_secundaria.cantidad_total, Decimal("1.00"))

        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale_adicional,
                tipo=tipo,
                archivo=SimpleUploadedFile("adicional.jpg", b"imagen", content_type="image/jpeg"),
                cargada_por=self.usuario,
            )
        resultado = confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        self.assertEqual(resultado.vale_id, vale_adicional.pk)
        self.existencia_secundaria.refresh_from_db()
        self.assertEqual(self.existencia_secundaria.cantidad_total, Decimal("0.00"))

    def _crear_salida_adicional_pendiente(self):
        vale_inicial = self._generar_vale_listo()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale_inicial,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    "inicial.jpg", b"imagen", content_type="image/jpeg"
                ),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        vale_adicional = generar_salida_adicional_visita(
            self.preparacion.pk,
            self.usuario,
            self.producto.pk,
            Decimal("1.00"),
            "Material solicitado durante la instalación.",
        )
        return vale_inicial, vale_adicional

    def test_salida_adicional_muestra_carga_de_evidencias_del_vale_operativo(self):
        vale_inicial, vale_adicional = self._crear_salida_adicional_pendiente()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            reverse("almacen:cargar_evidencia_entrega", args=[vale_adicional.pk]),
        )
        self.assertContains(respuesta, f"Evidencias de {vale_adicional.folio}")
        self.assertNotContains(
            respuesta,
            reverse("almacen:cargar_evidencia_entrega", args=[vale_inicial.pk]),
        )

    def test_evidencias_de_salida_adicional_no_se_asocian_al_vale_inicial(self):
        vale_inicial, vale_adicional = self._crear_salida_adicional_pendiente()
        self.client.force_login(self.usuario)

        respuesta = self.client.post(
            reverse("almacen:cargar_evidencia_entrega", args=[vale_adicional.pk]),
            {
                "foto_material": SimpleUploadedFile(
                    "adicional.jpg", b"imagen", content_type="image/jpeg"
                ),
                "vale_firmado": SimpleUploadedFile(
                    "adicional-firmado.pdf",
                    b"%PDF-adicional",
                    content_type="application/pdf",
                ),
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(vale_adicional.evidencias.count(), 2)
        self.assertEqual(vale_inicial.evidencias.count(), 2)
        self.assertEqual(
            set(vale_adicional.evidencias.values_list("tipo", flat=True)),
            {
                EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
                EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
            },
        )

    def _entregar_salida_adicional(self):
        vale_inicial, vale_adicional = self._crear_salida_adicional_pendiente()
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale_adicional,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    "adicional.jpg", b"imagen", content_type="image/jpeg"
                ),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(self.preparacion.pk, self.usuario)
        return vale_inicial, vale_adicional

    def test_devolucion_muestra_partidas_de_todos_los_vales_de_la_visita(self):
        vale_inicial, vale_adicional = self._entregar_salida_adicional()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("almacen:registrar_devolucion", args=[vale_inicial.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Salidas de material de esta visita")
        self.assertContains(respuesta, vale_inicial.folio)
        self.assertContains(respuesta, vale_adicional.folio)
        self.assertContains(
            respuesta,
            reverse("almacen:registrar_devolucion", args=[vale_adicional.pk]),
        )
        self.assertContains(respuesta, "Registrar devolución de esta salida")

    def test_al_conciliar_vale_inicial_continua_con_adicional_pendiente(self):
        vale_inicial, vale_adicional = self._entregar_salida_adicional()
        self.client.force_login(self.usuario)
        datos = {
            "clave_idempotencia": str(uuid.uuid4()),
            "observaciones": "Material del primer vale conciliado.",
            "foto_general": SimpleUploadedFile(
                "regreso-inicial.jpg", b"imagen", content_type="image/jpeg"
            ),
        }
        for detalle in vale_inicial.detalles.all():
            datos[f"cantidad_{detalle.pk}"] = str(detalle.cantidad)
            datos[f"condicion_{detalle.pk}"] = (
                DevolucionAlmacenDetalle.Condicion.CONSUMIDO
            )
            datos[f"observaciones_{detalle.pk}"] = "Utilizado en el servicio."

        respuesta = self.client.post(
            reverse("almacen:registrar_devolucion", args=[vale_inicial.pk]),
            datos,
        )

        self.assertRedirects(
            respuesta,
            reverse("almacen:registrar_devolucion", args=[vale_adicional.pk]),
            fetch_redirect_response=False,
        )

    def test_salida_adicional_sin_stock_revierte_partida_y_reserva(self):
        vale = self._generar_vale_listo()
        vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO
        vale.fecha_entrega = timezone.now()
        vale.save(update_fields=["estado", "fecha_entrega", "actualizado_en"])
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.ENTREGADA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])
        total_detalles = self.preparacion.detalles.count()

        with self.assertRaises(ErrorEntregaAlmacen):
            generar_salida_adicional_visita(
                self.preparacion.pk,
                self.usuario,
                self.producto.pk,
                Decimal("99.00"),
            )

        self.assertEqual(self.preparacion.detalles.count(), total_detalles)
        self.assertEqual(self.preparacion.vales_salida.count(), 1)

    def _crear_vales_para_seguimiento(self, estado_adicional):
        vale_inicial = self._generar_vale_listo()
        vale_inicial.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        vale_inicial.save(update_fields=["estado", "actualizado_en"])
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.ENTREGADA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])

        vale_adicional = generar_salida_adicional_visita(
            self.preparacion.pk,
            self.usuario,
            self.producto.pk,
            Decimal("1.00"),
            "Material adicional para probar el seguimiento.",
        )
        vale_adicional.estado = estado_adicional
        vale_adicional.save(update_fields=["estado", "actualizado_en"])
        return vale_inicial, vale_adicional

    def test_vale_operativo_con_unico_vale_selecciona_el_inicial(self):
        vale = self._generar_vale_listo()

        self.assertEqual(
            vale_operativo_preparacion(self.preparacion).pk,
            vale.pk,
        )

    def test_vale_operativo_prioriza_adicional_impreso(self):
        _, vale_adicional = self._crear_vales_para_seguimiento(
            ValeSalidaAlmacen.Estado.IMPRESO
        )

        self.assertEqual(
            vale_operativo_preparacion(self.preparacion).pk,
            vale_adicional.pk,
        )
        self.assertFalse(vales_preparacion_terminados(self.preparacion))

    def test_vale_operativo_prioriza_adicional_entregado_pendiente(self):
        _, vale_adicional = self._crear_vales_para_seguimiento(
            ValeSalidaAlmacen.Estado.ENTREGADO
        )

        self.assertEqual(
            vale_operativo_preparacion(self.preparacion).pk,
            vale_adicional.pk,
        )
        self.assertFalse(vales_preparacion_terminados(self.preparacion))

    def test_todos_los_vales_terminados_habilitan_conclusion(self):
        _, vale_adicional = self._crear_vales_para_seguimiento(
            ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        )
        self.client.force_login(self.usuario)

        respuesta = self.client.get(reverse("ventas:proyectos_resultados_almacen"))

        self.assertTrue(vales_preparacion_terminados(self.preparacion))
        self.assertContains(
            respuesta,
            reverse("proyectos:conclusion_visita", args=[vale_adicional.pk]),
        )

    def test_tarjeta_usa_id_del_vale_adicional_operativo(self):
        vale_inicial, vale_adicional = self._crear_vales_para_seguimiento(
            ValeSalidaAlmacen.Estado.IMPRESO
        )
        self.client.force_login(self.usuario)

        respuesta = self.client.get(reverse("almacen:requisiciones_pendientes"))

        self.assertContains(
            respuesta,
            reverse("almacen:imprimir_vale_salida", args=[vale_adicional.pk]),
        )
        self.assertNotContains(
            respuesta,
            reverse("almacen:imprimir_vale_salida", args=[vale_inicial.pk]),
        )

    def _compra_externa(self, cantidad="5.00"):
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.ENTREGADA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])
        return registrar_compra_externa_directa(
            self.preparacion.pk,
            self.usuario,
            "Cable adquirido directamente en sitio",
            "Metro",
            cantidad,
            "25.00",
            "Se agotó el material disponible durante la instalación.",
            SimpleUploadedFile("ticket.pdf", b"%PDF-ticket", content_type="application/pdf"),
            self.producto.pk,
            "Proveedor de emergencia",
        )

    def test_compra_externa_consumida_no_modifica_inventario(self):
        compra = self._compra_externa()
        total_antes = self.producto.stock_total

        conciliar_compra_externa(
            compra.pk, self.usuario, "5.00", "0", "0",
            evidencia=SimpleUploadedFile("externa.jpg", b"imagen", content_type="image/jpeg"),
        )

        compra.refresh_from_db()
        self.assertEqual(compra.estado, CompraExternaServicio.Estado.CONCILIADA)
        self.assertIsNone(compra.existencia_destino_id)
        self.assertEqual(self.producto.stock_total, total_antes)

    def test_sobrante_compra_externa_ingresa_fisicamente_a_almacen(self):
        compra = self._compra_externa()
        self.existencia_preferida.refresh_from_db()
        total_antes = self.producto.stock_total

        conciliar_compra_externa(
            compra.pk, self.usuario, "3.00", "2.00", "0",
            evidencia=SimpleUploadedFile("sobrante.jpg", b"imagen", content_type="image/jpeg"),
        )

        compra.refresh_from_db()
        self.assertIsNotNone(compra.existencia_destino_id)
        self.assertEqual(self.producto.stock_total, total_antes + Decimal("2.00"))

    def test_conciliacion_exige_cuadrar_cantidad_comprada(self):
        compra = self._compra_externa()
        with self.assertRaisesRegex(ValueError, "debe ser igual"):
            conciliar_compra_externa(
                compra.pk, self.usuario, "3.00", "1.00", "0",
                evidencia=SimpleUploadedFile("externa.jpg", b"imagen", content_type="image/jpeg"),
            )
        compra.refresh_from_db()
        self.assertEqual(
            compra.estado,
            CompraExternaServicio.Estado.PENDIENTE_CONCILIACION,
        )

    def test_conciliacion_compra_externa_exige_evidencia(self):
        compra = self._compra_externa()

        with self.assertRaisesRegex(ErrorCompraExterna, "fotografía"):
            conciliar_compra_externa(
                compra.pk, self.usuario, "5.00", "0", "0"
            )

        compra.refresh_from_db()
        self.assertEqual(
            compra.estado,
            CompraExternaServicio.Estado.PENDIENTE_CONCILIACION,
        )

    def test_devolucion_integra_conciliacion_de_compra_externa(self):
        vale = self._generar_vale_listo()
        vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO
        vale.fecha_entrega = timezone.now()
        vale.save(update_fields=["estado", "fecha_entrega", "actualizado_en"])
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.ENTREGADA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])
        compra = self._compra_externa(cantidad="1.00")
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("almacen:registrar_devolucion", args=[vale.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Material comprado externamente")
        self.assertContains(respuesta, compra.descripcion)
        self.assertContains(respuesta, "Conciliar material externo")
        self.assertContains(respuesta, 'name="evidencia_conciliacion"')

    def test_compra_externa_pendiente_sigue_visible_con_vales_terminados(self):
        vale = self._generar_vale_listo()
        vale.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        vale.save(update_fields=["estado", "actualizado_en"])
        self.preparacion.estado = PreparacionServicioAlmacen.Estado.ENTREGADA
        self.preparacion.save(update_fields=["estado", "actualizado_en"])
        self._compra_externa(cantidad="1.00")
        self.client.force_login(self.usuario)

        respuesta = self.client.get(reverse("almacen:requisiciones_pendientes"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Conciliación externa pendiente")
        self.assertContains(
            respuesta,
            reverse("almacen:registrar_devolucion", args=[vale.pk]),
        )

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
        self.assertEqual(segunda.estado, PreparacionServicioAlmacen.Estado.PENDIENTE)
        self.assertIsNone(segunda.fecha_solicitud)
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

        segunda.fecha_programada = timezone.localdate() + timedelta(days=2)
        segunda.save(update_fields=["fecha_programada", "actualizado_en"])
        segunda.instaladores_programados.add(self.instalador)
        enviar_visita_sucesiva_almacen(segunda.pk, self.usuario)
        reservar_material_detalle(segunda.detalles.get().pk, self.usuario)
        cerrar_preparacion_para_entrega(segunda.pk, self.usuario)
        vale_segunda, repetido = generar_vale_preparacion(segunda.pk, self.usuario)

        self.assertFalse(repetido)
        self.assertNotEqual(vale_segunda.pk, vale_primera.pk)
        self.assertNotEqual(vale_segunda.folio, vale_primera.folio)
        self.assertEqual(vale_segunda.preparacion.numero_visita, 2)

    def test_visita_sucesiva_borrador_bloquea_almacen_hasta_envio(self):
        self._habilitar_siguiente_visita()
        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )
        detalle = segunda.detalles.get()

        with self.assertRaisesRegex(ErrorReservaMaterial, "no fue enviada"):
            reservar_material_detalle(detalle.pk, self.usuario)
        with self.assertRaisesRegex(ErrorCierrePreparacion, "no fue enviada"):
            cerrar_preparacion_para_entrega(segunda.pk, self.usuario)
        with self.assertRaisesRegex(ErrorEntregaAlmacen, "no fue enviada"):
            generar_vale_preparacion(segunda.pk, self.usuario)

        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[segunda.pk])
        )
        self.assertEqual(respuesta.status_code, 403)
        bandeja = self.client.get(reverse("almacen:requisiciones_pendientes"))
        self.assertNotContains(
            bandeja,
            reverse("almacen:preparacion_servicio", args=[segunda.pk]),
        )

    def test_envio_visita_sucesiva_exige_programacion_y_es_idempotente(self):
        self._habilitar_siguiente_visita()
        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )
        with self.assertRaisesRegex(ErrorSolicitudPreparacion, "Programa la fecha"):
            enviar_visita_sucesiva_almacen(segunda.pk, self.usuario)

        segunda.fecha_programada = timezone.localdate() + timedelta(days=2)
        segunda.save(update_fields=["fecha_programada", "actualizado_en"])
        with self.assertRaisesRegex(ErrorSolicitudPreparacion, "técnico activo"):
            enviar_visita_sucesiva_almacen(segunda.pk, self.usuario)

        segunda.instaladores_programados.add(self.instalador)
        enviada, creada = enviar_visita_sucesiva_almacen(segunda.pk, self.usuario)
        repetida, creada_repetida = enviar_visita_sucesiva_almacen(
            segunda.pk, self.usuario
        )
        self.assertTrue(creada)
        self.assertFalse(creada_repetida)
        self.assertEqual(enviada.pk, repetida.pk)
        self.assertIsNotNone(enviada.fecha_solicitud)
        self.assertEqual(enviada.estado, PreparacionServicioAlmacen.Estado.EN_PREPARACION)

    def test_visita_tres_repite_borrador_programacion_y_envio(self):
        self._habilitar_siguiente_visita()
        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )
        segunda.fecha_programada = timezone.localdate() + timedelta(days=2)
        segunda.save(update_fields=["fecha_programada", "actualizado_en"])
        segunda.instaladores_programados.add(self.instalador)
        enviar_visita_sucesiva_almacen(segunda.pk, self.usuario)
        vale_segunda = ValeSalidaAlmacen.objects.create(
            preparacion=segunda,
            numero_salida=1,
            folio="VS-TERCERA-BASE",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=vale_segunda,
            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            resumen_trabajo="Segunda visita.",
            pendientes="Hace falta una tercera visita.",
            registrada_por=self.usuario,
        )

        tercera = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )
        self.assertEqual(tercera.numero_visita, 3)
        self.assertEqual(tercera.estado, PreparacionServicioAlmacen.Estado.PENDIENTE)
        self.assertIsNone(tercera.fecha_solicitud)

    def test_endpoint_envio_visita_sucesiva_notifica_una_sola_vez(self):
        self._habilitar_siguiente_visita()
        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )
        segunda.fecha_programada = timezone.localdate() + timedelta(days=2)
        segunda.save(update_fields=["fecha_programada", "actualizado_en"])
        segunda.instaladores_programados.add(self.instalador)
        self.client.force_login(self.usuario)
        url = reverse("almacen:enviar_siguiente_visita_almacen", args=[segunda.pk])

        self.client.post(url)
        self.client.post(url)

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo=clave_evento_flujo("VISITA_ADICIONAL_SOLICITADA"),
                referencia_id=segunda.pk,
            ).count(),
            1,
        )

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

    def _devolucion_directa(self, vale):
        return DevolucionAlmacen.objects.create(
            vale=vale, clave_idempotencia=uuid.uuid4(), recibida_por=self.usuario,
        )

    def _confirmar_y_consumir_vale(self, preparacion, vale):
        for tipo in (
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO,
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO,
        ):
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=SimpleUploadedFile(
                    f"integracion-{vale.pk}-{tipo}.jpg",
                    b"imagen",
                    content_type="image/jpeg",
                ),
                cargada_por=self.usuario,
            )
        confirmar_entrega_preparacion(preparacion.pk, self.usuario)
        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            {
                detalle.pk: {
                    "cantidad": str(detalle.cantidad),
                    "condicion": DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
                    "observaciones": "Consumido durante prueba integral.",
                }
                for detalle in vale.detalles.all()
            },
        )
        vale.refresh_from_db()
        self.assertEqual(vale.estado, ValeSalidaAlmacen.Estado.VISITA_TERMINADA)

    def _servicio_listo_para_cierre(self):
        vale = self._generar_vale_listo()
        self._confirmar_y_consumir_vale(self.preparacion, vale)
        registrar_conclusion_visita(
            vale.pk,
            self.usuario,
            ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            "Servicio realizado.",
            "",
            None,
        )
        cotizacion = self.preparacion.requisicion.cotizacion
        cotizacion.total = Decimal("1000.00")
        cotizacion.save(update_fields=["total", "actualizado_en"])
        return vale, cotizacion

    def test_cierre_permite_pago_total_desde_el_inicio(self):
        vale, cotizacion = self._servicio_listo_para_cierre()
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
            monto_requerido=Decimal("1000.00"),
            monto_recibido=Decimal("1000.00"),
        )

        expediente = cerrar_servicio_desde_visita(vale.pk, self.usuario)

        self.assertEqual(expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO)

    def test_cierre_bloquea_anticipo_y_muestra_modal(self):
        vale, cotizacion = self._servicio_listo_para_cierre()
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
            monto_requerido=Decimal("700.00"),
            monto_recibido=Decimal("700.00"),
        )

        with self.assertRaisesRegex(ErrorPagoPendienteServicio, "saldo pendiente"):
            cerrar_servicio_desde_visita(vale.pk, self.usuario)

        cotizacion.expediente.refresh_from_db()
        self.assertNotEqual(
            cotizacion.expediente.estado,
            ExpedienteServicio.EstadoExpediente.CERRADO,
        )
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("proyectos:cerrar_servicio", args=[vale.pk]),
            follow=True,
        )
        self.assertContains(respuesta, "Liquidación pendiente")
        self.assertContains(
            respuesta,
            "Falta conciliar la liquidación correspondiente a Ventas",
        )

    def test_cierre_permite_liquidacion_posterior(self):
        vale, cotizacion = self._servicio_listo_para_cierre()
        control = ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
            monto_requerido=Decimal("700.00"),
            monto_recibido=Decimal("700.00"),
        )
        with self.assertRaises(ErrorPagoPendienteServicio):
            cerrar_servicio_desde_visita(vale.pk, self.usuario)

        registrar_pago_cotizacion(
            cotizacion.pk,
            self.usuario,
            Decimal("300.00"),
            timezone.localdate(),
            "Transferencia",
            "LIQUIDACION-PRUEBA",
            "Liquidación posterior al anticipo.",
            Decimal("70.00"),
        )
        expediente = cerrar_servicio_desde_visita(vale.pk, self.usuario)

        self.assertEqual(expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO)

    def test_integracion_operativa_visita_unica_hasta_cierre_tecnico(self):
        vale = self._generar_vale_listo()
        self._confirmar_y_consumir_vale(self.preparacion, vale)
        registrar_conclusion_visita(
            vale.pk,
            self.usuario,
            ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            "Servicio realizado.",
            "",
            None,
        )

        acumulado = obtener_conciliacion_servicio(self.preparacion.requisicion)
        self.assertTrue(acumulado["conciliado"])
        expediente = cerrar_servicio_desde_visita(vale.pk, self.usuario)
        self.assertEqual(expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO)

    def test_integracion_visita_uno_y_dos_comparten_servicio_y_cierran(self):
        vale_primera = self._generar_vale_listo()
        self._confirmar_y_consumir_vale(self.preparacion, vale_primera)
        registrar_conclusion_visita(
            vale_primera.pk,
            self.usuario,
            ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            "Primera visita realizada.",
            "Hace falta una pieza adicional.",
            None,
        )
        segunda = crear_preparacion_siguiente_visita(
            self.preparacion.requisicion_id,
            self.usuario,
            [{"producto_id": self.producto.pk, "cantidad": "1.00"}],
        )
        segunda.fecha_programada = timezone.localdate() + timedelta(days=2)
        segunda.save(update_fields=["fecha_programada", "actualizado_en"])
        segunda.instaladores_programados.add(self.instalador)
        enviar_visita_sucesiva_almacen(segunda.pk, self.usuario)
        reservar_material_detalle(segunda.detalles.get().pk, self.usuario)
        cerrar_preparacion_para_entrega(segunda.pk, self.usuario)
        vale_segunda, _ = generar_vale_preparacion(segunda.pk, self.usuario)
        self._confirmar_y_consumir_vale(segunda, vale_segunda)
        registrar_conclusion_visita(
            vale_segunda.pk,
            self.usuario,
            ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            "Servicio concluido en segunda visita.",
            "",
            None,
        )

        acumulado = obtener_conciliacion_servicio(self.preparacion.requisicion)
        self.assertEqual(len(acumulado["visitas"]), 2)
        self.assertTrue(acumulado["conciliado"])
        self.assertEqual(segunda.requisicion_id, self.preparacion.requisicion_id)
        expediente = cerrar_servicio_desde_visita(vale_segunda.pk, self.usuario)
        self.assertEqual(expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO)

    def test_conciliacion_resume_consumido_y_devuelto_sin_alterar_stock(self):
        vale = self._generar_vale_listo()
        vale.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        vale.save(update_fields=["estado", "actualizado_en"])
        devolucion = self._devolucion_directa(vale)
        detalles = list(vale.detalles.order_by("pk"))
        DevolucionAlmacenDetalle.objects.create(
            devolucion=devolucion, detalle_vale=detalles[0], existencia_destino=detalles[0].existencia_origen,
            cantidad=Decimal("1.00"), condicion="BUENO",
        )
        DevolucionAlmacenDetalle.objects.create(
            devolucion=devolucion, detalle_vale=detalles[0],
            cantidad=detalles[0].cantidad - Decimal("1.00"), condicion="CONSUMIDO",
        )
        for detalle in detalles[1:]:
            DevolucionAlmacenDetalle.objects.create(
                devolucion=devolucion, detalle_vale=detalle, cantidad=detalle.cantidad, condicion="CONSUMIDO",
            )
        stock_antes = self.producto.stock_total
        resultado = obtener_conciliacion_visita(self.preparacion)
        partida = resultado["vales"][0]["partidas"][0]
        self.assertEqual(partida["devuelto_bueno"], Decimal("1.00"))
        self.assertGreater(partida["consumido"], Decimal("0.00"))
        self.assertEqual(partida["pendiente"], Decimal("0.00"))
        self.assertEqual(self.producto.stock_total, stock_antes)

    def test_conciliacion_muestra_perdida_danio_e_incompleto_como_incidencias(self):
        vale = self._generar_vale_listo()
        detalle = vale.detalles.order_by("pk").first()
        devolucion = self._devolucion_directa(vale)
        for condicion, tipo in (("DANADO", "DANIO"), ("INCOMPLETO", "INCOMPLETO")):
            captura = DevolucionAlmacenDetalle.objects.create(
                devolucion=devolucion, detalle_vale=detalle, cantidad=Decimal("0.25"), condicion=condicion,
            )
            IncidenciaDevolucionAlmacen.objects.create(
                vale=vale, devolucion=devolucion, detalle_vale=detalle,
                tipo=tipo, cantidad=captura.cantidad, descripcion=condicion,
            )
        IncidenciaDevolucionAlmacen.objects.create(
            vale=vale, devolucion=devolucion, detalle_vale=detalle,
            tipo="PERDIDA", cantidad=Decimal("0.50"), descripcion="Pérdida",
        )
        resultado = obtener_conciliacion_visita(self.preparacion)
        partida = resultado["vales"][0]["partidas"][0]
        self.assertEqual(partida["danado"], Decimal("0.25"))
        self.assertEqual(partida["incompleto"], Decimal("0.25"))
        self.assertEqual(partida["perdido"], Decimal("0.50"))
        self.assertEqual(len(resultado["incidencias"]), 3)

    def test_conciliacion_sigue_pendiente_si_cuarentena_bloquea(self):
        vale, primer_detalle = self._entregar_vale_para_devolucion(retornable=True)
        capturas = {}
        for detalle in vale.detalles.order_by("pk"):
            if detalle.pk == primer_detalle.pk:
                capturas[detalle.pk] = {
                    "cantidad": str(detalle.cantidad),
                    "condicion": DevolucionAlmacenDetalle.Condicion.DANADO,
                    "observaciones": "Daño pendiente de revisión física.",
                    "foto": self._foto("danio-conciliacion.jpg"),
                }
            else:
                capturas[detalle.pk] = {
                    "cantidad": str(detalle.cantidad),
                    "condicion": DevolucionAlmacenDetalle.Condicion.BUENO,
                }
        registrar_devolucion_vale(
            vale.pk,
            self.usuario,
            uuid.uuid4(),
            capturas,
            foto_general=self._foto("general-conciliacion.jpg"),
        )
        incidencia = IncidenciaDevolucionAlmacen.objects.get(
            detalle_vale=primer_detalle
        )
        cuarentena = CuarentenaAlmacen.objects.get(
            detalle_devolucion__detalle_vale=primer_detalle
        )

        self.assertFalse(obtener_conciliacion_visita(self.preparacion)["conciliada"])
        incidencia.estado = IncidenciaDevolucionAlmacen.Estado.RESUELTA
        incidencia.save(update_fields=["estado", "actualizado_en"])
        pendiente = obtener_conciliacion_visita(self.preparacion)
        self.assertFalse(pendiente["conciliada"])
        self.assertEqual(len(pendiente["cuarentenas_pendientes"]), 1)

        cuarentena.estado = CuarentenaAlmacen.Estado.REPARACION
        cuarentena.save(update_fields=["estado", "actualizado_en"])
        self.assertFalse(obtener_conciliacion_servicio(
            self.preparacion.requisicion
        )["conciliado"])

        cuarentena.estado = CuarentenaAlmacen.Estado.REINTEGRADA
        cuarentena.save(update_fields=["estado", "actualizado_en"])
        self.assertTrue(obtener_conciliacion_visita(self.preparacion)["conciliada"])

    def test_conciliacion_conserva_vales_inicial_y_adicional_separados(self):
        vale_inicial, vale_adicional = self._crear_vales_para_seguimiento(ValeSalidaAlmacen.Estado.ENTREGADO)
        resultado = obtener_conciliacion_visita(self.preparacion)
        self.assertEqual([item["vale"].pk for item in resultado["vales"]], [vale_inicial.pk, vale_adicional.pk])
        self.assertEqual(resultado["vales"][0]["tipo"], "Salida inicial")
        self.assertEqual(resultado["vales"][1]["tipo"], "Salida adicional en sitio")

    def test_correccion_anulada_no_duplica_cantidades(self):
        vale = self._generar_vale_listo()
        detalle = vale.detalles.order_by("pk").first()
        devolucion = self._devolucion_directa(vale)
        DevolucionAlmacenDetalle.objects.create(
            devolucion=devolucion, detalle_vale=detalle, cantidad=Decimal("1.00"), condicion="CONSUMIDO", anulada=True,
        )
        DevolucionAlmacenDetalle.objects.create(
            devolucion=devolucion, detalle_vale=detalle, cantidad=Decimal("0.50"), condicion="CONSUMIDO",
        )
        partida = obtener_conciliacion_visita(self.preparacion)["vales"][0]["partidas"][0]
        self.assertEqual(partida["consumido"], Decimal("0.50"))

    def test_compra_externa_pendiente_y_linea_libre(self):
        compra = self._compra_externa()
        compra.producto = None
        compra.save(update_fields=["producto", "actualizado_en"])
        resultado = obtener_conciliacion_visita(self.preparacion)
        self.assertFalse(resultado["conciliada"])
        self.assertIsNone(resultado["compras_externas"][0]["compra"].producto)

    def test_compra_externa_totalmente_utilizada_se_refleja(self):
        compra = self._compra_externa()
        conciliar_compra_externa(
            compra.pk, self.usuario, "5.00", "0", "0",
            evidencia=SimpleUploadedFile("externa.jpg", b"imagen", content_type="image/jpeg"),
        )
        resultado = obtener_conciliacion_visita(self.preparacion)
        self.assertEqual(resultado["compras_externas"][0]["compra"].cantidad_utilizada, Decimal("5.00"))

    def test_proyectos_y_ventas_consultan_sin_modificar_existencias(self):
        vale = self._generar_vale_listo()
        stock_antes = self.producto.stock_total
        self.client.force_login(self.usuario)
        proyecto = self.client.get(reverse("ventas:proyectos_conciliacion_visita", args=[self.preparacion.pk]))
        ventas = self.client.get(reverse("ventas:ventas_conciliacion_visita", args=[self.preparacion.pk]))
        self.assertEqual(proyecto.status_code, 200)
        self.assertEqual(ventas.status_code, 200)
        self.assertContains(proyecto, vale.folio)
        self.assertContains(ventas, "Compras externas directas al sitio")
        self.assertEqual(self.producto.stock_total, stock_antes)

    def test_acumulado_servicio_compara_planeado_inicial_y_adicional(self):
        detalle_requisicion = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=self.preparacion.requisicion,
            partida=1,
            tipo="MATERIAL",
            descripcion=self.producto.nombre,
            cantidad_requerida=Decimal("4.00"),
            unidad="PZA",
        )
        ValidacionRequisicionAlmacen.objects.create(
            requisicion=self.preparacion.requisicion,
            detalle_requisicion=detalle_requisicion,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
            producto_exacto=self.producto,
            cantidad_disponible_exacta=Decimal("5.00"),
            cantidad_cubierta=Decimal("4.00"),
            decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.USAR_EXISTENCIA,
        )
        vale_inicial, vale_adicional = self._crear_vales_para_seguimiento(
            ValeSalidaAlmacen.Estado.ENTREGADO
        )
        resultado = obtener_conciliacion_servicio(self.preparacion.requisicion)
        fila = next(item for item in resultado["resumen_productos"] if item["producto"].pk == self.producto.pk)
        self.assertGreater(fila["planeado"], Decimal("0.00"))
        self.assertEqual(fila["entregado_inicial"], sum((d.cantidad for d in vale_inicial.detalles.all()), Decimal("0.00")))
        self.assertEqual(fila["entregado_adicional"], sum((d.cantidad for d in vale_adicional.detalles.all()), Decimal("0.00")))
        self.assertEqual(fila["entregado_total"], fila["entregado_inicial"] + fila["entregado_adicional"])
        self.assertEqual(fila["diferencia_entregado_planeado"], fila["entregado_total"] - fila["planeado"])
        self.assertTrue(fila["origenes"])

    def test_acumulado_servicio_reutiliza_visitas_y_detecta_pendiente(self):
        self._generar_vale_listo()
        segunda = PreparacionServicioAlmacen.objects.create(
            requisicion=self.preparacion.requisicion,
            numero_visita=2,
            estado=PreparacionServicioAlmacen.Estado.PENDIENTE,
        )
        resultado = obtener_conciliacion_servicio(self.preparacion.requisicion)
        self.assertEqual([v["visita"].pk for v in resultado["visitas"]], [self.preparacion.pk, segunda.pk])
        self.assertFalse(resultado["conciliado"])
        self.assertIn("Existen materiales o visitas pendientes de conciliación.", resultado["diferencias"])

    def test_acumulado_separa_compra_externa_sin_vinculo(self):
        compra = self._compra_externa()
        compra.producto = None
        compra.save(update_fields=["producto", "actualizado_en"])
        conciliar_compra_externa(
            compra.pk, self.usuario, "5.00", "0", "0",
            evidencia=SimpleUploadedFile("externa.jpg", b"imagen", content_type="image/jpeg"),
        )
        resultado = obtener_conciliacion_servicio(self.preparacion.requisicion)
        self.assertEqual(len(resultado["compras_externas_sin_vinculo"]), 1)
        self.assertEqual(resultado["compras_externas_sin_vinculo"][0]["compra"].cantidad_utilizada, Decimal("5.00"))
        self.assertIn("El servicio utilizó material externo no vinculado al catálogo.", resultado["diferencias"])

    def test_acumulado_servicio_con_todas_las_visitas_conciliadas(self):
        vale = self._generar_vale_listo()
        devolucion = self._devolucion_directa(vale)
        for detalle in vale.detalles.all():
            DevolucionAlmacenDetalle.objects.create(
                devolucion=devolucion,
                detalle_vale=detalle,
                cantidad=detalle.cantidad,
                condicion=DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
            )
        vale.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        vale.save(update_fields=["estado", "actualizado_en"])

        resultado = obtener_conciliacion_servicio(self.preparacion.requisicion)

        self.assertTrue(resultado["conciliado"])
        self.assertEqual(resultado["totales_servicio"]["pendiente"], Decimal("0.00"))

    def test_proyectos_y_ventas_consultan_acumulado_sin_modificar_stock(self):
        self._generar_vale_listo()
        stock_antes = self.producto.stock_total
        self.client.force_login(self.usuario)
        proyecto = self.client.get(reverse("ventas:proyectos_conciliacion_servicio", args=[self.preparacion.requisicion_id]))
        ventas = self.client.get(reverse("ventas:ventas_conciliacion_servicio", args=[self.preparacion.requisicion_id]))
        self.assertEqual(proyecto.status_code, 200)
        self.assertEqual(ventas.status_code, 200)
        self.assertContains(proyecto, "Acumulado real de materiales")
        self.assertContains(ventas, "Indicadores informativos")
        self.assertEqual(self.producto.stock_total, stock_antes)

# Create your tests here.


class ImagenReferenciaVentasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="imagenes-almacen",
            email="imagenes@example.test",
            password="prueba",
        )
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Categoría imágenes")
        cls.unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza imágenes", clave="PZIMG"
        )

    def crear_producto(self, codigo, imagen=""):
        return ProductoAlmacen.objects.create(
            codigo=codigo,
            nombre=f"Producto {codigo}",
            categoria=self.categoria,
            unidad=self.unidad,
            imagen=imagen,
        )

    def vincular_ventas(self, producto, codigo, imagen):
        return ProductoCotizable.objects.create(
            codigo_interno=codigo,
            nombre=f"Catálogo {codigo}",
            descripcion_cotizacion="Referencia visual de prueba",
            producto_almacen_relacionado=producto,
            imagen=imagen,
        )

    def test_imagen_almacen_tiene_prioridad_sobre_ventas(self):
        producto = self.crear_producto(
            "IMG-PROPIA", "almacen/productos/propia.jpg"
        )
        self.vincular_ventas(
            producto, "VENTA-PROPIA", "ventas/catalogo/productos/referencia.jpg"
        )
        asignar_imagenes_referencia_ventas([producto])
        html = render_to_string(
            "almacen/productos/index.html", {"productos": [producto], "q": ""}
        )
        self.assertIn("almacen/productos/propia.jpg", html)
        self.assertNotIn("ventas/catalogo/productos/referencia.jpg", html)

    def test_sin_imagen_propia_usa_referencia_ventas(self):
        producto = self.crear_producto("IMG-VENTAS")
        self.vincular_ventas(
            producto, "VENTA-REF", "ventas/catalogo/productos/referencia-unica.jpg"
        )
        asignar_imagenes_referencia_ventas([producto])
        html = render_to_string(
            "almacen/productos/index.html", {"productos": [producto], "q": ""}
        )
        self.assertIn("ventas/catalogo/productos/referencia-unica.jpg", html)
        self.assertIn("Imagen de referencia de Ventas", html)

    def test_sin_imagen_muestra_placeholder(self):
        producto = self.crear_producto("IMG-NINGUNA")
        asignar_imagenes_referencia_ventas([producto])
        html = render_to_string(
            "almacen/productos/index.html", {"productos": [producto], "q": ""}
        )
        self.assertIn("almacen-producto-img-placeholder", html)

    def test_formulario_edicion_identifica_referencia_ventas(self):
        producto = self.crear_producto("IMG-FORM")
        self.vincular_ventas(
            producto, "VENTA-FORM", "ventas/catalogo/productos/formulario.jpg"
        )
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("almacen:producto_update", args=[producto.pk])
        )
        self.assertContains(respuesta, "Imagen de referencia de Ventas")
        self.assertContains(respuesta, "formulario.jpg")

    def test_varias_imagenes_distintas_no_eligen_una_arbitrariamente(self):
        producto = self.crear_producto("IMG-AMBIGUA")
        self.vincular_ventas(
            producto, "VENTA-A", "ventas/catalogo/productos/a.jpg"
        )
        self.vincular_ventas(
            producto, "VENTA-B", "ventas/catalogo/productos/b.jpg"
        )
        asignar_imagenes_referencia_ventas([producto])
        self.assertIsNone(producto.imagen_referencia_ventas)
        html = render_to_string(
            "almacen/productos/index.html", {"productos": [producto], "q": ""}
        )
        self.assertIn("almacen-producto-img-placeholder", html)
        self.assertNotIn("ventas/catalogo/productos/a.jpg", html)
        self.assertNotIn("ventas/catalogo/productos/b.jpg", html)

    def test_existencias_aplican_la_misma_prioridad_visual(self):
        almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS, nombre="Almacén imágenes"
        )
        ubicacion = UbicacionAlmacen.objects.create(
            almacen=almacen, nombre="Ubicación imágenes"
        )
        producto = self.crear_producto("IMG-EXISTENCIA")
        self.vincular_ventas(
            producto, "VENTA-EX", "ventas/catalogo/productos/existencia.jpg"
        )
        existencia = ExistenciaAlmacen.objects.create(
            producto=producto, ubicacion=ubicacion, cantidad_total=Decimal("1.00")
        )
        asignar_imagenes_referencia_ventas([producto])
        html = render_to_string(
            "almacen/existencias/index.html",
            {"existencias": [existencia], "q": ""},
        )
        self.assertIn("ventas/catalogo/productos/existencia.jpg", html)


class SeleccionUbicacionExistenciaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="selector-almacen",
            email="selector@example.test",
            password="prueba",
        )
        cls.principal = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Principal",
        )
        cls.trasero = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Trasero",
        )
        cls.principal_a1 = UbicacionAlmacen.objects.create(
            almacen=cls.principal,
            nombre="Rack A · Espacio 1",
            rack="Rack A",
            espacio=1,
        )
        cls.principal_r3 = UbicacionAlmacen.objects.create(
            almacen=cls.principal,
            nombre="Rack R · Espacio 3",
            rack="Rack R",
            espacio=3,
        )
        cls.trasero_a1 = UbicacionAlmacen.objects.create(
            almacen=cls.trasero,
            nombre="Rack A · Espacio 1",
            rack="Rack A",
            espacio=1,
        )
        cls.sin_mapa = UbicacionAlmacen.objects.create(
            almacen=cls.principal,
            nombre="Zona histórica",
        )
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Consumibles selector")
        cls.unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza selector", clave="PZSEL"
        )
        cls.producto = ProductoAlmacen.objects.create(
            codigo="SEL-001",
            sku="SKU-BUSCABLE",
            nombre="Producto seleccionable",
            marca="Marca prueba",
            categoria=cls.categoria,
            unidad=cls.unidad,
            ubicacion_predeterminada=cls.principal_a1,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def datos_existencia(self, ubicacion=None, almacen=None, producto=None):
        return {
            "producto": (producto or self.producto).pk,
            "almacen": (almacen or self.principal).pk,
            "ubicacion": (ubicacion or self.principal_a1).pk,
            "cantidad_total": "5.00",
            "observaciones": "Alta mediante selector",
            "activo": "on",
        }

    def test_alta_producto_oculta_ubicacion_y_edicion_la_conserva(self):
        respuesta = self.client.get(reverse("almacen:producto_create"))
        self.assertNotContains(respuesta, 'name="ubicacion_predeterminada"')

        respuesta = self.client.get(
            reverse("almacen:producto_update", args=[self.producto.pk])
        )
        self.assertContains(respuesta, 'name="ubicacion_predeterminada"')
        self.assertEqual(
            ProductoAlmacen.objects.get(pk=self.producto.pk).ubicacion_predeterminada,
            self.principal_a1,
        )

    def test_formulario_producto_crea_sin_ubicacion_predeterminada(self):
        form = ProductoAlmacenForm(
            {
                "codigo": "SEL-002",
                "nombre": "Producto sin ubicación",
                "categoria": self.categoria.pk,
                "unidad": self.unidad.pk,
                "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE,
                "stock_minimo": "0",
                "dias_alerta_caducidad": "30",
                "meses_alerta_obsolescencia": "12",
                "estado_uso": ProductoAlmacen.EstadoUso.NUEVO,
                "activo": "on",
            },
            mostrar_ubicacion_predeterminada=False,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.save().ubicacion_predeterminada)

    def test_busqueda_ajax_encuentra_por_sku(self):
        respuesta = self.client.get(
            reverse("almacen:buscar_productos_ajax"), {"q": "SKU-BUSCABLE"}
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["results"][0]["id"], self.producto.pk)

    def test_endpoint_separa_principal_y_trasero(self):
        principal = self.client.get(
            reverse("almacen:ubicaciones_almacen_ajax", args=[self.principal.pk])
        ).json()["ubicaciones"]
        trasero = self.client.get(
            reverse("almacen:ubicaciones_almacen_ajax", args=[self.trasero.pk])
        ).json()["ubicaciones"]
        self.assertIn(self.principal_a1.pk, {item["id"] for item in principal})
        self.assertNotIn(self.trasero_a1.pk, {item["id"] for item in principal})
        self.assertIn(self.trasero_a1.pk, {item["id"] for item in trasero})

    def test_rechaza_ubicacion_de_otro_almacen(self):
        form = ExistenciaAlmacenForm(
            self.datos_existencia(ubicacion=self.trasero_a1, almacen=self.principal)
        )
        self.assertFalse(form.is_valid())
        self.assertIn("ubicacion", form.errors)

    def test_registra_existencia_en_principal_y_fallback_sin_mapa(self):
        for ubicacion in (self.principal_a1, self.sin_mapa):
            form = ExistenciaAlmacenForm(self.datos_existencia(ubicacion=ubicacion))
            self.assertTrue(form.is_valid(), form.errors)
            existencia = form.save()
            self.assertEqual(existencia.ubicacion, ubicacion)
            existencia.delete()

    def test_evitar_duplicado_producto_ubicacion(self):
        ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.principal_a1,
            cantidad_total=Decimal("1.00"),
        )
        form = ExistenciaAlmacenForm(self.datos_existencia())
        self.assertFalse(form.is_valid())
        self.assertIn("__all__", form.errors)

    def test_edicion_precarga_y_permite_cambiar_ubicacion(self):
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.principal_a1,
            cantidad_total=Decimal("1.00"),
        )
        form = ExistenciaAlmacenForm(instance=existencia)
        self.assertEqual(form.initial["almacen"], self.principal.pk)
        form = ExistenciaAlmacenForm(
            self.datos_existencia(ubicacion=self.principal_r3),
            instance=existencia,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().ubicacion, self.principal_r3)

    def test_formulario_incluye_modo_mapa_y_zigzag_rack_r(self):
        respuesta = self.client.get(reverse("almacen:existencia_create"))
        self.assertContains(respuesta, 'data-modo-seleccion="true"')
        self.assertContains(respuesta, "mapa_racks_selector.css")
        self.assertContains(respuesta, "existencias_form.js")
        self.assertContains(respuesta, "ubicacionFallback")


class UbicacionesFisicasGDSTests(TestCase):
    def setUp(self):
        self.principal, _ = AlmacenFisico.objects.get_or_create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Principal",
            defaults={"activo": True},
        )
        self.trasero, _ = AlmacenFisico.objects.get_or_create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Trasero",
            defaults={"activo": True},
        )

    def _cargar(self):
        call_command("cargar_ubicaciones_gds", stdout=StringIO(), stderr=StringIO())

    def test_carga_cantidades_fisicas_exactas_e_idempotentes(self):
        self._cargar()
        self._cargar()

        principal = {"A": 5, "B": 5, "C": 8, "R": 22}
        trasero = {"A": 9, "B": 8, "C": 5, "H": 9}
        for letra, cantidad in principal.items():
            self.assertEqual(
                self.principal.ubicaciones.filter(
                    activo=True, rack=f"Rack {letra}"
                ).count(),
                cantidad,
            )
        for letra, cantidad in trasero.items():
            self.assertEqual(
                self.trasero.ubicaciones.filter(
                    activo=True, rack=f"Rack {letra}"
                ).count(),
                cantidad,
            )
        self.assertEqual(
            self.trasero.ubicaciones.filter(activo=True, rack="Bobinero A").count(),
            4,
        )
        self.assertEqual(
            self.trasero.ubicaciones.filter(activo=True, rack="Bobinero C").count(),
            3,
        )

    def test_rack_a_principal_y_trasero_son_ubicaciones_distintas(self):
        self._cargar()
        principal = self.principal.ubicaciones.get(rack="Rack A", espacio=1, activo=True)
        trasero = self.trasero.ubicaciones.get(rack="Rack A", espacio=1, activo=True)

        self.assertNotEqual(principal.pk, trasero.pk)
        self.assertIn("Almacén Principal", principal.etiqueta_completa)
        self.assertIn("Almacén Trasero", trasero.etiqueta_completa)
        self.assertEqual(principal.clave_mapa_almacen, "PRINCIPAL")
        self.assertEqual(trasero.clave_mapa_almacen, "TRASERO")
        self.assertEqual(principal.clave_zona_mapa, "RACK-A")
        self.assertEqual(trasero.clave_zona_mapa, "RACK-A")

    def test_ubicaciones_at_conservan_id_y_pasan_al_trasero(self):
        ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.principal,
            nombre="AT - Rack B - Espacio 1",
            codigo="AT - Rack B - Espacio 1",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.RACK,
            rack="Rack B",
            espacio=1,
        )
        ubicacion_id = ubicacion.pk

        self._cargar()

        ubicacion.refresh_from_db()
        self.assertEqual(ubicacion.pk, ubicacion_id)
        self.assertEqual(ubicacion.almacen, self.trasero)
        self.assertEqual(ubicacion.nombre, "Rack B · Espacio 1")

    def test_mapa_incluye_planos_independientes(self):
        self._cargar()
        html = render_to_string("almacen/partials/modal_mapa_rack.html")

        self.assertIn("almacen_principal.png", html)
        self.assertIn("almacen_trasero.png", html)
        self.assertIn('data-mapa-lienzo="PRINCIPAL"', html)
        self.assertIn('data-mapa-lienzo="TRASERO"', html)

    def test_listados_muestran_mapa_correcto_y_excluyen_demo(self):
        self._cargar()
        principal = self.principal.ubicaciones.get(
            rack="Rack A", espacio=1, activo=True
        )
        trasero = self.trasero.ubicaciones.get(
            rack="Rack A", espacio=1, activo=True
        )
        demo = AlmacenFisico.objects.create(
            empresa="DEMO", nombre="Almacén demo Site Survey"
        )
        ubicacion_demo = UbicacionAlmacen.objects.create(
            almacen=demo, nombre="Rack demo A1", rack="Rack A"
        )

        html_ubicaciones = render_to_string(
            "almacen/ubicaciones/index.html",
            {"ubicaciones": [principal, trasero, ubicacion_demo], "q": ""},
        )

        self.assertEqual(html_ubicaciones.count("Ver mapa"), 2)
        self.assertIn('data-mapa="PRINCIPAL"', html_ubicaciones)
        self.assertIn('data-mapa="TRASERO"', html_ubicaciones)
        self.assertNotIn('data-ubicacion="DEMO', html_ubicaciones)

        categoria = CategoriaAlmacen.objects.create(nombre="Categoría mapa")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza mapa", clave="PZM")
        producto = ProductoAlmacen.objects.create(
            codigo="MAPA-TRASERO",
            nombre="Producto mapa trasero",
            categoria=categoria,
            unidad=unidad,
        )
        existencia = ExistenciaAlmacen.objects.create(
            producto=producto,
            ubicacion=trasero,
            cantidad_total=Decimal("3.00"),
        )
        html_existencias = render_to_string(
            "almacen/existencias/index.html",
            {"existencias": [existencia], "q": ""},
        )

        self.assertIn("Ver mapa", html_existencias)
        self.assertIn('data-mapa="TRASERO"', html_existencias)
        self.assertNotIn('data-mapa="PRINCIPAL"', html_existencias)

        producto.ubicacion_predeterminada = trasero
        producto.save(update_fields=["ubicacion_predeterminada", "actualizado_en"])
        producto_principal = ProductoAlmacen.objects.create(
            codigo="MAPA-PRINCIPAL",
            nombre="Producto mapa principal",
            categoria=categoria,
            unidad=unidad,
            ubicacion_predeterminada=principal,
        )
        producto_demo = ProductoAlmacen.objects.create(
            codigo="MAPA-DEMO",
            nombre="Producto sin mapa operativo",
            categoria=categoria,
            unidad=unidad,
            ubicacion_predeterminada=ubicacion_demo,
        )
        html_inventario = render_to_string(
            "almacen/productos/index.html",
            {
                "productos": [producto_principal, producto, producto_demo],
                "q": "",
            },
        )

        self.assertEqual(html_inventario.count("Ver mapa"), 2)
        self.assertIn('data-mapa="PRINCIPAL"', html_inventario)
        self.assertIn('data-mapa="TRASERO"', html_inventario)
        self.assertNotIn('data-ubicacion="DEMO', html_inventario)
        self.assertIn("almacen_principal.png", html_inventario)
        self.assertIn("almacen_trasero.png", html_inventario)

    def test_almacen_demo_no_aporta_stock_ni_ubicaciones_operativas(self):
        demo = AlmacenFisico.objects.create(
            empresa="DEMO",
            nombre="Almacén demo Site Survey",
        )
        ubicacion = UbicacionAlmacen.objects.create(
            almacen=demo,
            nombre="Rack demo A1",
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Categoría demo")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza demo", clave="PZD")
        producto = ProductoAlmacen.objects.create(
            codigo="DEMO-UBICACION",
            nombre="Producto demo",
            categoria=categoria,
            unidad=unidad,
            ubicacion_predeterminada=ubicacion,
        )
        ExistenciaAlmacen.objects.create(
            producto=producto,
            ubicacion=ubicacion,
            cantidad_total=Decimal("10.00"),
        )

        self.assertFalse(ubicacion.es_operativa)
        self.assertEqual(producto.stock_disponible, Decimal("0.00"))
        self.assertNotIn(ubicacion, ExistenciaAlmacenForm().fields["ubicacion"].queryset)
