"""SEC-07A-01: pruebas de regresión de la matriz institucional."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse, HttpResponseForbidden
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.sistema.decorators import permiso_cualquier_modulo_required, permiso_modulo_required
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, PermisoUsuarioModulo, RolSistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso


class SeguridadPermisosSEC07A01Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ventas = ModuloSistema.objects.create(clave='VENTAS', nombre='Ventas')
        cls.direccion = ModuloSistema.objects.create(clave='DIRECCION', nombre='Dirección')
        cls.finanzas = ModuloSistema.objects.create(clave='FINANZAS', nombre='Finanzas')
        cls.rol = RolSistema.objects.create(clave='SEC07_VENTAS', nombre='Ventas', area='VENTAS', jerarquia='OPERATIVO_AREA')
        cls.otro = RolSistema.objects.create(clave='SEC07_LIC', nombre='Licitaciones', area='LICITACIONES', jerarquia='OPERATIVO_AREA')
        cls.user = get_user_model().objects.create_user('sec07-operador')
        cls.perfil = PerfilUsuarioSistema.objects.create(usuario=cls.user, rol=cls.rol)
        cls.grant = PermisoRolModulo.objects.create(rol=cls.rol, modulo=cls.ventas, puede_ver=True, puede_editar=True)

    def respuesta(self, usuario, pares, *, simple=False, denegar=True):
        request = RequestFactory().get('/sec07-prueba/')
        request.user = usuario
        vista = lambda request: HttpResponse('OK')
        if simple:
            vista = permiso_modulo_required(*pares[0])(vista)
        else:
            vista = permiso_cualquier_modulo_required(pares, denegar_con_403=denegar)(vista)
        with patch('apps.sistema.decorators.render', return_value=HttpResponseForbidden()), patch('apps.sistema.decorators.messages.error'):
            return vista(request)

    def comprobar(self, esperado, modulo='VENTAS', accion='ver'):
        self.user.refresh_from_db()
        perfil = self.user.perfil_sistema
        self.assertEqual(usuario_tiene_permiso(self.user, modulo, accion), esperado)
        self.assertEqual(perfil.tiene_permiso(modulo, accion), esperado)
        for simple in (True, False):
            self.assertEqual(self.respuesta(self.user, [(modulo, accion)], simple=simple).status_code, 200 if esperado else 403)

    def test_concesion_rol_y_accion_no_concedida(self):
        self.comprobar(True)
        self.comprobar(True, accion='editar')
        self.comprobar(False, accion='eliminar')
        self.comprobar(False, accion='desconocida')

    def test_modulo_inactivo_con_rol_e_individual(self):
        PermisoUsuarioModulo.objects.create(perfil=self.perfil, modulo=self.ventas, puede_ver=True)
        self.ventas.activo = False
        self.ventas.save(update_fields=['activo'])
        self.comprobar(False)
        self.ventas.activo = True
        self.ventas.save(update_fields=['activo'])
        self.comprobar(True)

    def test_usuario_inactivo(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        self.comprobar(False)

    def test_perfil_inactivo(self):
        self.perfil.activo = False
        self.perfil.save(update_fields=['activo'])
        self.comprobar(False)

    def test_rol_inactivo_y_concesion_individual_independiente(self):
        self.rol.activo = False
        self.rol.save(update_fields=['activo'])
        self.comprobar(False)
        PermisoUsuarioModulo.objects.create(perfil=self.perfil, modulo=self.ventas, puede_ver=True)
        self.comprobar(True)
        self.comprobar(False, accion='editar')

    def test_rol_adicional_activo_e_inactivo(self):
        self.perfil.roles_adicionales.add(self.otro)
        PermisoRolModulo.objects.create(rol=self.otro, modulo=self.direccion, puede_ver=True)
        self.comprobar(True, modulo='DIRECCION')
        self.otro.activo = False
        self.otro.save(update_fields=['activo'])
        self.comprobar(False, modulo='DIRECCION')

    def test_revocacion_y_casilla_individual_no_niega_rol(self):
        PermisoUsuarioModulo.objects.create(perfil=self.perfil, modulo=self.ventas, puede_ver=False)
        self.comprobar(True)
        self.grant.puede_ver = False
        self.grant.save(update_fields=['puede_ver'])
        self.comprobar(False)

    def test_any_y_redireccion_original(self):
        self.assertEqual(self.respuesta(self.user, [('DIRECCION','ver'),('VENTAS','ver')]).status_code, 200)
        r = self.respuesta(self.user, [('DIRECCION','ver')], denegar=False)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/mi-espacio/')

    def test_anonimo_y_usuario_sin_perfil(self):
        for usuario in (AnonymousUser(), get_user_model().objects.create_user('sec07-sin-perfil')):
            self.assertFalse(usuario_tiene_permiso(usuario, 'VENTAS'))
            self.assertEqual(self.respuesta(usuario, [('VENTAS','ver')]).status_code, 403)

    def test_superusuario_activo_y_perfil_sin_bypass(self):
        admin = get_user_model().objects.create_superuser('sec07-admin', password='test-no-real')
        perfil = PerfilUsuarioSistema.objects.create(usuario=admin)
        self.ventas.activo = False
        self.ventas.save(update_fields=['activo'])
        self.assertTrue(usuario_tiene_permiso(admin, 'VENTAS'))
        self.assertFalse(perfil.tiene_permiso('VENTAS'))
        self.assertEqual(self.respuesta(admin, [('VENTAS','ver')]).status_code, 200)
        admin.is_active = False
        admin.save(update_fields=['is_active'])
        self.assertFalse(usuario_tiene_permiso(admin, 'VENTAS'))
        self.assertEqual(self.respuesta(admin, [('VENTAS','ver')]).status_code, 403)

    def test_excepcion_prefacturacion_licitaciones_no_amplia_matriz(self):
        self.perfil.roles_adicionales.add(self.otro)
        for accion in ('ver','crear_prefactura','editar_prefactura'):
            self.assertTrue(usuario_tiene_permiso(self.user,'FINANZAS',accion))
            self.assertFalse(self.perfil.tiene_permiso('FINANZAS',accion))
        self.assertFalse(usuario_tiene_permiso(self.user,'FINANZAS','administrar_emisores'))
        self.finanzas.activo = False
        self.finanzas.save(update_fields=['activo'])
        self.assertFalse(usuario_tiene_permiso(self.user,'FINANZAS','ver'))

    def test_ruta_real_ventas_denegada_antes_de_consultar_registro(self):
        self.ventas.activo = False
        self.ventas.save(update_fields=['activo'])
        url = reverse('ventas:cotizacion_consulta_transversal', kwargs={'pk': 999999})
        request = RequestFactory().get(url)
        request.user = self.user
        match = resolve(url)
        with patch('apps.sistema.decorators.render', return_value=HttpResponseForbidden()):
            response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 403)
