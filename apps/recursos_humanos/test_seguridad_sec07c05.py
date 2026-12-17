"""SEC-07C-05: proteger la desactivación por baja laboral."""
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.recursos_humanos import test_seguridad_sec07c03 as anterior
from apps.recursos_humanos.models import BajaTrabajador, Trabajador
from apps.sistema.models import PerfilUsuarioSistema, PermisoRolModulo, PermisoUsuarioModulo


class SeguridadBajasSEC07C05Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        anterior.SeguridadAutoridadAdministrativaSEC07C03Tests.setUpTestData.__func__(cls)
        PermisoRolModulo.objects.filter(rol=cls.rol, modulo__clave="RRHH").update(puede_autorizar=True)

    def confirmar(self, trabajador, actor=None):
        baja = BajaTrabajador.objects.create(trabajador=trabajador,
            tipo_baja=BajaTrabajador.TipoBaja.TERMINO_CONTRATO,
            fecha_baja=timezone.localdate(), motivo="Prueba de baja laboral",
            documento_baja=SimpleUploadedFile("baja.pdf", b"%PDF-1.4 prueba"),
            registrado_por=self.editor)
        self.client.force_login(actor or self.editor)
        respuesta = self.client.post(reverse("recursos_humanos:baja_confirmar", args=[baja.pk]))
        baja.refresh_from_db()
        trabajador.refresh_from_db()
        return respuesta, baja

    def denegada(self, trabajador, actor=None):
        respuesta, baja = self.confirmar(trabajador, actor)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(baja.estado, BajaTrabajador.EstadoBaja.REGISTRADA)
        self.assertTrue(trabajador.activo)
        if trabajador.usuario_id:
            self.assertTrue(get_user_model().objects.get(pk=trabajador.usuario_id).is_active)

    def test_baja_propia_denegada(self):
        self.denegada(self.trab_editor)

    def test_baja_superusuario_denegada(self):
        get_user_model().objects.filter(pk=self.otro.pk).update(is_superuser=True)
        self.denegada(self.trab_otro)

    def test_baja_staff_denegada(self):
        get_user_model().objects.filter(pk=self.otro.pk).update(is_staff=True)
        self.denegada(self.trab_otro)

    def test_rol_administrativo_adicional_protegido(self):
        PerfilUsuarioSistema.objects.get(usuario=self.otro).roles_adicionales.add(self.rol_dir)
        self.denegada(self.trab_otro)

    def test_permiso_administrativo_individual_protegido(self):
        PermisoUsuarioModulo.objects.create(perfil=PerfilUsuarioSistema.objects.get(usuario=self.otro),
            modulo=self.sistema, puede_editar=True)
        self.denegada(self.trab_otro)

    def test_vinculo_por_perfil_protegido(self):
        get_user_model().objects.filter(pk=self.otro.pk).update(is_staff=True)
        Trabajador.objects.filter(pk=self.trab_otro.pk).update(usuario=None)
        self.trab_otro.refresh_from_db()
        self.denegada(self.trab_otro)
        self.assertTrue(get_user_model().objects.get(pk=self.otro.pk).is_active)

    def test_baja_ordinaria_permitida(self):
        respuesta, baja = self.confirmar(self.trab_otro)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(baja.estado, BajaTrabajador.EstadoBaja.CONFIRMADA)
        self.assertFalse(self.trab_otro.activo)
        self.otro.refresh_from_db()
        self.assertFalse(self.otro.is_active)

    def test_superusuario_autorizado_confirma_baja_administrativa(self):
        get_user_model().objects.filter(pk=self.otro.pk).update(is_staff=True)
        respuesta, baja = self.confirmar(self.trab_otro, self.superusuario)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(baja.estado, BajaTrabajador.EstadoBaja.CONFIRMADA)
        self.otro.refresh_from_db()
        self.assertFalse(self.otro.is_active)
