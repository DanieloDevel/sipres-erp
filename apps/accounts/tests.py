from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import PerfilUsuarioSistema


User = get_user_model()


class CambioPasswordInicialTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.password_temporal = "Temporal#9842Ab"
        cls.password_nuevo = "NuevaClave#7319Segura"

        cls.usuario = User.objects.create_user(
            username="primer.acceso",
            password=cls.password_temporal,
            first_name="Usuario",
            last_name="Prueba",
            is_active=True,
        )

        cls.perfil = PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario,
            activo=True,
            debe_cambiar_password=True,
        )

    def setUp(self):
        self.usuario.refresh_from_db()
        self.perfil.refresh_from_db()

    def test_login_con_password_temporal_redirige_a_cambio_obligatorio(self):
        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.usuario.username,
                "password": self.password_temporal,
            },
        )

        self.assertRedirects(
            response,
            reverse("accounts:cambiar_password_inicial"),
            fetch_redirect_response=False,
        )

    def test_middleware_impide_entrar_a_mi_espacio(self):
        login_correcto = self.client.login(
            username=self.usuario.username,
            password=self.password_temporal,
        )

        self.assertTrue(login_correcto)

        response = self.client.get(
            reverse("mi_espacio:index"),
        )

        self.assertRedirects(
            response,
            reverse("accounts:cambiar_password_inicial"),
            fetch_redirect_response=False,
        )

    def test_puede_abrir_pantalla_de_cambio_obligatorio(self):
        self.client.login(
            username=self.usuario.username,
            password=self.password_temporal,
        )

        response = self.client.get(
            reverse("accounts:cambiar_password_inicial"),
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertTemplateUsed(
            response,
            "accounts/cambiar_password_inicial.html",
        )

    def test_cambiar_password_desactiva_bandera_y_mantiene_sesion(self):
        self.client.login(
            username=self.usuario.username,
            password=self.password_temporal,
        )

        response = self.client.post(
            reverse("accounts:cambiar_password_inicial"),
            {
                "new_password1": self.password_nuevo,
                "new_password2": self.password_nuevo,
            },
        )

        self.assertRedirects(
            response,
            reverse("mi_espacio:index"),
            fetch_redirect_response=False,
        )

        self.usuario.refresh_from_db()
        self.perfil.refresh_from_db()

        self.assertFalse(
            self.perfil.debe_cambiar_password
        )

        self.assertTrue(
            self.usuario.check_password(
                self.password_nuevo
            )
        )

        self.assertFalse(
            self.usuario.check_password(
                self.password_temporal
            )
        )

        # update_session_auth_hash() debe conservar
        # al usuario autenticado.
        response = self.client.get(
            reverse("mi_espacio:index"),
        )

        self.assertNotEqual(
            response.status_code,
            302,
        )

    def test_password_temporal_deja_de_funcionar_y_nuevo_si_funciona(self):
        self.client.login(
            username=self.usuario.username,
            password=self.password_temporal,
        )

        self.client.post(
            reverse("accounts:cambiar_password_inicial"),
            {
                "new_password1": self.password_nuevo,
                "new_password2": self.password_nuevo,
            },
        )

        self.client.logout()

        login_temporal = self.client.login(
            username=self.usuario.username,
            password=self.password_temporal,
        )

        self.assertFalse(
            login_temporal
        )

        login_nuevo = self.client.login(
            username=self.usuario.username,
            password=self.password_nuevo,
        )

        self.assertTrue(
            login_nuevo
        )

    def test_usuario_sin_cambio_pendiente_no_puede_volver_a_pantalla_inicial(self):
        self.perfil.debe_cambiar_password = False
        self.perfil.save(
            update_fields=[
                "debe_cambiar_password",
                "actualizado_en",
            ]
        )

        self.client.login(
            username=self.usuario.username,
            password=self.password_temporal,
        )

        response = self.client.get(
            reverse("accounts:cambiar_password_inicial"),
        )

        self.assertRedirects(
            response,
            reverse("mi_espacio:index"),
            fetch_redirect_response=False,
        )