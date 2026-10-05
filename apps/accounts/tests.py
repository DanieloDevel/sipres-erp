from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import PerfilUsuarioSistema
from django.test import override_settings
from django.core import mail
from django.core.cache import cache
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from apps.accounts.tokens import token_recuperacion
from apps.recursos_humanos.models import Trabajador, Area, Puesto


User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RecuperacionPasswordTests(TestCase):
    def setUp(self):
        cache.clear()
        self.usuario = User.objects.create_user("recuperar", password="Temporal#7894Az", email="anterior@example.com")
        self.perfil = PerfilUsuarioSistema.objects.create(usuario=self.usuario, activo=True, debe_cambiar_password=True)
        self.trabajador = Trabajador.objects.create(
            nombre="PRUEBA", apellido_paterno="CORREO", sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPRESET000000001", rfc="RFCRESET0001", salario_real_diario="500.00",
            area=Area.objects.create(nombre="Pruebas correo"),
            puesto=Puesto.objects.create(nombre="Pruebas correo"),
            usuario=self.usuario, correo="vigente@example.com", activo=True,
        )
        self.url = reverse("accounts:recuperar_password")

    def enlace(self):
        usuario = User.objects.get(pk=self.usuario.pk)
        return reverse("accounts:restablecer_password", kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(usuario.pk)),
            "token": token_recuperacion.make_token(usuario),
        })

    def test_envia_al_correo_vigente_no_a_la_copia_antigua(self):
        respuesta = self.client.post(self.url, {"email": "vigente@example.com"})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["vigente@example.com"])
        self.assertIn("restablecer-password/", mail.outbox[0].body)
        self.assertNotIn("Temporal#7894Az", mail.outbox[0].body)
        import re
        enlace = re.search(r"http://testserver([^\s]+)", mail.outbox[0].body).group(1)
        self.assertEqual(self.client.get(enlace).status_code, 302)

    def test_cuenta_inactiva_no_envia(self):
        self.usuario.is_active = False
        self.usuario.save()
        self.client.post(self.url, {"email": "vigente@example.com"})
        self.assertEqual(len(mail.outbox), 0)

    def test_cuenta_sin_correo_registrado_no_envia(self):
        self.trabajador.correo = ""
        self.trabajador.save(update_fields=["correo"])
        respuesta = self.client.post(self.url, {"email": "vigente@example.com"})
        self.assertRedirects(respuesta, reverse("accounts:recuperacion_enviada"))
        self.assertEqual(len(mail.outbox), 0)

    def test_correo_compartido_no_envia(self):
        otro = User.objects.create_user("otro-reset", password="Temporal#7894Az")
        Trabajador.objects.create(
            nombre="OTRO", apellido_paterno="CORREO", sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPRESET000000002", rfc="RFCRESET0002", salario_real_diario="500.00",
            area=self.trabajador.area, puesto=self.trabajador.puesto,
            usuario=otro, correo="vigente@example.com", activo=True,
        )
        self.client.post(self.url, {"email": "vigente@example.com"})
        self.assertEqual(len(mail.outbox), 0)

    def test_desconocido_y_baja_no_envian(self):
        respuesta = self.client.post(self.url, {"email": "nadie@example.com"})
        self.trabajador.activo = False
        self.trabajador.save()
        baja = self.client.post(self.url, {"email": "vigente@example.com"})
        self.assertEqual(respuesta.url, baja.url)
        self.assertEqual(len(mail.outbox), 0)

    def test_limita_reenvios(self):
        for _ in range(3):
            self.client.post(self.url, {"email": "vigente@example.com"})
        self.assertEqual(len(mail.outbox), 1)

    def test_restablece_y_no_reutiliza_enlace(self):
        enlace = self.enlace()
        respuesta = self.client.get(enlace)
        self.assertEqual(respuesta.status_code, 302)
        nueva = "CambioSeguro#8264Qz"
        respuesta = self.client.post(respuesta.url, {"new_password1": nueva, "new_password2": nueva})
        self.assertRedirects(respuesta, reverse("accounts:recuperacion_completa"))
        self.usuario.refresh_from_db()
        self.perfil.refresh_from_db()
        self.assertTrue(self.usuario.check_password(nueva))
        self.assertFalse(self.perfil.debe_cambiar_password)
        self.assertFalse(self.client.get(enlace).context["validlink"])
        self.assertTrue(self.client.login(username=self.usuario.username, password=nueva))
        self.assertFalse(self.client.login(
            username=self.usuario.username,
            password="Temporal#7894Az",
        ))

    def test_cambio_correo_invalida_enlace(self):
        enlace = self.enlace()
        self.trabajador.correo = "nuevo@example.com"
        self.trabajador.save()
        self.assertFalse(self.client.get(enlace).context["validlink"])

    def test_baja_invalida_enlace(self):
        enlace = self.enlace()
        self.trabajador.activo = False
        self.trabajador.save()
        self.assertFalse(self.client.get(enlace).context["validlink"])

    @override_settings(PASSWORD_RESET_TIMEOUT=-1)
    def test_enlace_vencido(self):
        self.assertFalse(self.client.get(self.enlace()).context["validlink"])

    def test_primer_acceso_permite_recuperar(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(self.url).status_code, 200)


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
