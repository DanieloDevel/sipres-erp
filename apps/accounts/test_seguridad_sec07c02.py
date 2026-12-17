"""SEC-07C-02: mantener elegibilidad al consumir un enlace de recuperación."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from apps.accounts.tokens import token_recuperacion
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import PerfilUsuarioSistema

User = get_user_model()


class SeguridadRecuperacionSEC07C02Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.area = Area.objects.create(nombre="Recuperacion prueba")
        cls.puesto = Puesto.objects.create(nombre="Recuperacion prueba")
        cls.usuario = User.objects.create_user("sec07c02", password="Temporal#7894Az")
        cls.perfil = PerfilUsuarioSistema.objects.create(usuario=cls.usuario, activo=True)
        cls.trabajador = Trabajador.objects.create(nombre="Prueba", apellido_paterno="Correo", sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPRESET000000001", rfc="RFCRESET0001", salario_real_diario="500.00", area=cls.area, puesto=cls.puesto,
            usuario=cls.usuario, correo="vigente@example.com", activo=True)

    def enlace(self):
        usuario = User.objects.get(pk=self.usuario.pk)
        token = token_recuperacion.make_token(usuario)
        return reverse("accounts:restablecer_password", kwargs={"uidb64": urlsafe_base64_encode(force_bytes(usuario.pk)), "token": token})

    def rechazar(self, url):
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.context["validlink"])

    def test_enlace_legitimo(self):
        self.assertEqual(self.client.get(self.enlace()).status_code, 302)

    def test_promocion_staff_invalida_enlace(self):
        url = self.enlace()
        User.objects.filter(pk=self.usuario.pk).update(is_staff=True)
        self.rechazar(url)

    def test_promocion_superusuario_invalida_enlace(self):
        url = self.enlace()
        User.objects.filter(pk=self.usuario.pk).update(is_superuser=True)
        self.rechazar(url)

    def test_correo_ahora_compartido_invalida_enlace(self):
        url = self.enlace()
        otro = User.objects.create_user("sec07c02-otro", password="Temporal#7894Az")
        Trabajador.objects.create(nombre="Otra", apellido_paterno="Persona", sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPRESET000000002", rfc="RFCRESET0002", salario_real_diario="500.00", area=self.area, puesto=self.puesto,
            usuario=otro, correo="vigente@example.com", activo=True)
        self.rechazar(url)

    def test_promocion_despues_de_abrir_enlace_invalida_post(self):
        respuesta = self.client.get(self.enlace())
        self.assertEqual(respuesta.status_code,302)
        User.objects.filter(pk=self.usuario.pk).update(is_superuser=True)
        respuesta = self.client.post(respuesta.url, {"new_password1":"Nueva#Password7894Az", "new_password2":"Nueva#Password7894Az"})
        self.assertEqual(respuesta.status_code,200)
        self.assertFalse(respuesta.context["validlink"])
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password("Temporal#7894Az"))
