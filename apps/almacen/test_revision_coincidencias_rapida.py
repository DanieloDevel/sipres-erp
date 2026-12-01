from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
"""Validación rápida de coincidencias; ejecutar solo con settings_test aislado."""
from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from django.urls import reverse

from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio, RequisicionMaterialVenta, RequisicionMaterialVentaDetalle

from .models import (
    AlmacenFisico, CategoriaAlmacen, ProductoAlmacen, UbicacionAlmacen,
    UnidadMedidaAlmacen, ValidacionRequisicionAlmacen,
)
from .views import buscar_candidatos_almacen_para_detalle


class RevisionRapidaCoincidenciasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        rol = RolSistema.objects.create(
            nombre="Revisión rápida de almacén", area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True, puede_preparar_material=True,
        )
        cls.usuario = get_user_model().objects.create_user("revision-rapida")
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        cls.sin_permiso = get_user_model().objects.create_user("revision-ajena")
        almacen = AlmacenFisico.objects.create(empresa=AlmacenFisico.Empresa.GDS, nombre="Principal test")
        ubicacion = UbicacionAlmacen.objects.create(almacen=almacen, nombre="Rack test")
        categoria = CategoriaAlmacen.objects.create(nombre="Equipo test")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-RAPIDA")
        cls.incorrecto = ProductoAlmacen.objects.create(
            codigo="PRD-RAP-1", nombre="Colector de polvo para taladro",
            categoria=categoria, unidad=unidad, ubicacion_predeterminada=ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cls.correcto = ProductoAlmacen.objects.create(
            codigo="PRD-RAP-2", nombre="Lector RFID de proximidad para control de acceso",
            categoria=categoria, unidad=unidad, ubicacion_predeterminada=ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cls.hub = ProductoAlmacen.objects.create(
            codigo="PRD-RAP-3", nombre="Super Hub USB 7 puertos",
            categoria=categoria, unidad=unidad, ubicacion_predeterminada=ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente test")
        expediente = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Prueba")
        cotizacion = crear_cotizacion_con_folio_prueba(expediente=expediente, cliente=cliente, asunto="Prueba")
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=expediente, cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        )
        cls.detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion, partida=1, tipo="MATERIAL",
            descripcion="lector RFID de proximidad para control de acceso a puertas",
            cantidad_requerida=Decimal("6.00"), unidad="PZA",
        )
        cls.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=cls.requisicion, detalle_requisicion=cls.detalle,
            producto_alternativo=cls.incorrecto, cantidad_requerida=Decimal("6.00"),
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            prevalidado_automaticamente=True,
        )

    def url_rapida(self):
        return reverse(
            "almacen:verificar_coincidencia_requisicion",
            args=[self.requisicion.pk, self.validacion.pk],
        )

    def test_descartar_no_cambia_inventario_y_pendiente_perdura_tras_get(self):
        self.client.force_login(self.usuario)
        response = self.client.post(self.url_rapida(), {
            "accion": "descartar", "producto_id": self.incorrecto.pk,
        })
        self.assertEqual(response.status_code, 302)
        self.validacion.refresh_from_db()
        self.assertIsNone(self.validacion.producto_alternativo_id)
        self.assertEqual(self.validacion.estado, ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR)
        self.assertEqual(self.validacion.cantidad_cubierta, Decimal("0.00"))
        with patch("apps.almacen.views.prevalidar_requisicion_automaticamente") as prevalidar:
            self.assertEqual(self.client.get(reverse("almacen:validar_requisicion", args=[self.requisicion.pk])).status_code, 200)
            prevalidar.assert_not_called()

    def test_stock_reciente_dispara_refresco(self):
        """Evita resultados obsoletos sin volver a precalcular en cada GET."""
        self.client.force_login(self.usuario)
        self.incorrecto.fecha_ultimo_movimiento = timezone.now() + timedelta(seconds=5)
        self.incorrecto.save(update_fields=["fecha_ultimo_movimiento", "actualizado_en"])
        with patch("apps.almacen.views.prevalidar_requisicion_automaticamente") as prevalidar:
            respuesta = self.client.get(reverse("almacen:validar_requisicion", args=[self.requisicion.pk]))
            self.assertEqual(respuesta.status_code, 200)
            prevalidar.assert_called_once()

    def test_stock_sin_movimiento_nuevo_no_recalcula(self):
        self.client.force_login(self.usuario)
        with patch("apps.almacen.views.prevalidar_requisicion_automaticamente") as prevalidar:
            respuesta = self.client.get(reverse("almacen:validar_requisicion", args=[self.requisicion.pk]))
            self.assertEqual(respuesta.status_code, 200)
            prevalidar.assert_not_called()

    def test_confirmar_mantiene_producto_y_responsable(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.post(self.url_rapida(), {
            "accion": "confirmar", "producto_id": self.incorrecto.pk,
        }).status_code, 302)
        self.validacion.refresh_from_db()
        self.assertEqual(self.validacion.producto_alternativo_id, self.incorrecto.pk)
        self.assertEqual(self.validacion.validado_por_id, self.usuario.pk)
        self.assertFalse(self.validacion.prevalidado_automaticamente)

    def test_rechaza_producto_desactualizado(self):
        self.client.force_login(self.usuario)
        self.client.post(self.url_rapida(), {"accion": "descartar", "producto_id": self.correcto.pk})
        self.validacion.refresh_from_db()
        self.assertEqual(self.validacion.producto_alternativo_id, self.incorrecto.pk)

    def test_get_y_usuario_ajeno_no_pueden_modificar(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url_rapida()).status_code, 405)
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(self.url_rapida(), {
            "accion": "descartar", "producto_id": self.incorrecto.pk,
        }).status_code, 403)

    def test_coincidencias_sin_relacion_no_se_propongan(self):
        resultados = buscar_candidatos_almacen_para_detalle(self.detalle)
        ids = {item["producto"].pk for item in resultados}
        self.assertNotIn(self.incorrecto.pk, ids)
        self.assertIn(self.correcto.pk, ids)

    def test_un_puerto_compartido_no_basta_para_patch_panel(self):
        self.detalle.descripcion = "patch panel Cat6 de 24 puertos para gabinete"
        ids = {item["producto"].pk for item in buscar_candidatos_almacen_para_detalle(self.detalle)}
        self.assertNotIn(self.hub.pk, ids)
