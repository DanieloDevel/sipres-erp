"""SEC07A-002: el calendario solo puede cambiar por POST autorizado con CSRF."""
from datetime import date
import re

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.recursos_humanos.models import DiaNoLaborable
from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema,
)


class SeguridadCalendarioSEC07A02Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.create(clave="RRHH", nombre="Recursos Humanos")
        User = get_user_model()
        for nombre, editar in (("editor", True), ("lector", False)):
            rol = RolSistema.objects.create(
                clave="SEC07A02_" + nombre.upper(), nombre=nombre,
                area="RRHH", jerarquia="OPERATIVO_AREA",
            )
            PermisoRolModulo.objects.create(
                rol=rol, modulo=cls.modulo, puede_ver=True, puede_editar=editar,
            )
            usuario = User.objects.create_user("sec07a02-" + nombre, password="prueba")
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            setattr(cls, nombre, usuario)
        cls.dia = DiaNoLaborable.objects.create(
            nombre="Festivo de prueba", tipo="FESTIVO_OFICIAL",
            fecha_inicio=date(2026, 12, 25), fecha_fin=date(2026, 12, 25),
        )

    def setUp(self):
        self.csrf = Client(enforce_csrf_checks=True)
        self.url = reverse("recursos_humanos:dia_no_laborable_toggle", args=[self.dia.pk])
        self.lista = reverse("recursos_humanos:dias_no_laborables")
        self.fecha_original = self.dia.actualizado_en

    def token(self, usuario):
        self.csrf.force_login(usuario)
        respuesta = self.csrf.get(self.lista + "?embed=1")
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        # El token debe estar dentro del formulario que ejecuta la operación.
        patron = r'<form method="post" action="' + re.escape(self.url) + r'\?embed=1"[^>]*>(.*?)</form>'
        formulario = re.search(patron, html, re.S)
        self.assertIsNotNone(formulario)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', formulario.group(1))
        self.assertIsNotNone(token)
        self.assertIn('type="submit"', formulario.group(1))
        self.assertNotIn('href="' + self.url, html)
        return token.group(1)

    def assert_sin_cambios(self):
        self.dia.refresh_from_db()
        self.assertTrue(self.dia.activo)
        self.assertEqual(self.dia.actualizado_en, self.fecha_original)

    def test_get_head_options_no_modifican(self):
        self.csrf.force_login(self.editor)
        for metodo in (self.csrf.get, self.csrf.head, self.csrf.options):
            with self.subTest(metodo=metodo.__name__):
                respuesta = metodo(self.url)
                self.assertEqual(respuesta.status_code, 405)
                self.assertEqual(respuesta["Allow"], "POST")
                self.assert_sin_cambios()

    def test_post_sin_csrf_no_modifica(self):
        self.token(self.editor)
        self.assertEqual(self.csrf.post(self.url).status_code, 403)
        self.assert_sin_cambios()

    def test_post_csrf_invalido_no_modifica(self):
        self.token(self.editor)
        self.assertEqual(self.csrf.post(self.url, {"csrfmiddlewaretoken": "invalido"}).status_code, 403)
        self.assert_sin_cambios()

    def test_post_origen_ajeno_no_modifica(self):
        token = self.token(self.editor)
        respuesta = self.csrf.post(self.url, {"csrfmiddlewaretoken": token}, HTTP_ORIGIN="https://otro-origen.invalid")
        self.assertEqual(respuesta.status_code, 403)
        self.assert_sin_cambios()

    def test_lector_con_csrf_no_modifica(self):
        token = self.token(self.lector)
        self.assertEqual(self.csrf.post(self.url, {"csrfmiddlewaretoken": token}).status_code, 403)
        self.assert_sin_cambios()

    def test_editor_con_csrf_desactiva_y_reactiva(self):
        token = self.token(self.editor)
        for activo in (False, True):
            respuesta = self.csrf.post(self.url + "?embed=1", {"csrfmiddlewaretoken": token})
            self.assertRedirects(respuesta, self.lista, fetch_redirect_response=False)
            self.dia.refresh_from_db()
            self.assertEqual(self.dia.activo, activo)
        self.assertGreater(self.dia.actualizado_en, self.fecha_original)

    def test_modulo_inactivo_no_modifica(self):
        token = self.token(self.editor)
        ModuloSistema.objects.filter(pk=self.modulo.pk).update(activo=False)
        self.assertEqual(self.csrf.post(self.url, {"csrfmiddlewaretoken": token}).status_code, 403)
        self.assert_sin_cambios()

    def test_anonimo_no_modifica(self):
        # El cliente normal aísla la comprobación de autenticación de la CSRF.
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assert_sin_cambios()

    def test_registro_inexistente_devuelve_404(self):
        token = self.token(self.editor)
        url = reverse("recursos_humanos:dia_no_laborable_toggle", args=[self.dia.pk + 99999])
        self.assertEqual(self.csrf.post(url, {"csrfmiddlewaretoken": token}).status_code, 404)
        self.assert_sin_cambios()
