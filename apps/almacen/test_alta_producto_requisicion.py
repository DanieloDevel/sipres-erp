from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    ProductoCotizable,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
)

from .models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ExistenciaAlmacen,
    MovimientoInventarioAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
    ValidacionRequisicionAlmacen,
)


class AltaProductoDesdeRequisicionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        rol = RolSistema.objects.create(
            nombre="Alta contextual de productos",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True, puede_crear=True,
            puede_editar=True, puede_registrar_entrada_manual=True,
            puede_preparar_material=True, puede_administrar_catalogos=True,
        )
        cls.usuario = get_user_model().objects.create_user("alta-contextual")
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        cls.sin_permisos = get_user_model().objects.create_user("alta-denegada")
        cls.solo_crear = get_user_model().objects.create_user("alta-solo-crear")
        perfil_solo_crear = PerfilUsuarioSistema.objects.create(
            usuario=cls.solo_crear, rol=None
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil_solo_crear, modulo=modulo,
            puede_ver=True, puede_crear=True, puede_editar=False,
            puede_administrar_catalogos=True,
        )

        cls.categoria = CategoriaAlmacen.objects.create(nombre="Material nuevo")
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-ALTA")
        cls.almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS, nombre="Principal alta"
        )
        cls.ubicacion = UbicacionAlmacen.objects.create(
            almacen=cls.almacen, nombre="Rack A · Frente · Espacio 1"
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente alta")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Servicio alta contextual"
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente, cliente=cliente, asunto="Alta contextual"
        )
        cls.producto_cotizable = ProductoCotizable.objects.create(
            nombre="Conector especial inexistente",
            descripcion_cotizacion="Conector especial inexistente",
            tipo=ProductoCotizable.TipoConcepto.MATERIAL,
            unidad_cotizacion="PZA",
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=expediente, cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        )
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion, producto_cotizable=cls.producto_cotizable,
            partida=1, tipo="MATERIAL", descripcion="Conector especial inexistente",
            cantidad_requerida=Decimal("4.00"), unidad="PZA",
        )
        cls.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=cls.requisicion, detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO,
            cantidad_requerida=Decimal("4.00"), producto_requiere_alta=True,
        )

    def setUp(self):
        self.url = reverse(
            "almacen:requisicion_dar_alta_producto",
            args=[self.requisicion.pk, self.validacion.pk],
        )

    def datos_producto(self, codigo="MANIPULADO-DESDE-NAVEGADOR"):
        return {
            "codigo": codigo,
            "nombre": "Conector especial inexistente",
            "descripcion": "Material solicitado en la requisición",
            "categoria": self.categoria.pk,
            "unidad": self.unidad.pk,
            "almacen": self.almacen.pk,
            "ubicacion_predeterminada": self.ubicacion.pk,
            "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE,
            "stock_minimo": "0.00",
            "estado_uso": ProductoAlmacen.EstadoUso.NUEVO,
            "dias_alerta_caducidad": "30",
            "meses_alerta_obsolescencia": "12",
            "activo": "on",
        }

    def test_flujo_producto_alta_entrada_y_validacion(self):
        self.client.force_login(self.usuario)
        inicial = self.client.get(
            reverse("almacen:validar_requisicion", args=[self.requisicion.pk])
        )
        self.assertContains(inicial, "Dar de alta producto")
        self.assertContains(inicial, 'id="modalAltaProductoRequisicion"')
        self.assertContains(inicial, "modal-dialog modal-xl modal-dialog-centered modal-dialog-scrollable")
        self.assertContains(
            inicial,
            'id="formAltaProductoRequisicion" class="modal-content"',
        )
        self.assertContains(inicial, "alta_producto_requisicion.css")
        self.requisicion.refresh_from_db()
        estado_antes_alta = self.requisicion.estado

        alta = self.client.post(
            self.url, self.datos_producto(), HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(alta.status_code, 201)
        producto = ProductoAlmacen.objects.get(codigo="PRD-00001")
        self.validacion.refresh_from_db()
        self.producto_cotizable.refresh_from_db()
        self.assertEqual(self.validacion.producto_exacto, producto)
        self.assertEqual(
            self.producto_cotizable.producto_almacen_relacionado, producto
        )
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())
        self.requisicion.refresh_from_db()
        self.assertEqual(self.requisicion.estado, estado_antes_alta)
        self.assertFalse(self.requisicion.resultado_almacen_enviado)
        self.assertIn("Agregar existencias", alta.json()["html"])

        entrada_url = reverse(
            "almacen:requisicion_agregar_existencias",
            args=[self.requisicion.pk, self.validacion.pk, producto.pk],
        )
        formulario = self.client.get(entrada_url)
        entrada = self.client.post(entrada_url, {
            "cantidad": "4.00",
            "motivo": "Entrada posterior al alta contextual",
            "clave_idempotencia": formulario.context["form"].initial[
                "clave_idempotencia"
            ],
        })
        self.assertEqual(entrada.status_code, 302)
        final = self.client.get(
            reverse("almacen:validar_requisicion", args=[self.requisicion.pk])
        )
        self.validacion.refresh_from_db()
        self.assertEqual(
            self.validacion.estado,
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
        )
        self.assertContains(final, "Todo el material está disponible")

    def test_requiere_crear_y_editar(self):
        for usuario in (self.sin_permisos, self.solo_crear):
            self.client.force_login(usuario)
            self.assertEqual(
                self.client.post(self.url, self.datos_producto()).status_code, 403
            )
        self.assertFalse(ProductoAlmacen.objects.exists())

    def test_datos_invalidos_y_reintento_no_crean_duplicados(self):
        self.client.force_login(self.usuario)
        invalida = self.datos_producto()
        invalida["nombre"] = ""
        self.assertEqual(self.client.post(self.url, invalida).status_code, 400)
        self.assertFalse(ProductoAlmacen.objects.exists())

        self.assertEqual(self.client.post(self.url, self.datos_producto()).status_code, 201)
        self.assertEqual(self.client.post(self.url, self.datos_producto()).status_code, 409)
        self.assertEqual(ProductoAlmacen.objects.filter(codigo="PRD-00001").count(), 1)

    def test_requisicion_cerrada_operativamente_no_admite_alta(self):
        self.client.force_login(self.usuario)
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(update_fields=["resultado_almacen_enviado"])
        self.assertEqual(self.client.post(self.url, self.datos_producto()).status_code, 409)
        self.assertFalse(ProductoAlmacen.objects.exists())

    def test_endpoint_es_solo_post_y_exige_csrf(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.usuario)
        self.assertEqual(
            csrf_client.post(self.url, self.datos_producto()).status_code, 403
        )
        self.assertFalse(ProductoAlmacen.objects.exists())
