"""SEC-07C-04: proteger el destino efectivo de recuperación desde RRHH."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.recursos_humanos import test_seguridad_sec07c01 as anterior
from apps.recursos_humanos.models import Trabajador
from apps.sistema.models import PerfilUsuarioSistema


class SeguridadCorreoRecuperacionSEC07C04Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        anterior.SeguridadAutoridadPropiaSEC07C01Tests.setUpTestData.__func__(cls)
        cls.superusuario = get_user_model().objects.create_superuser("sec07c04-admin", password="Temporal#7894Az")
        cls.trab_otro.correo = "vigente@example.com"
        cls.trab_otro.save(update_fields=["correo"])

    datos = anterior.SeguridadAutoridadPropiaSEC07C01Tests.datos
    editar = anterior.SeguridadAutoridadPropiaSEC07C01Tests.editar

    def test_tercero_no_puede_redirigir_recuperacion(self):
        self.assertEqual(self.editar(self.trab_otro, correo="distinto@example.com").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.correo, "vigente@example.com")

    def test_tercero_no_puede_eliminar_correo(self):
        self.assertEqual(self.editar(self.trab_otro, correo="").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.correo, "vigente@example.com")

    def test_tercero_no_puede_asignar_primer_correo(self):
        self.trab_otro.correo = ""
        self.trab_otro.save(update_fields=["correo"])
        self.assertEqual(self.editar(self.trab_otro, correo="nuevo@example.com").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertFalse(self.trab_otro.correo)

    def test_datos_laborales_sin_cambio_correo_permitidos(self):
        self.assertEqual(self.editar(self.trab_otro, correo="vigente@example.com", telefono="2280000000").status_code, 302)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.telefono, "2280000000")

    def test_propio_correo_ordinario_permitido(self):
        self.assertEqual(self.editar(self.trab_editor, correo="propio@example.com").status_code, 302)
        self.trab_editor.refresh_from_db()
        self.assertEqual(self.trab_editor.correo, "propio@example.com")

    def test_superusuario_puede_actualizar_correo_ajeno(self):
        self.client.force_login(self.superusuario)
        respuesta = self.client.post(reverse("recursos_humanos:trabajador_update", args=[self.trab_otro.pk]),
            self.datos(self.trab_otro, correo="autorizado@example.com"))
        self.assertEqual(respuesta.status_code, 302)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.correo, "autorizado@example.com")

    def test_vinculo_solo_por_perfil_tambien_protegido(self):
        Trabajador.objects.filter(pk=self.trab_otro.pk).update(usuario=None)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.editar(self.trab_otro, correo="distinto@example.com").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.correo, "vigente@example.com")
