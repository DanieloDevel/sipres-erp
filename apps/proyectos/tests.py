from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import resolve, reverse

from apps.proyectos import views as proyectos_views
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)


class ProyectosIndexTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.create(
            clave="PROYECTOS",
            nombre="Proyectos",
        )
        cls.rol = RolSistema.objects.create(
            nombre="Proyectos prueba",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.usuario_autorizado = get_user_model().objects.create_user(
            username="proyectos-autorizado",
            password="prueba",
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_autorizado,
            rol=cls.rol,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol,
            modulo=cls.modulo,
            puede_ver=True,
        )
        cls.usuario_sin_permiso = get_user_model().objects.create_user(
            username="proyectos-sin-permiso",
            password="prueba",
        )

    def test_url_principal_existe_y_resuelve_namespace(self):
        url = reverse("proyectos:index")

        self.assertEqual(url, "/proyectos/")
        self.assertEqual(resolve(url).view_name, "proyectos:index")

    def test_usuario_con_permiso_puede_acceder(self):
        self.client.force_login(self.usuario_autorizado)

        response = self.client.get(reverse("proyectos:index"))

        self.assertEqual(response.status_code, 200)

    def test_usuario_sin_permiso_recibe_acceso_denegado(self):
        self.client.force_login(self.usuario_sin_permiso)

        response = self.client.get(reverse("proyectos:index"))

        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "sistema/acceso_denegado.html")

    def test_vista_utiliza_template_de_proyectos(self):
        self.client.force_login(self.usuario_autorizado)

        response = self.client.get(reverse("proyectos:index"))

        self.assertTemplateUsed(response, "proyectos/index.html")

    def test_app_no_declara_modelos(self):
        modelos = list(apps.get_app_config("proyectos").get_models())

        self.assertEqual(modelos, [])

    def test_urls_operativas_utilizan_namespace_proyectos(self):
        casos = (
            ("proyectos:cotizaciones_aprobadas", (), proyectos_views.proyectos_cotizaciones_aprobadas),
            ("proyectos:generar_requisicion", (1,), proyectos_views.cotizacion_generar_requisicion_material),
            ("proyectos:requisicion_detail", (1,), proyectos_views.requisicion_material_detail),
            ("proyectos:enviar_requisicion_almacen", (1,), proyectos_views.proyectos_enviar_requisicion_almacen),
            ("proyectos:resultado_almacen", (1,), proyectos_views.proyectos_resultado_almacen),
            ("proyectos:decidir_validacion", (1, 2), proyectos_views.requisicion_material_decidir_validacion_proyectos),
            ("proyectos:confirmar_decisiones", (1,), proyectos_views.requisicion_material_confirmar_decisiones_proyectos),
            ("proyectos:programar_visita", (1, 2), proyectos_views.proyectos_programar_visita),
            ("proyectos:resultados_almacen", (), proyectos_views.proyectos_resultados_almacen_index),
            ("proyectos:conciliacion_visita", (1,), proyectos_views.proyectos_conciliacion_visita),
            ("proyectos:conciliacion_servicio", (1,), proyectos_views.proyectos_conciliacion_servicio),
            ("proyectos:conclusion_visita", (1,), proyectos_views.conclusion_visita),
            ("proyectos:preparar_siguiente_visita", (1,), proyectos_views.preparar_siguiente_visita),
            ("proyectos:enviar_siguiente_visita_almacen", (1,), proyectos_views.enviar_siguiente_visita_almacen),
            ("proyectos:cerrar_servicio", (1,), proyectos_views.cerrar_servicio),
        )

        for nombre, args, vista in casos:
            with self.subTest(nombre=nombre):
                self.assertIs(resolve(reverse(nombre, args=args)).func, vista)

    def test_urls_legacy_de_ventas_apuntan_a_vistas_de_proyectos(self):
        casos = (
            ("ventas:proyectos_cotizaciones_aprobadas", (), proyectos_views.proyectos_cotizaciones_aprobadas),
            ("ventas:cotizacion_generar_requisicion_material", (1,), proyectos_views.cotizacion_generar_requisicion_material),
            ("ventas:proyectos_enviar_requisicion_almacen", (1,), proyectos_views.proyectos_enviar_requisicion_almacen),
            ("ventas:proyectos_resultado_almacen", (1,), proyectos_views.proyectos_resultado_almacen),
            ("ventas:requisicion_material_decidir_validacion_proyectos", (1, 2), proyectos_views.requisicion_material_decidir_validacion_proyectos),
            ("ventas:requisicion_material_confirmar_decisiones_proyectos", (1,), proyectos_views.requisicion_material_confirmar_decisiones_proyectos),
            ("ventas:proyectos_programar_visita", (1, 2), proyectos_views.proyectos_programar_visita),
            ("ventas:proyectos_resultados_almacen", (), proyectos_views.proyectos_resultados_almacen_index),
            ("ventas:proyectos_conciliacion_visita", (1,), proyectos_views.proyectos_conciliacion_visita),
            ("ventas:proyectos_conciliacion_servicio", (1,), proyectos_views.proyectos_conciliacion_servicio),
        )

        for nombre, args, vista in casos:
            with self.subTest(nombre=nombre):
                self.assertIs(resolve(reverse(nombre, args=args)).func, vista)

    def test_urls_legacy_de_almacen_apuntan_a_vistas_de_proyectos(self):
        casos = (
            ("almacen:conclusion_visita", (1,), proyectos_views.conclusion_visita),
            ("almacen:preparar_siguiente_visita", (1,), proyectos_views.preparar_siguiente_visita),
            ("almacen:enviar_siguiente_visita_almacen", (1,), proyectos_views.enviar_siguiente_visita_almacen),
            ("almacen:cerrar_servicio", (1,), proyectos_views.cerrar_servicio),
        )

        for nombre, args, vista in casos:
            with self.subTest(nombre=nombre):
                self.assertIs(resolve(reverse(nombre, args=args)).func, vista)
