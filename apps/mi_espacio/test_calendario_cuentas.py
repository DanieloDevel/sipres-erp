from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.contrib.staticfiles import finders

from apps.mi_espacio.models import EventoCalendarioPersonal


class CalendarioCuentaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("sin-expediente", password="prueba")
        self.otro = get_user_model().objects.create_user("otra-cuenta", password="prueba")
        self.client.force_login(self.usuario)

    def test_usuario_sin_expediente_solo_tiene_reglamento(self):
        respuesta = self.client.get(reverse("mi_espacio:index"))
        self.assertContains(respuesta, reverse("mi_espacio:reglamento_interno"))
        self.assertNotContains(respuesta, 'id="miEspacioCalendar"')
        self.assertNotContains(respuesta, 'id="modalEventoPersonal"')
        self.assertNotContains(respuesta, "Mis solicitudes")
        self.assertNotContains(respuesta, "Iniciar trámite de renuncia")
        self.assertEqual(self.client.get(reverse("mi_espacio:reglamento_interno")).status_code, 200)
        inicio = timezone.now() + timedelta(days=1)
        respuesta = self.client.post(reverse("mi_espacio:calendario_evento_crear"), {"titulo": "Recordatorio", "inicio": inicio.isoformat()})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(EventoCalendarioPersonal.objects.filter(usuario=self.usuario).exists())
        self.assertEqual(self.client.get(reverse("mi_espacio:calendario_eventos")).status_code, 403)

    def test_cuenta_administrativa_no_elimina_eventos_existentes(self):
        for propietario in (self.usuario, self.otro):
            evento = EventoCalendarioPersonal.objects.create(usuario=propietario, titulo="Privado", inicio=timezone.now())
            self.assertEqual(self.client.post(reverse("mi_espacio:calendario_evento_eliminar", args=[evento.pk])).status_code, 403)
            self.assertTrue(EventoCalendarioPersonal.objects.filter(pk=evento.pk).exists())

    def test_superusuario_sin_trabajador_solo_reglamento(self):
        admin = get_user_model().objects.create_superuser("tecnico", "", "prueba")
        self.client.force_login(admin)
        respuesta = self.client.get(reverse("mi_espacio:index"))
        self.assertContains(respuesta, 'id="sipresProfileModal"')
        self.assertContains(respuesta, "Administrador del sistema")
        self.assertNotContains(respuesta, 'id="miEspacioCalendar"')
        self.assertEqual(self.client.get(reverse("mi_espacio:calendario_eventos")).status_code, 403)

    def test_modal_incluye_solo_datos_del_usuario_actual(self):
        self.usuario.email = "propio-perfil@example.invalid"
        self.usuario.save(update_fields=["email"])
        self.otro.email = "ajeno-perfil@example.invalid"
        self.otro.save(update_fields=["email"])
        respuesta = self.client.get(reverse("mi_espacio:index"))
        self.assertContains(respuesta, 'data-bs-target="#sipresProfileModal"')
        self.assertContains(respuesta, self.usuario.email)
        self.assertNotContains(respuesta, self.otro.email)

    def test_panel_directo_es_el_contenedor_de_scroll_vertical(self):
        respuesta = self.client.get(reverse("mi_espacio:index"))
        self.assertContains(
            respuesta,
            'class="workspace-panel workspace-panel--scrollable active"',
            html=False,
        )
        ruta_css = finders.find("css/base/workspace.css")
        self.assertIsNotNone(ruta_css)
        with open(ruta_css, encoding="utf-8") as archivo:
            css = archivo.read()
        self.assertIn(".workspace-panel--scrollable", css)
        self.assertIn("overflow-y: auto", css)

    def test_vista_embed_deja_el_scroll_en_el_documento_embebido(self):
        respuesta = self.client.get(reverse("mi_espacio:index"), {"embed": "1", "wt": "1"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'class="embed-body"', html=False)
        self.assertNotContains(respuesta, "workspace-panel--scrollable")
