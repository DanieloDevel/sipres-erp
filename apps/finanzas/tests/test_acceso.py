from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.finanzas import views
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
)


class FinanzasAccesoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuario_modelo = get_user_model()
        cls.autorizado = usuario_modelo.objects.create_user(
            username="finanzas-autorizado",
            password="pruebas-seguras",
        )
        cls.sin_permiso = usuario_modelo.objects.create_user(
            username="finanzas-sin-permiso",
            password="pruebas-seguras",
        )
        modulo = ModuloSistema.objects.create(
            clave="FINANZAS",
            nombre="Área Contable–Finanzas",
            activo=True,
        )
        for usuario in (cls.autorizado, cls.sin_permiso):
            PerfilUsuarioSistema.objects.create(usuario=usuario, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=cls.autorizado.perfil_sistema,
            modulo=modulo,
            puede_ver=True,
        )

    def test_url_principal_resuelve_vista_finanzas(self):
        coincidencia = resolve("/finanzas/")
        self.assertIs(coincidencia.func, views.index)
        self.assertEqual(coincidencia.namespace, "finanzas")
        self.assertEqual(reverse("finanzas:index"), "/finanzas/")

    def test_usuario_no_autenticado_usa_flujo_institucional(self):
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertEqual(respuesta.status_code, 302)
        destino = urlparse(respuesta.url)
        self.assertEqual(destino.path, "/accounts/login/")
        self.assertEqual(parse_qs(destino.query).get("next"), ["/finanzas/"])

    def test_usuario_sin_permiso_recibe_403(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertEqual(respuesta.status_code, 403)
        self.assertTemplateUsed(respuesta, "sistema/acceso_denegado.html")

    def test_usuario_autorizado_ve_dashboard_neutro(self):
        self.client.force_login(self.autorizado)
        respuesta = self.client.get(f'{reverse("finanzas:index")}?embed=1')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "finanzas/index.html")
        self.assertContains(respuesta, "Preparación de prefacturas y seguimiento documental de Ventas y Licitaciones.")
        self.assertContains(
            respuesta,
            "No hay documentos visibles",
        )
        self.assertContains(respuesta, 'id="sipresNavigationContext"')
        self.assertContains(respuesta, '"tabId": "finanzas-dashboard"')
        self.assertNotContains(respuesta, "Timbrar")
        self.assertNotContains(respuesta, "Cancelar CFDI")

    def test_superusuario_sin_perfil_puede_ver_dashboard(self):
        superusuario = get_user_model().objects.create_superuser(
            username="finanzas-superusuario",
            email="finanzas-admin@example.invalid",
            password="pruebas-seguras",
        )
        self.client.force_login(superusuario)
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "finanzas/index.html")

    def test_bandeja_prefacturas_independiente_respeta_permisos(self):
        url = reverse("finanzas:prefacturas")

        self.client.force_login(self.autorizado)
        respuesta = self.client.get(url, {"embed": 1})
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "finanzas/documentos.html")
        self.assertContains(respuesta, 'id="sipresNavigationContext"')

        for metodo in (self.client.post, self.client.put, self.client.head):
            with self.subTest(metodo=metodo.__name__):
                self.assertEqual(metodo(url).status_code, 405)

        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.logout()
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 302)
        destino = urlparse(respuesta.url)
        self.assertEqual(destino.path, "/accounts/login/")
        self.assertEqual(parse_qs(destino.query).get("next"), [url])

    def test_dashboard_acepta_exclusivamente_get(self):
        self.client.force_login(self.autorizado)
        url = reverse("finanzas:index")
        for metodo in (self.client.post, self.client.head):
            with self.subTest(metodo=metodo.__name__):
                respuesta = metodo(url)
                self.assertEqual(respuesta.status_code, 405)

    def test_sidebar_abre_dashboard_en_worktab(self):
        request = RequestFactory().get("/")
        request.user = self.autorizado
        html = render_to_string("layouts/sidebar.html", request=request)
        self.assertIn('data-tab-id="finanzas-dashboard"', html)
        self.assertIn('data-navigation-module="finanzas"', html)
        self.assertIn('data-tab-url="/finanzas/?embed=1"', html)

    @patch("apps.ventas.services.activacion_operativa.evaluar_activacion_por_pago")
    @patch("apps.ventas.services.pagos.registrar_pago_cotizacion")
    def test_dashboard_no_invoca_operacion_comercial(self, registrar_pago, activar):
        self.client.force_login(self.autorizado)
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertEqual(respuesta.status_code, 200)
        registrar_pago.assert_not_called()
        activar.assert_not_called()
