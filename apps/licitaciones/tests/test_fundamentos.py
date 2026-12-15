from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve, reverse

from apps.licitaciones.views import index


class FundamentosLicitacionesTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.url = reverse("licitaciones:index")

    def request(self, method="get", user=None):
        request = getattr(self.factory, method)(self.url)
        request.user = user if user is not None else SimpleNamespace(is_authenticated=True)
        return request

    def test_ruta(self):
        self.assertEqual(self.url, "/licitaciones/")
        self.assertIs(resolve(self.url).func, index)

    def test_anonimo_redirige_al_login(self):
        response = index(self.request(user=AnonymousUser()))
        self.assertEqual(response.status_code, 302)
        self.assertIn("next=", response.url)

    @patch("apps.licitaciones.views.exigir_permiso", side_effect=PermissionDenied)
    def test_usuario_sin_permiso(self, permiso):
        request = self.request()
        with self.assertRaises(PermissionDenied):
            index(request)
        permiso.assert_called_once_with(request.user, "ver")

    @patch("apps.licitaciones.views.render", return_value=HttpResponse("Dashboard"))
    @patch("apps.licitaciones.views.contexto_dashboard", return_value={"total_expedientes": 0})
    @patch("apps.licitaciones.views.exigir_permiso")
    def test_usuario_con_permiso(self, permiso, contexto, render):
        request = self.request()
        self.assertEqual(index(request).status_code, 200)
        permiso.assert_called_once_with(request.user, "ver")
        contexto.assert_called_once_with()
        render.assert_called_once_with(request, "licitaciones/index.html", {"total_expedientes": 0})

    def test_post_no_permitido(self):
        self.assertEqual(index(self.request("post")).status_code, 405)

    def test_plantilla(self):
        html = get_template("licitaciones/index.html").render({})
        self.assertIn("Expedientes recientes", html)
        self.assertIn('content="licitaciones-dashboard"', html)
