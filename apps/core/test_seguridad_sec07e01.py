from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.views import LogoutView
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase
from django.conf import settings
from apps.accounts.middleware import CachePrivadaAutenticacionMiddleware
from apps.accounts.views import SiPREsLogoutView
from apps.core.navigation import safe_navigation_url


class SeguridadSesionSEC07E01Tests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _request(self, auth=True):
        request = self.factory.get('/ventas/')
        request.user = SimpleNamespace(is_authenticated=True) if auth else AnonymousUser()
        return request

    def test_autenticado_no_store_y_vary(self):
        response = CachePrivadaAutenticacionMiddleware(lambda req: HttpResponse('privado'))(self._request())
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('private', response['Cache-Control'])
        self.assertIn('Cookie', response['Vary'])

    def test_no_conserva_cache_publica(self):
        response = HttpResponse('privado', headers={'Cache-Control': 'public, max-age=3600'})
        result = CachePrivadaAutenticacionMiddleware(lambda req: response)(self._request())
        self.assertNotIn('public', result['Cache-Control'])
        self.assertIn('no-store', result['Cache-Control'])

    def test_preserva_no_store_existente(self):
        response = HttpResponse(headers={'Cache-Control': 'private, no-store'})
        result = CachePrivadaAutenticacionMiddleware(lambda req: response)(self._request())
        self.assertEqual(set(result['Cache-Control'].replace(' ', '').split(',')), {'private', 'no-store'})

    def test_anonimo_no_cambia_cache(self):
        response = HttpResponse(headers={'Cache-Control': 'public, max-age=60'})
        result = CachePrivadaAutenticacionMiddleware(lambda req: response)(self._request(False))
        self.assertEqual(result['Cache-Control'], 'public, max-age=60')

    def test_cubre_cierre_de_sesion(self):
        def cerrar(req):
            req.user = AnonymousUser()
            return HttpResponse(status=302)
        self.assertIn('no-store', CachePrivadaAutenticacionMiddleware(cerrar)(self._request())['Cache-Control'])

    def test_cubre_inicio_de_sesion(self):
        def iniciar(req):
            req.user = SimpleNamespace(is_authenticated=True)
            return HttpResponse(status=302)
        self.assertIn('no-store', CachePrivadaAutenticacionMiddleware(iniciar)(self._request(False))['Cache-Control'])

    def test_middleware_registrado_tras_autenticacion(self):
        self.assertLess(settings.MIDDLEWARE.index('django.contrib.auth.middleware.AuthenticationMiddleware'),
            settings.MIDDLEWARE.index('apps.accounts.middleware.CachePrivadaAutenticacionMiddleware'))

    def test_logout_get_y_head_no_muestran_exito(self):
        with patch('apps.accounts.views.messages.info') as info:
            for method in (self.factory.get, self.factory.head):
                request = method('/accounts/logout/')
                request.user = AnonymousUser()
                self.assertEqual(SiPREsLogoutView.as_view()(request).status_code, 405)
            info.assert_not_called()

    def test_logout_post_solo_informa_despues_de_cerrar(self):
        request = self.factory.post('/accounts/logout/')
        with patch.object(LogoutView, 'post', side_effect=RuntimeError('error')), patch('apps.accounts.views.messages.info') as info:
            with self.assertRaises(RuntimeError):
                SiPREsLogoutView().post(request)
            info.assert_not_called()
        response = HttpResponse(status=302)
        with patch.object(LogoutView, 'post', return_value=response), patch('apps.accounts.views.messages.info') as info:
            self.assertIs(SiPREsLogoutView().post(request), response)
            info.assert_called_once()

    def test_destinos_ambiguos_o_externos_rechazados(self):
        for url in ('///externo.invalid/', '//externo.invalid/', '/\\externo.invalid/', '/\n/externo.invalid/', 'javascript:alert(1)', 'https://externo.invalid/', '//[malformado', ' /ventas/'):
            with self.subTest(url=url):
                self.assertEqual(safe_navigation_url(url), '')

    def test_destino_interno_conserva_parametros_legitimos(self):
        self.assertEqual(safe_navigation_url('/ventas/expedientes/1/?embed=1&token=secreto&q=folio'), '/ventas/expedientes/1/?embed=1&q=folio')
