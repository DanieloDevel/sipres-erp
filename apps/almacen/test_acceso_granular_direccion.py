from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.almacen.models import ProductoAlmacen
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)


class AccesoGranularDireccionAlmacenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.get_or_create(
            clave="ALMACEN", defaults={"nombre": "Almacén"}
        )[0]
        cls.rol_direccion = RolSistema.objects.create(
            clave="TEST_DIRECCION_CONSULTA_ALMACEN",
            nombre="Dirección con consulta de Almacén",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_almacen = RolSistema.objects.create(
            clave="TEST_ALMACEN_OPERATIVO_GRANULAR",
            nombre="Almacén operativo granular",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.rol_almacen_consulta = RolSistema.objects.create(
            clave="TEST_ALMACEN_SOLO_CONSULTA_GRANULAR",
            nombre="Almacén solo consulta granular",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_direccion, modulo=cls.modulo, puede_ver=True
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_almacen, modulo=cls.modulo,
            puede_ver=True, puede_preparar_material=True,
            puede_entregar_material=True, puede_administrar_catalogos=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_almacen_consulta, modulo=cls.modulo, puede_ver=True
        )
        User = get_user_model()
        cls.direccion = User.objects.create_user(username="direccion_almacen_lectura")
        cls.almacen = User.objects.create_user(username="almacen_operativo_granular")
        cls.almacen_consulta = User.objects.create_user(username="almacen_solo_consulta")
        cls.superusuario = User.objects.create_superuser(
            username="admin_granular", email="admin@example.test", password="x"
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.direccion, rol=cls.rol_direccion)
        PerfilUsuarioSistema.objects.create(usuario=cls.almacen, rol=cls.rol_almacen)
        PerfilUsuarioSistema.objects.create(
            usuario=cls.almacen_consulta, rol=cls.rol_almacen_consulta
        )

    def test_direccion_solo_consulta_cuatro_submodulos(self):
        self.client.force_login(self.direccion)
        for nombre in (
            "requisiciones_pendientes", "productos",
            "entregas_internas", "historial_movimientos",
        ):
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.get(reverse(f"almacen:{nombre}")).status_code, 200)

        for nombre in ("requisicion_consulta", "producto_detail", "entrega_interna_detalle"):
            with self.subTest(nombre=nombre):
                self.assertEqual(
                    self.client.get(reverse(f"almacen:{nombre}", args=[999999])).status_code,
                    404,
                )

    def test_entrada_almacen_redirige_a_una_seccion_permitida(self):
        self.client.force_login(self.direccion)
        respuesta = self.client.get(reverse("almacen:index"))
        self.assertRedirects(
            respuesta, reverse("almacen:requisiciones_pendientes"),
            fetch_redirect_response=False,
        )

    def test_direccion_recibe_403_en_submodulos_prohibidos(self):
        self.client.force_login(self.direccion)
        for nombre in (
            "solicitud_compra_nueva", "solicitudes_compra_enviadas",
            "categorias", "unidades", "ubicaciones", "existencias",
            "paqueteria", "cuarentenas", "incidencias", "bajas",
        ):
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.get(reverse(f"almacen:{nombre}")).status_code, 403)

    def test_post_rechazado_no_modifica_catalogo(self):
        self.client.force_login(self.direccion)
        antes = ProductoAlmacen.objects.count()
        respuesta = self.client.post(reverse("almacen:producto_create"), {"nombre": "No crear"})
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(ProductoAlmacen.objects.count(), antes)

    def test_consulta_no_muestra_controles_operativos(self):
        self.client.force_login(self.direccion)
        productos = self.client.get(reverse("almacen:productos"))
        entregas = self.client.get(reverse("almacen:entregas_internas"))
        requisiciones = self.client.get(reverse("almacen:requisiciones_pendientes"))
        self.assertNotContains(productos, "Agregar producto")
        self.assertNotContains(productos, "Editar producto")
        self.assertNotContains(entregas, "Registrar entrega")
        self.assertNotContains(requisiciones, "Revisar materiales")
        self.assertNotContains(requisiciones, "Continuar proceso")

    def test_sidebar_solo_muestra_los_cuatro_destinos_permitidos(self):
        request = RequestFactory().get("/")
        request.user = self.direccion
        html = render_to_string(
            "layouts/sidebar.html", {"request": request, "user": self.direccion}
        )
        for etiqueta in ("Requisiciones", "Productos", "Abastecimiento interno", "Historial"):
            self.assertIn(etiqueta, html)
        for etiqueta in (
            "Dashboard Almacén", "Solicitar reabastecimiento", "Solicitudes enviadas",
            "Categorías", "Unidades de medida", "Ubicaciones", "Existencias", "Paquetería",
        ):
            self.assertNotIn(etiqueta, html)

    def test_rol_adicional_legitimo_conserva_operacion(self):
        self.direccion.perfil_sistema.roles_adicionales.add(self.rol_almacen)
        self.client.force_login(self.direccion)
        self.assertNotEqual(
            self.client.get(reverse("almacen:paqueteria")).status_code, 403
        )

    def test_rol_de_almacen_solo_lectura_no_se_convierte_en_operativo(self):
        self.client.force_login(self.almacen_consulta)
        self.assertEqual(
            self.client.get(reverse("almacen:paqueteria")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("almacen:productos")).status_code, 200
        )

    def test_permiso_individual_operativo_conserva_operacion(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.direccion.perfil_sistema,
            modulo=self.modulo,
            puede_preparar_material=True,
        )
        self.client.force_login(self.direccion)
        self.assertNotEqual(
            self.client.get(reverse("almacen:paqueteria")).status_code, 403
        )

    def test_almacen_y_superusuario_conservan_acceso(self):
        for usuario in (self.almacen, self.superusuario):
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertNotEqual(
                    self.client.get(reverse("almacen:paqueteria")).status_code, 403
                )
