from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso


class PermisoAdministrarFoliosFormularioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.operador = User.objects.create_user("admin-permisos-folios")
        cls.usuario = User.objects.create_user("responsable-folios")
        cls.mod_sistema = ModuloSistema.objects.create(
            clave="SISTEMA", nombre="Sistema", orden=1
        )
        cls.mod_ventas = ModuloSistema.objects.create(
            clave="VENTAS", nombre="Ventas", orden=2
        )
        cls.mod_almacen = ModuloSistema.objects.create(
            clave="ALMACEN", nombre="Almacen", orden=3
        )
        cls.rol_admin = RolSistema.objects.create(
            clave="ADMIN_PERMISOS_FOLIOS",
            nombre="Administrador de permisos de folios",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_ventas = RolSistema.objects.create(
            clave="RESPONSABLE_FOLIOS",
            nombre="Responsable de folios",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        perfil_admin = PerfilUsuarioSistema.objects.create(
            usuario=cls.operador, rol=cls.rol_admin, activo=True
        )
        cls.perfil = PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario, activo=True
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil_admin,
            modulo=cls.mod_sistema,
            puede_ver=True,
            puede_autorizar=True,
        )
        cls.perm_ventas = PermisoRolModulo.objects.create(
            rol=cls.rol_ventas, modulo=cls.mod_ventas, puede_ver=True
        )
        cls.perm_almacen = PermisoRolModulo.objects.create(
            rol=cls.rol_ventas, modulo=cls.mod_almacen, puede_ver=True
        )

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(username="sec03-admin-pruebas"))
        self.url = reverse("sistema:rol_permisos_update", args=[self.rol_ventas.pk])

    @staticmethod
    def fila(html, clave):
        posicion = html.index(f"<small>{clave}</small>")
        inicio = html.rfind("<tr>", 0, posicion)
        fin = html.index("</tr>", posicion)
        return html[inicio:fin]

    def test_casilla_solo_aparece_en_ventas(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn(
            f'name="permiso_{self.perm_ventas.pk}_administrar_folios"',
            self.fila(html, "VENTAS"),
        )
        self.assertNotIn("_administrar_folios", self.fila(html, "ALMACEN"))

    def test_persistencia_y_rechazo_de_modulo_incorrecto(self):
        response = self.client.post(self.url, {
            f"permiso_{self.perm_ventas.pk}_ver": "on",
            f"permiso_{self.perm_ventas.pk}_administrar_folios": "on",
            f"permiso_{self.perm_almacen.pk}_ver": "on",
            f"permiso_{self.perm_almacen.pk}_administrar_folios": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.perm_ventas.refresh_from_db()
        self.perm_almacen.refresh_from_db()
        self.assertTrue(self.perm_ventas.puede_administrar_folios)
        self.assertFalse(self.perm_almacen.puede_administrar_folios)

    def test_rol_adicional_e_individual_resuelven_permiso(self):
        self.perfil.roles_adicionales.add(self.rol_ventas)
        self.perm_ventas.puede_administrar_folios = True
        self.perm_ventas.save(update_fields=["puede_administrar_folios"])
        self.assertTrue(
            usuario_tiene_permiso(self.usuario, "VENTAS", "administrar_folios")
        )

        self.perfil.roles_adicionales.clear()
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil,
            modulo=self.mod_ventas,
            puede_ver=True,
            puede_administrar_folios=True,
        )
        self.assertTrue(
            usuario_tiene_permiso(self.usuario, "VENTAS", "administrar_folios")
        )
