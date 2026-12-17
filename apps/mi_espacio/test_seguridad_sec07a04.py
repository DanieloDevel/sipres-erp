"""SEC07A-004: las consultas no crean intenciones ni alertas de renuncia."""
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.conf import settings
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from apps.recursos_humanos.models import Area, Puesto, Trabajador, IntencionRenuncia, RenunciaVoluntaria
from apps.sistema.models import NotificacionSistema


class SeguridadRenunciaSEC07A04Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        area = Area.objects.create(nombre="Área SEC07A04")
        puesto = Puesto.objects.create(nombre="Puesto SEC07A04")
        for i, nombre in enumerate(("titular", "ajeno"), 1):
            user = get_user_model().objects.create_user(username="sec07a04-" + nombre, password="prueba")
            trabajador = Trabajador.objects.create(nombre="PERSONA", apellido_paterno=nombre.upper(),
                sexo=Trabajador.Sexo.FEMENINO, curp=f"CURPSEC0704TEST0{i}X", rfc=f"RFCSEC07040{i}",
                area=area, puesto=puesto, salario_real_diario="500.00", usuario=user)
            setattr(cls, nombre, user)
            setattr(cls, nombre + "_trabajador", trabajador)
        cls.sin_trabajador = get_user_model().objects.create_user(username="sec07a04-sin", password="prueba")

    def setUp(self):
        self.csrf = Client(enforce_csrf_checks=True)
        self.inicio = reverse("mi_espacio:renuncia_inicio")
        self.nueva = reverse("mi_espacio:renuncia_create")
        self.notificaciones = NotificacionSistema.objects.filter(referencia_modelo="IntencionRenuncia")

    def token(self, usuario):
        self.csrf.force_login(usuario)
        request = HttpRequest()
        token = get_token(request)
        self.csrf.cookies[settings.CSRF_COOKIE_NAME] = request.META["CSRF_COOKIE"]
        return token

    def post_inicio(self, token, **datos):
        return self.csrf.post(self.inicio, {"csrfmiddlewaretoken": token, "accion": "iniciar", **datos})

    def sin_registros(self):
        self.assertEqual(IntencionRenuncia.objects.count(), 0)
        self.assertEqual(self.notificaciones.count(), 0)
        self.assertEqual(RenunciaVoluntaria.objects.count(), 0)

    def test_get_head_inicio_y_nueva_no_crean(self):
        self.token(self.titular)
        for metodo in (self.csrf.get, self.csrf.head):
            self.assertEqual(metodo(self.inicio).status_code, 200)
            self.assertRedirects(metodo(self.nueva), self.inicio, fetch_redirect_response=False)
            self.sin_registros()

    def test_formulario_explicito_post_csrf(self):
        self.csrf.force_login(self.titular)
        respuesta = self.csrf.get(self.inicio)
        self.assertContains(respuesta, f'<form method="post" action="{self.inicio}"')
        self.assertContains(respuesta, 'name="csrfmiddlewaretoken"')
        self.assertContains(respuesta, 'name="accion" value="iniciar"')
        self.sin_registros()

    def test_csrf_ausente_invalido_origen_ajeno(self):
        token = self.token(self.titular)
        for url in (self.inicio, self.nueva):
            for datos, extras in (({}, {}), ({"csrfmiddlewaretoken": "invalido"}, {}),
                    ({"csrfmiddlewaretoken": token}, {"HTTP_ORIGIN": "https://otro.invalid"})):
                self.assertEqual(self.csrf.post(url, {"accion": "iniciar", **datos}, **extras).status_code, 403)
                self.sin_registros()

    def test_metodos_no_admitidos_y_accion_invalida(self):
        token = self.token(self.titular)
        for url in (self.inicio, self.nueva):
            self.assertEqual(self.csrf.options(url).status_code, 405)
        self.assertEqual(self.csrf.post(self.inicio, {"csrfmiddlewaretoken": token}).status_code, 400)
        self.sin_registros()

    def test_anonimo_y_usuario_sin_trabajador(self):
        for url in (self.inicio, self.nueva):
            self.assertEqual(self.client.post(url, {"accion": "iniciar"}).status_code, 302)
        token = self.token(self.sin_trabajador)
        self.assertEqual(self.post_inicio(token).status_code, 302)
        self.sin_registros()

    def test_expediente_inactivo_no_inicia(self):
        Trabajador.objects.filter(pk=self.titular_trabajador.pk).update(activo=False)
        token = self.token(self.titular)
        self.assertEqual(self.post_inicio(token).status_code, 302)
        self.sin_registros()

    def test_post_explicito_crea_una_intencion_y_una_alerta(self):
        token = self.token(self.titular)
        for _ in range(2):
            self.assertRedirects(self.post_inicio(token), self.nueva, fetch_redirect_response=False)
        intencion = IntencionRenuncia.objects.get()
        self.assertEqual(intencion.trabajador_id, self.titular_trabajador.pk)
        self.assertEqual(intencion.usuario_id, self.titular.pk)
        self.assertEqual(intencion.estado, IntencionRenuncia.EstadoIntencion.PENDIENTE)
        alerta = self.notificaciones.get()
        self.assertEqual(str(alerta.referencia_id), str(intencion.pk))
        self.assertEqual(alerta.modulo_destino, NotificacionSistema.ModuloDestino.DIRECCION)
        self.assertEqual(RenunciaVoluntaria.objects.count(), 0)
        self.assertEqual(self.csrf.get(self.nueva).status_code, 200)
        self.assertEqual(self.csrf.get(self.inicio).status_code, 200)
        self.assertEqual(IntencionRenuncia.objects.count(), 1)
        self.assertEqual(self.notificaciones.count(), 1)

    def test_post_directo_formulario_no_inicia(self):
        token = self.token(self.titular)
        respuesta = self.csrf.post(self.nueva, {"csrfmiddlewaretoken": token, "accion": "iniciar"})
        self.assertRedirects(respuesta, self.inicio, fetch_redirect_response=False)
        self.sin_registros()

    def test_parametros_ajenos_no_cambian_titular(self):
        token = self.token(self.titular)
        self.post_inicio(token, trabajador=self.ajeno_trabajador.pk, usuario=self.ajeno.pk)
        self.assertEqual(IntencionRenuncia.objects.get().trabajador_id, self.titular_trabajador.pk)
        token = self.token(self.ajeno)
        self.assertRedirects(self.csrf.get(self.nueva), self.inicio, fetch_redirect_response=False)
        self.assertEqual(IntencionRenuncia.objects.count(), 1)
        self.assertEqual(self.notificaciones.count(), 1)

    def test_renuncia_existente_sin_intencion_no_genera_alerta(self):
        renuncia = RenunciaVoluntaria.objects.create(trabajador=self.titular_trabajador,
            fecha_renuncia=timezone.localdate(), fecha_baja=timezone.localdate())
        token = self.token(self.titular)
        self.assertEqual(self.csrf.get(self.inicio).status_code, 200)
        self.assertEqual(self.csrf.get(self.nueva).status_code, 302)
        self.assertRedirects(self.post_inicio(token), reverse("mi_espacio:renuncia_detail", args=[renuncia.pk]), fetch_redirect_response=False)
        self.assertEqual(IntencionRenuncia.objects.count(), 0)
        self.assertEqual(self.notificaciones.count(), 0)
        self.assertEqual(RenunciaVoluntaria.objects.count(), 1)

    def test_formulario_valido_con_intencion_conserva_generacion(self):
        token = self.token(self.titular)
        self.post_inicio(token)
        fecha = timezone.localdate().isoformat()
        with patch("apps.mi_espacio.views.generar_renuncia_voluntaria_docx") as generar:
            respuesta = self.csrf.post(self.nueva, {"csrfmiddlewaretoken": token,
                "fecha_renuncia": fecha, "fecha_baja": fecha, "motivo": "Motivo de prueba"})
        renuncia = RenunciaVoluntaria.objects.get()
        self.assertEqual(renuncia.trabajador_id, self.titular_trabajador.pk)
        self.assertEqual(renuncia.intencion_renuncia_id, IntencionRenuncia.objects.get().pk)
        self.assertEqual(renuncia.registrado_por_id, self.titular.pk)
        generar.assert_called_once()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.notificaciones.count(), 1)

    def test_fallo_notificacion_revierte_intencion(self):
        token = self.token(self.titular)
        with patch("apps.mi_espacio.views.crear_notificacion_sistema", side_effect=RuntimeError("prueba")):
            with self.assertRaises(RuntimeError):
                self.post_inicio(token)
        self.sin_registros()
