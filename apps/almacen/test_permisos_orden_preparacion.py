"""Separación entre consulta y operación de la orden de preparación."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)


class PermisosOrdenPreparacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        almacen = ModuloSistema.objects.get_or_create(
            clave="ALMACEN", defaults={"nombre": "Almacén"}
        )[0]
        direccion = ModuloSistema.objects.get_or_create(
            clave="DIRECCION", defaults={"nombre": "Dirección"}
        )[0]
        rol_direccion = RolSistema.objects.create(
            clave="TEST_ORDEN_DIRECCION",
            nombre="Dirección consulta",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        rol_almacen = RolSistema.objects.create(
            clave="TEST_ORDEN_ALMACEN",
            nombre="Almacén operativo",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol_direccion, modulo=direccion, puede_ver=True
        )
        PermisoRolModulo.objects.create(
            rol=rol_direccion, modulo=almacen, puede_ver=True
        )
        PermisoRolModulo.objects.create(
            rol=rol_almacen,
            modulo=almacen,
            puede_ver=True,
            puede_preparar_material=True,
        )
        User = get_user_model()
        cls.usuario_direccion = User.objects.create_user(username="direccion_consulta")
        cls.usuario_almacen = User.objects.create_user(username="almacen_prepara")
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_direccion, rol=rol_direccion
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_almacen, rol=rol_almacen
        )

    def test_direccion_no_accede_a_orden_operativa_ni_puede_iniciar(self):
        self.client.force_login(self.usuario_direccion)
        consulta = self.client.get(
            reverse("almacen:orden_preparacion_servicio", args=[999999])
        )
        inicio = self.client.post(
            reverse("almacen:iniciar_preparacion_servicio", args=[999999])
        )
        self.assertEqual(consulta.status_code, 403)
        self.assertEqual(inicio.status_code, 403)

    def test_almacen_operativo_supera_control_de_permiso(self):
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.post(
            reverse("almacen:iniciar_preparacion_servicio", args=[999999])
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_get_nunca_inicia_preparacion(self):
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(
            reverse("almacen:iniciar_preparacion_servicio", args=[999999])
        )
        self.assertEqual(respuesta.status_code, 405)

    def test_rol_adicional_operativo_conserva_capacidad(self):
        self.usuario_direccion.perfil_sistema.roles_adicionales.add(
            self.usuario_almacen.perfil_sistema.rol
        )
        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.post(
            reverse("almacen:iniciar_preparacion_servicio", args=[999999])
        )
        self.assertEqual(respuesta.status_code, 404)
