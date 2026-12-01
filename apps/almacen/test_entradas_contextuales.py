from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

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
)

from .models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ExistenciaAlmacen,
    MovimientoInventarioAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
    ValidacionRequisicionAlmacen,
)


class EntradasContextualesAlmacenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        rol = RolSistema.objects.create(
            nombre="Almacén entradas contextuales",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol,
            modulo=modulo,
            puede_ver=True,
            puede_editar=True,
            puede_registrar_entrada_manual=True,
            puede_preparar_material=True,
        )
        cls.usuario = get_user_model().objects.create_user("almacen-contextual")
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        cls.sin_permiso = get_user_model().objects.create_user("sin-entrada-contextual")

        almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Principal contextual",
        )
        cls.ubicacion = UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre="Rack A · Frente · Espacio 1",
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Contextuales")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-CTX")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="CTX-001",
            nombre="Producto contextual",
            categoria=categoria,
            unidad=unidad,
            ubicacion_predeterminada=cls.ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cls.otro_producto = ProductoAlmacen.objects.create(
            codigo="CTX-002",
            nombre="Producto ajeno",
            categoria=categoria,
            unidad=unidad,
            ubicacion_predeterminada=cls.ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente contextual")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Servicio contextual",
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización contextual",
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        )
        detalle_requisicion = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion,
            partida=1,
            tipo="MATERIAL",
            descripcion="Producto contextual",
            cantidad_requerida=Decimal("4.00"),
            unidad="PZA",
        )
        cls.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=cls.requisicion,
            detalle_requisicion=detalle_requisicion,
            producto_exacto=cls.producto,
            cantidad_requerida=Decimal("4.00"),
        )
        cls.preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=cls.requisicion,
            fecha_solicitud=timezone.now(),
            estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,
            iniciada_por=cls.usuario,
        )
        cls.detalle_preparacion = PreparacionServicioDetalle.objects.create(
            preparacion=cls.preparacion,
            producto=cls.producto,
            cantidad_objetivo=Decimal("4.00"),
            origen=PreparacionServicioDetalle.Origen.COTIZACION,
        )

    def _datos_entrada(self, respuesta, cantidad="3.00"):
        return {
            "cantidad": cantidad,
            "motivo": "Reabastecimiento desde contexto operativo",
            "clave_idempotencia": respuesta.context["form"].initial[
                "clave_idempotencia"
            ],
        }

    def test_requisicion_muestra_entrada_solo_para_producto_vinculado(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("almacen:validar_requisicion", args=[self.requisicion.pk])
        )
        self.assertContains(respuesta, "Agregar existencias")
        self.assertContains(respuesta, self.producto.nombre)

    def test_usuario_sin_facultad_no_puede_invocar_endpoint(self):
        self.client.force_login(self.sin_permiso)
        url = reverse(
            "almacen:requisicion_agregar_existencias",
            args=[self.requisicion.pk, self.validacion.pk, self.producto.pk],
        )
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_producto_ajeno_no_puede_sustituirse_en_url(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:requisicion_agregar_existencias",
            args=[self.requisicion.pk, self.validacion.pk, self.otro_producto.pk],
        )
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_entrada_desde_requisicion_reabastece_y_regresa_con_embed(self):
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion,
            cantidad_total=Decimal("0.00"),
            oculta_en_listado=True,
        )
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:requisicion_agregar_existencias",
            args=[self.requisicion.pk, self.validacion.pk, self.producto.pk],
        )
        formulario = self.client.get(url + "?embed=1")
        respuesta = self.client.post(url + "?embed=1", self._datos_entrada(formulario))
        self.assertRedirects(
            respuesta,
            reverse("almacen:validar_requisicion", args=[self.requisicion.pk])
            + "?embed=1",
            fetch_redirect_response=False,
        )
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("3.00"))
        self.assertFalse(existencia.oculta_efectiva)
        self.assertEqual(ReservaMaterialAlmacen.objects.count(), 0)

    def test_entrada_desde_preparacion_no_crea_reservas_y_regresa(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:preparacion_agregar_existencias",
            args=[self.preparacion.pk, self.detalle_preparacion.pk],
        )
        formulario = self.client.get(url + "?embed=1")
        respuesta = self.client.post(url + "?embed=1", self._datos_entrada(formulario, "2"))
        self.assertRedirects(
            respuesta,
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
            + "?embed=1",
            fetch_redirect_response=False,
        )
        self.assertEqual(
            ExistenciaAlmacen.objects.get(
                producto=self.producto, ubicacion=self.ubicacion
            ).cantidad_total,
            Decimal("2.00"),
        )
        self.assertEqual(ReservaMaterialAlmacen.objects.count(), 0)

    def test_reintento_contextual_es_idempotente(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:requisicion_agregar_existencias",
            args=[self.requisicion.pk, self.validacion.pk, self.producto.pk],
        )
        formulario = self.client.get(url)
        datos = self._datos_entrada(formulario, "2.50")
        self.client.post(url, datos)
        self.client.post(url, datos)
        existencia = ExistenciaAlmacen.objects.get(
            producto=self.producto, ubicacion=self.ubicacion
        )
        self.assertEqual(existencia.cantidad_total, Decimal("2.50"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 1)

    def test_producto_sin_ubicacion_operativa_bloquea_contexto(self):
        self.producto.ubicacion_predeterminada = None
        self.producto.save(update_fields=["ubicacion_predeterminada"])
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:preparacion_agregar_existencias",
            args=[self.preparacion.pk, self.detalle_preparacion.pk],
        )
        respuesta = self.client.get(url)
        self.assertRedirects(
            respuesta,
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
            + "?embed=1",
            fetch_redirect_response=False,
        )
        self.assertFalse(ExistenciaAlmacen.objects.exists())
