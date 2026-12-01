"""Pruebas focalizadas: un superusuario activo administra emisores sin perfil institucional."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse

from apps.finanzas.models import ConfiguracionFiscalEmisor, EmisorFiscal
from apps.finanzas.services.emisores import (
    activar_configuracion,
    crear_configuracion,
    guardar_emisor,
    puede_administrar_configuracion,
    puede_administrar_emisores,
)
from apps.sistema.models import ModuloSistema


class SuperusuarioAdministracionFiscalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ModuloSistema.objects.create(clave="FINANZAS", nombre="Finanzas", activo=True)
        User = get_user_model()
        cls.superusuario = User(username="superusuario_fiscal_prueba", is_staff=True, is_superuser=True)
        cls.superusuario.set_unusable_password()
        cls.superusuario.save()
        cls.regular = User(username="usuario_sin_rol_fiscal", is_staff=True)
        cls.regular.set_unusable_password()
        cls.regular.save()

    @staticmethod
    def _emisor():
        return {
            "rfc": "GDS010101AA1", "alias": "GDS PRUEBA",
            "tipo_persona": EmisorFiscal.TipoPersona.MORAL,
            "empresa": None, "orden": 1,
        }

    @staticmethod
    def _config():
        return {
            "razon_social": "GDS PRUEBA",
            "regimen_fiscal": "601", "codigo_postal_expedicion": "91000",
            "observaciones": "Prueba automatizada sin CSD ni timbrado",
        }

    def test_superusuario_sin_perfil_puede_gestionar_emisores_y_configuracion(self):
        self.assertFalse(hasattr(self.superusuario, "perfil_sistema"))
        self.assertTrue(puede_administrar_emisores(self.superusuario))
        self.assertTrue(puede_administrar_configuracion(self.superusuario))
        emisor = guardar_emisor(actor=self.superusuario, datos=self._emisor())
        config = crear_configuracion(actor=self.superusuario, emisor_id=emisor.pk, datos=self._config())
        activar_configuracion(actor=self.superusuario, configuracion_id=config.pk)
        config.refresh_from_db()
        self.assertEqual(config.estado, ConfiguracionFiscalEmisor.Estado.VIGENTE)

    def test_superusuario_ve_formulario_y_boton(self):
        self.client.force_login(self.superusuario)
        respuesta = self.client.get(reverse("finanzas:emisores"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Registrar emisor")
        respuesta_form = self.client.get(reverse("finanzas:emisor_nuevo"))
        self.assertEqual(respuesta_form.status_code, 200)

    def test_usuario_staff_sin_rol_ni_permisos_no_puede_administrar(self):
        self.assertFalse(puede_administrar_emisores(self.regular))
        self.assertFalse(puede_administrar_configuracion(self.regular))
        with self.assertRaises(PermissionDenied):
            guardar_emisor(actor=self.regular, datos=self._emisor())
        self.client.force_login(self.regular)
        self.assertEqual(self.client.get(reverse("finanzas:emisor_nuevo")).status_code, 403)

    def test_superusuario_inactivo_no_puede_administrar(self):
        self.superusuario.is_active = False
        self.superusuario.save(update_fields=["is_active"])
        self.assertFalse(puede_administrar_emisores(self.superusuario))
        self.assertFalse(puede_administrar_configuracion(self.superusuario))
        with self.assertRaises(PermissionDenied):
            guardar_emisor(actor=self.superusuario, datos=self._emisor())

    def test_anonimo_no_puede_administrar(self):
        self.assertFalse(puede_administrar_emisores(AnonymousUser()))
        self.assertFalse(puede_administrar_configuracion(AnonymousUser()))
        self.assertFalse(puede_administrar_emisores(None))
