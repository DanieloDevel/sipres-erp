from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio, RequisicionMaterialVenta, RequisicionMaterialVentaDetalle

from .models import (
    AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, MovimientoInventarioAlmacen,
    ProductoAlmacen, ReservaMaterialAlmacen, UbicacionAlmacen, UnidadMedidaAlmacen,
    ValidacionRequisicionAlmacen,
)


class AltaContextualCompraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        rol = RolSistema.objects.create(
            nombre="Almacén alta compra", area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True, puede_editar=True,
            puede_preparar_material=True, puede_registrar_entrada_manual=True,
            puede_administrar_catalogos=True,
        )
        cls.usuario = get_user_model().objects.create_user("alta-compra")
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        cls.consulta = get_user_model().objects.create_user("alta-compra-consulta")

        almacen = AlmacenFisico.objects.create(empresa=AlmacenFisico.Empresa.GDS, nombre="Principal compra")
        cls.ubicacion = UbicacionAlmacen.objects.create(almacen=almacen, nombre="Rack compra")
        categoria = CategoriaAlmacen.objects.create(nombre="Compra contextual")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-COMPRA")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="CTX-COMPRA", nombre="Material comprado", categoria=categoria,
            unidad=unidad, ubicacion_predeterminada=cls.ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente compra contextual")
        expediente = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Servicio")
        cotizacion = crear_cotizacion_con_folio_prueba(expediente=expediente, cliente=cliente, asunto="Compra")
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=expediente, cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
            resultado_almacen_enviado=True, proyectos_reviso_resultado_almacen=True,
        )
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion, partida=1, tipo="MATERIAL",
            descripcion="Material comprado", cantidad_requerida=Decimal("4.00"), unidad="PZA",
        )
        cls.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=cls.requisicion, detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            producto_exacto=cls.producto, cantidad_requerida=Decimal("4.00"),
            cantidad_a_comprar=Decimal("4.00"),
            decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_TODO,
        )

    def setUp(self):
        self.url = reverse(
            "almacen:registrar_alta_compra_requisicion",
            args=[self.requisicion.pk, self.validacion.pk],
        )

    def _datos(self, response, cantidad):
        return {
            "producto": self.producto.pk,
            "ubicacion": self.ubicacion.pk,
            "cantidad": cantidad,
            "motivo": "Recepción física verificada",
            "clave_idempotencia": response.context["form"].initial["clave_idempotencia"],
        }

    def test_orden_muestra_registrar_alta_solo_a_operativo(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse("almacen:orden_preparacion_servicio", args=[self.requisicion.pk]))
        self.assertContains(response, "Registrar alta")
        self.client.force_login(self.consulta)
        response = self.client.get(reverse("almacen:orden_preparacion_servicio", args=[self.requisicion.pk]))
        self.assertEqual(response.status_code, 403)

    def test_get_no_modifica_inventario(self):
        self.client.force_login(self.usuario)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'id="altaContextualProductoNuevoCampos" disabled',
            html=False,
        )
        self.assertContains(response, "alta_contextual_compra.js")
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_producto_existente_no_exige_campos_de_producto_nuevo(self):
        self.client.force_login(self.usuario)
        form = self.client.get(self.url)
        datos = self._datos(form, "2.00")
        self.assertNotIn("crear_producto", datos)
        response = self.client.post(self.url, datos)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ProductoAlmacen.objects.filter(pk=self.producto.pk).count(), 1)

    def test_producto_nuevo_con_campos_incompletos_muestra_errores(self):
        self.client.force_login(self.usuario)
        form = self.client.get(self.url)
        datos = self._datos(form, "1.00")
        datos.pop("producto")
        datos["crear_producto"] = "on"
        response = self.client.post(self.url, datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["producto_form"].errors)
        self.assertContains(response, 'id="altaContextualProductoNuevoCampos"')
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_cantidad_invalida_muestra_error_y_no_escribe(self):
        self.client.force_login(self.usuario)
        form = self.client.get(self.url)
        response = self.client.post(self.url, self._datos(form, "0"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("cantidad", response.context["form"].errors)
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_ingreso_parcial_y_reintento_no_duplican(self):
        self.client.force_login(self.usuario)
        form = self.client.get(self.url)
        datos = self._datos(form, "2.00")
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        existencia = ExistenciaAlmacen.objects.get(producto=self.producto, ubicacion=self.ubicacion)
        self.assertEqual(existencia.cantidad_total, Decimal("2.00"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 1)
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        self.assertEqual(self.client.get(self.url).context["resumen"]["cantidad_pendiente"], Decimal("2.00"))

    def test_no_admite_superar_pendiente(self):
        self.client.force_login(self.usuario)
        form = self.client.get(self.url)
        response = self.client.post(self.url, self._datos(form, "5.00"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "supera el saldo pendiente")
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_post_sin_permiso_es_403_y_no_escribe(self):
        self.client.force_login(self.consulta)
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_error_de_auditoria_revierte_inventario_y_movimiento(self):
        self.client.force_login(self.usuario)
        form = self.client.get(self.url)
        with patch(
            "apps.almacen.services.entradas_inventario.registrar_evento_inventario",
            side_effect=RuntimeError("auditoría no disponible"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url, self._datos(form, "1.00"))
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_superusuario_conserva_acceso(self):
        superusuario = get_user_model().objects.create_superuser(
            "alta-compra-admin", password="solo-prueba"
        )
        self.client.force_login(superusuario)
        self.assertEqual(self.client.get(self.url).status_code, 200)
