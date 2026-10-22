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

    def test_usuario_sin_trabajador_consulta_y_gestiona_agenda_personal(self):
        self.assertContains(self.client.get(reverse("mi_espacio:index")), "Mi calendario")
        inicio = timezone.now() + timedelta(days=1)
        respuesta = self.client.post(reverse("mi_espacio:calendario_evento_crear"), {"titulo": "Recordatorio", "inicio": inicio.isoformat()})
        self.assertEqual(respuesta.status_code, 201)
        evento = EventoCalendarioPersonal.objects.get(usuario=self.usuario)
        respuesta = self.client.get(reverse("mi_espacio:calendario_eventos"), {"start": timezone.localdate().isoformat(), "end": (timezone.localdate() + timedelta(days=3)).isoformat()})
        self.assertContains(respuesta, "Recordatorio")
        self.assertEqual(self.client.post(reverse("mi_espacio:calendario_evento_eliminar", args=[evento.pk])).status_code, 200)

    def test_no_puede_eliminar_evento_de_otra_cuenta(self):
        evento = EventoCalendarioPersonal.objects.create(usuario=self.otro, titulo="Privado", inicio=timezone.now())
        self.assertEqual(self.client.post(reverse("mi_espacio:calendario_evento_eliminar", args=[evento.pk])).status_code, 404)

    def test_superusuario_sin_trabajador_no_falla(self):
        admin = get_user_model().objects.create_superuser("tecnico", "", "prueba")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("mi_espacio:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("mi_espacio:calendario_eventos")).status_code, 200)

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
