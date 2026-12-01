"""Piloto RBAC-02B: Proyectos/index, sin acceso a la base de laboratorio.

El decorador legado permanece como control de entrada en ambos modos.
La bandera de prueba no afecta las demás vistas de Proyectos.
"""

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.rbac_sombra import EstadoComparacion


class ProyectosIndexPilotoRBACTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.create(
            clave="PROYECTOS", nombre="Proyectos RBAC piloto", activo=True,
        )
        cls.rol = RolSistema.objects.create(
            nombre="Proyectos piloto",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.usuario_permitido = get_user_model().objects.create_user(
            username="piloto-proyectos-permitido", password="prueba",
        )
        cls.perfil_permitido = PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_permitido, rol=cls.rol,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol, modulo=cls.modulo, puede_ver=True,
        )
        cls.usuario_denegado = get_user_model().objects.create_user(
            username="piloto-proyectos-denegado", password="prueba",
        )
        cls.usuario_individual = get_user_model().objects.create_user(
            username="piloto-proyectos-individual", password="prueba",
        )
        cls.rol_sin_permiso = RolSistema.objects.create(
            nombre="Rol sin permiso en Proyectos",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.perfil_individual = PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_individual, rol=cls.rol_sin_permiso,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.perfil_individual, modulo=cls.modulo, puede_ver=True,
        )
        cls.superusuario = get_user_model().objects.create_superuser(
            username="piloto-proyectos-superusuario",
            email="rbac-piloto@example.test",
            password="prueba",
        )

    def get_dashboard(self):
        return self.client.get(reverse("proyectos:index"))

    def test_bandera_ausente_no_ejecuta_motor_nuevo(self):
        self.client.force_login(self.usuario_permitido)
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion"
        ) as comparar:
            response = self.get_dashboard()
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "proyectos/index.html")
        comparar.assert_not_called()

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=False)
    def test_bandera_false_conserva_decorador_heredado(self):
        self.client.force_login(self.usuario_permitido)
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion"
        ) as comparar:
            self.assertEqual(self.get_dashboard().status_code, 200)
        comparar.assert_not_called()

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_permitido_por_rol_equivalente_muestra_dashboard(self):
        self.client.force_login(self.usuario_permitido)
        response = self.get_dashboard()
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "proyectos/index.html")

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_concesion_individual_equivalente(self):
        self.client.force_login(self.usuario_individual)
        self.assertEqual(self.get_dashboard().status_code, 200)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_anonimo_sigue_redirigiendo_a_login(self):
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion"
        ) as comparar:
            response = self.get_dashboard()
        self.assertEqual(response.status_code, 302)
        comparar.assert_not_called()

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_sin_permiso_heredado_sigue_denegado(self):
        self.client.force_login(self.usuario_denegado)
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion"
        ) as comparar:
            response = self.get_dashboard()
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "sistema/acceso_denegado.html")
        comparar.assert_not_called()

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_perfil_inactivo_sigue_denegado(self):
        self.perfil_permitido.activo = False
        self.perfil_permitido.save(update_fields=["activo"])
        self.client.force_login(self.usuario_permitido)
        self.assertEqual(self.get_dashboard().status_code, 403)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_superusuario_sin_perfil_con_modulo_activo(self):
        self.client.force_login(self.superusuario)
        self.assertEqual(self.get_dashboard().status_code, 200)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=False)
    def test_superusuario_modulo_inactivo_conserva_bypass_heredado(self):
        self.modulo.activo = False
        self.modulo.save(update_fields=["activo"])
        self.client.force_login(self.superusuario)
        self.assertEqual(self.get_dashboard().status_code, 200)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_superusuario_modulo_inactivo_no_pasa_por_discrepancia(self):
        self.modulo.activo = False
        self.modulo.save(update_fields=["activo"])
        self.client.force_login(self.superusuario)
        with self.assertLogs("apps.proyectos.views", level="WARNING") as logs:
            response = self.get_dashboard()
        self.assertEqual(response.status_code, 403)
        self.assertTrue(any("comparación" in line for line in logs.output))

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_modulo_inactivo_usuario_ordinario_no_pasa_heredado(self):
        self.modulo.activo = False
        self.modulo.save(update_fields=["activo"])
        self.client.force_login(self.usuario_permitido)
        self.assertEqual(self.get_dashboard().status_code, 403)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_comparacion_no_equivalente_deniega_sin_escalar(self):
        self.client.force_login(self.usuario_permitido)
        falsa = SimpleNamespace(
            estado=EstadoComparacion.REGRESION_POTENCIAL,
            motivo="COMPARACION_FICTICIA",
            heredada=SimpleNamespace(completa=True, permitido=True),
            nueva=SimpleNamespace(completa=True, permitido=True),
        )
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion",
            return_value=falsa,
        ) as comparar:
            with self.assertLogs("apps.proyectos.views", level="WARNING"):
                response = self.get_dashboard()
        self.assertEqual(response.status_code, 403)
        comparar.assert_called_once()

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_contexto_incompleto_no_autoriza(self):
        self.client.force_login(self.usuario_permitido)
        pendiente = SimpleNamespace(
            estado=EstadoComparacion.CONTEXTO_INSUFICIENTE,
            motivo="REQUIERE_OBJETO",
            heredada=SimpleNamespace(completa=True, permitido=True),
            nueva=SimpleNamespace(completa=False, permitido=False),
        )
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion",
            return_value=pendiente,
        ):
            with self.assertLogs("apps.proyectos.views", level="WARNING"):
                self.assertEqual(self.get_dashboard().status_code, 403)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_error_del_motor_nuevo_falla_cerrado(self):
        self.client.force_login(self.usuario_permitido)
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion",
            side_effect=RuntimeError("Error de diagnóstico sintético"),
        ):
            with self.assertLogs("apps.proyectos.views", level="ERROR"):
                response = self.get_dashboard()
        self.assertEqual(response.status_code, 403)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_motor_no_materializa_permisos(self):
        self.client.force_login(self.usuario_permitido)
        antes = PermisoUsuarioModulo.objects.count()
        self.assertEqual(self.get_dashboard().status_code, 200)
        self.assertEqual(PermisoUsuarioModulo.objects.count(), antes)

    @override_settings(RBAC_PILOTO_PROYECTOS_INDEX=True)
    def test_la_autorizacion_sigue_solo_en_el_dashboard(self):
        self.client.force_login(self.usuario_permitido)
        with patch(
            "apps.sistema.services.rbac_sombra.comparar_autorizacion"
        ) as comparar:
            # Otra vista mantiene su decorador heredado independiente.
            response = self.client.get(reverse("proyectos:adicionales_servicio"))
        self.assertEqual(response.status_code, 200)
        comparar.assert_not_called()
