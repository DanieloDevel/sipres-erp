from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.almacen.models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ExistenciaAlmacen,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    SugerenciaTomaExistenciaRequisicion,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
)
from apps.almacen.services.disponibilidad import (
    ESTADO_NO_DISPONIBLE,
    ESTADO_PARCIAL,
    ESTADO_SIN_EXISTENCIA,
    ESTADO_SUFICIENTE,
    consultar_disponibilidad_producto,
)
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    ProductoCotizable,
    RequisicionMaterialVenta,
)


class ConsultaExistenciaCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.usuario = User.objects.create_user(
            username="ventas-existencia",
            password="prueba",
        )
        cls.usuario_sin_permiso = User.objects.create_user(
            username="sin-ventas-existencia",
            password="prueba",
        )
        rol = RolSistema.objects.create(
            nombre="Consulta existencia cotización",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        perfil = PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario_sin_permiso, rol=rol)
        modulo = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        PermisoUsuarioModulo.objects.create(
            perfil=perfil,
            modulo=modulo,
            puede_ver=True,
        )

        cls.categoria = CategoriaAlmacen.objects.create(nombre="Material consulta")
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-C")
        cls.principal = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Principal",
        )
        cls.trasero = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Trasero",
        )
        cls.ubicacion_principal = UbicacionAlmacen.objects.create(
            almacen=cls.principal,
            nombre="Rack A · Espacio 1",
            rack="Rack A",
            espacio=1,
        )
        cls.ubicacion_trasero = UbicacionAlmacen.objects.create(
            almacen=cls.trasero,
            nombre="Rack C · Espacio 1",
            rack="Rack C",
            espacio=1,
        )
        cls.producto = ProductoAlmacen.objects.create(
            codigo="MAT-CONSULTA",
            nombre="Material consultable",
            categoria=cls.categoria,
            unidad=cls.unidad,
        )
        cls.producto_cotizable = ProductoCotizable.objects.create(
            codigo_interno="COT-CONSULTA",
            nombre="Material consultable",
            descripcion_cotizacion="Material consultable",
            producto_almacen_relacionado=cls.producto,
        )
        cls.cliente_obj = Cliente.objects.create(nombre_comercial="Cliente consulta")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente_obj,
            descripcion_solicitud="Consulta de inventario",
            cotizador_responsable=cls.usuario,
            requiere_site_survey=False,
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=cls.expediente,
            cliente=cls.cliente_obj,
            asunto="Cotización consulta",
        )
        cls.detalle = CotizacionDetalle.objects.create(
            cotizacion=cls.cotizacion,
            producto_cotizable=cls.producto_cotizable,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad=Decimal("10.00"),
            descripcion="Material consultable",
            costo_unitario=Decimal("1.00"),
        )

    def setUp(self):
        self.existencia_principal = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion_principal,
            cantidad_total=Decimal("10.00"),
            cantidad_reservada=Decimal("4.00"),
        )

    def consultar(self):
        return consultar_disponibilidad_producto(
            self.producto,
            self.detalle.cantidad,
        )

    def test_stock_suficiente_parcial_y_sin_existencia_considera_reservas(self):
        resultado = self.consultar()
        self.assertEqual(resultado["estado"], ESTADO_PARCIAL)
        self.assertEqual(resultado["stock_total"], Decimal("10.00"))
        self.assertEqual(resultado["stock_reservado"], Decimal("4.00"))
        self.assertEqual(resultado["stock_disponible"], Decimal("6.00"))

        self.existencia_principal.cantidad_total = Decimal("14.00")
        self.existencia_principal.save()
        self.assertEqual(self.consultar()["estado"], ESTADO_SUFICIENTE)

        self.existencia_principal.cantidad_total = Decimal("4.00")
        self.existencia_principal.save()
        self.assertEqual(self.consultar()["estado"], ESTADO_SIN_EXISTENCIA)

    def test_desglosa_principal_y_trasero_sin_mezclarlos(self):
        ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion_trasero,
            cantidad_total=Decimal("7.00"),
        )
        resultado = self.consultar()
        self.assertEqual(resultado["stock_disponible"], Decimal("13.00"))
        self.assertEqual(len(resultado["existencias"]), 2)
        self.assertEqual(
            {item["almacen"]["nombre"] for item in resultado["existencias"]},
            {"Almacén Principal", "Almacén Trasero"},
        )
        for item in resultado["existencias"]:
            self.assertIn(item["almacen"]["nombre"], item["ubicacion"]["etiqueta"])

    def test_existencia_unicamente_en_trasero_conserva_contexto(self):
        self.existencia_principal.delete()
        ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion_trasero,
            cantidad_total=Decimal("12.00"),
        )
        resultado = self.consultar()
        self.assertEqual(resultado["estado"], ESTADO_SUFICIENTE)
        self.assertEqual(resultado["existencias"][0]["almacen"]["nombre"], "Almacén Trasero")

    def test_excluye_existencia_ubicacion_y_almacen_inactivos(self):
        self.existencia_principal.activo = False
        with self.assertRaises(ValidationError):
            self.existencia_principal.save(update_fields=["activo"])
        self.existencia_principal.activo = True

        self.existencia_principal.cantidad_total = Decimal("0.00")
        self.existencia_principal.cantidad_reservada = Decimal("0.00")
        self.existencia_principal.save(
            update_fields=["cantidad_total", "cantidad_reservada"]
        )
        self.existencia_principal.activo = False
        self.existencia_principal.save(update_fields=["activo"])
        resultado = self.consultar()
        self.assertEqual(resultado["stock_disponible"], Decimal("0.00"))
        self.assertEqual(resultado["existencias"], [])

    def test_producto_inactivo_es_no_disponible(self):
        self.producto.activo = False
        with self.assertRaises(ValidationError):
            self.producto.save(update_fields=["activo"])

        self.producto.activo = True
        self.existencia_principal.cantidad_total = Decimal("0.00")
        self.existencia_principal.cantidad_reservada = Decimal("0.00")
        self.existencia_principal.save(
            update_fields=["cantidad_total", "cantidad_reservada"]
        )
        self.producto.activo = False
        self.producto.save(update_fields=["activo"])
        resultado = self.consultar()
        self.assertEqual(resultado["estado"], ESTADO_NO_DISPONIBLE)
        self.assertEqual(resultado["stock_disponible"], Decimal("0.00"))
        self.assertEqual(resultado["existencias"], [])

    def test_endpoint_requiere_permiso_ventas_ver(self):
        url = reverse("ventas:consultar_existencia_detalle_ajax", args=[self.detalle.pk])
        self.client.force_login(self.usuario_sin_permiso)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.usuario)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_endpoint_rechaza_partidas_sin_relacion_exacta(self):
        manual = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            producto_cotizable=None,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad=Decimal("1.00"),
            descripcion="Partida manual",
        )
        sin_relacion = ProductoCotizable.objects.create(
            codigo_interno="SIN-RELACION",
            nombre="Sin relación",
            descripcion_cotizacion="Sin relación",
        )
        detalle_sin_relacion = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            producto_cotizable=sin_relacion,
            cantidad=Decimal("1.00"),
            descripcion="Sin relación",
        )
        self.client.force_login(self.usuario)

        for detalle in (manual, detalle_sin_relacion):
            response = self.client.get(
                reverse("ventas:consultar_existencia_detalle_ajax", args=[detalle.pk])
            )
            self.assertEqual(response.status_code, 400)
            self.assertFalse(response.json()["ok"])

    def test_endpoint_no_consulta_detalle_inexistente(self):
        self.client.force_login(self.usuario)
        response = self.client.get(
            reverse("ventas:consultar_existencia_detalle_ajax", args=[999999])
        )
        # La proteccion comercial no distingue recursos
        # inexistentes de recursos fuera del alcance autorizado.
        self.assertEqual(response.status_code, 403)

    def test_consulta_es_informativa_y_no_produce_efectos(self):
        self.client.force_login(self.usuario)
        conteos_antes = (
            RequisicionMaterialVenta.objects.count(),
            ReservaMaterialAlmacen.objects.count(),
            SugerenciaTomaExistenciaRequisicion.objects.count(),
        )
        stock_antes = (
            self.existencia_principal.cantidad_total,
            self.existencia_principal.cantidad_reservada,
            self.existencia_principal.cantidad_disponible,
        )

        response = self.client.get(
            reverse("ventas:consultar_existencia_detalle_ajax", args=[self.detalle.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["informativo"])
        self.assertIn("puede cambiar", response.json()["aviso"])
        self.assertEqual(
            conteos_antes,
            (
                RequisicionMaterialVenta.objects.count(),
                ReservaMaterialAlmacen.objects.count(),
                SugerenciaTomaExistenciaRequisicion.objects.count(),
            ),
        )
        self.existencia_principal.refresh_from_db()
        self.assertEqual(
            stock_antes,
            (
                self.existencia_principal.cantidad_total,
                self.existencia_principal.cantidad_reservada,
                self.existencia_principal.cantidad_disponible,
            ),
        )

    def test_detalle_muestra_accion_solo_con_relacion_almacen(self):
        self.client.force_login(self.usuario)
        response = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        self.assertContains(response, "Revisar existencia")
        self.assertContains(response, "modalExistenciaAlmacen")
