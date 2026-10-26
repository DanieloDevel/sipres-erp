from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import reverse


class SidebarAlmacenTests(TestCase):
    def _render_sidebar(self, usuario):
        request = RequestFactory().get('/')
        request.user = usuario
        return render_to_string('layouts/sidebar.html', request=request)

    def test_opciones_de_almacen_reutilizan_rutas_y_worktabs(self):
        usuario = get_user_model().objects.create_superuser(
            username='sidebar-almacen',
            email='sidebar@example.com',
            password='test',
        )

        contenido = self._render_sidebar(usuario)

        self.assertIn(f'{reverse("almacen:paqueteria")}?embed=1', contenido)
        self.assertIn('data-tab-id="almacen-paqueteria"', contenido)
        self.assertIn('data-tab-title="Almacén - Paquetería"', contenido)
        self.assertIn(f'{reverse("almacen:entregas_internas")}?embed=1', contenido)
        self.assertIn('data-tab-id="almacen-abastecimiento-interno"', contenido)
        self.assertIn('data-tab-title="Almacén - Abastecimiento interno"', contenido)
        self.assertIn(f'{reverse("almacen:solicitud_compra_nueva")}?embed=1', contenido)
        self.assertIn('data-tab-id="almacen-solicitud-compra-nueva"', contenido)
        self.assertIn(f'{reverse("almacen:solicitudes_compra_enviadas")}?embed=1', contenido)
        self.assertIn('data-tab-id="almacen-solicitudes-compra"', contenido)
        self.assertIn('data-tab-title="Almacén - Solicitudes enviadas"', contenido)

    def test_usuario_sin_permiso_no_visualiza_opciones_de_almacen(self):
        usuario = get_user_model().objects.create_user(
            username='sidebar-sin-almacen',
            password='test',
        )

        contenido = self._render_sidebar(usuario)

        self.assertNotIn('data-tab-id="almacen-paqueteria"', contenido)
        self.assertNotIn('data-tab-id="almacen-abastecimiento-interno"', contenido)
        self.assertNotIn('data-tab-id="almacen-solicitudes-compra"', contenido)

    def test_sidebar_distingue_rutas_de_almacen_y_compras_en_worktabs(self):
        contenido = (Path(settings.BASE_DIR) / 'static/js/base/sidebar-menu.js').read_text()
        self.assertIn('url.pathname.startsWith("/almacen/")', contenido)
        self.assertIn('url.pathname.startsWith("/compras/")', contenido)
        self.assertIn('texto.startsWith("compras")', contenido)
