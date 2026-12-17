from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo,
    PermisoUsuarioModulo, RolSistema,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso


class PermisoRegistrarPagoFormularioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.operador = User.objects.create_user("admin-permisos-pago", password="test")
        cls.usuario = User.objects.create_user("representante-pago", password="test")
        cls.mod_sistema = ModuloSistema.objects.create(clave="SISTEMA", nombre="Sistema", orden=1)
        cls.mod_direccion = ModuloSistema.objects.create(clave="DIRECCION", nombre="Dirección", orden=2)
        cls.mod_almacen = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén", orden=3)
        cls.rol_admin = RolSistema.objects.create(
            clave="ADMIN_PERMISOS_PAGO", nombre="Administrador de permisos",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_representante = RolSistema.objects.create(
            clave="REPRESENTANTE_LEGAL_PAGO", nombre="Representante Legal",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        perfil_admin = PerfilUsuarioSistema.objects.create(usuario=cls.operador, rol=cls.rol_admin, activo=True)
        cls.perfil = PerfilUsuarioSistema.objects.create(usuario=cls.usuario, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=perfil_admin, modulo=cls.mod_sistema,
            puede_ver=True, puede_autorizar=True,
        )
        cls.perm_direccion = PermisoRolModulo.objects.create(
            rol=cls.rol_representante, modulo=cls.mod_direccion, puede_ver=True,
        )
        cls.perm_almacen = PermisoRolModulo.objects.create(
            rol=cls.rol_representante, modulo=cls.mod_almacen, puede_ver=True,
        )

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(username="sec03-admin-pruebas"))
        self.url = reverse("sistema:rol_permisos_update", args=[self.rol_representante.pk])

    @staticmethod
    def fila(html, clave):
        posicion = html.index(f"<small>{clave}</small>")
        inicio = html.rfind("<tr>", 0, posicion)
        fin = html.index("</tr>", posicion)
        return html[inicio:fin]

    def test_casilla_registrar_pago_solo_aparece_en_direccion(self):
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        self.assertIn(
            f'name="permiso_{self.perm_direccion.pk}_registrar_pago"',
            self.fila(html, "DIRECCION"),
        )
        self.assertNotIn("_registrar_pago", self.fila(html, "ALMACEN"))

    def test_guardar_y_reabrir_conserva_registrar_pago(self):
        respuesta = self.client.post(self.url, {
            f"permiso_{self.perm_direccion.pk}_ver": "on",
            f"permiso_{self.perm_direccion.pk}_registrar_pago": "on",
            f"permiso_{self.perm_almacen.pk}_ver": "on",
            # Manipular el nombre equivalente de Almacén no debe concederlo.
            f"permiso_{self.perm_almacen.pk}_registrar_pago": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.perm_direccion.refresh_from_db()
        self.perm_almacen.refresh_from_db()
        self.assertTrue(self.perm_direccion.puede_registrar_pago)
        self.assertFalse(self.perm_almacen.puede_registrar_pago)
        fila = self.fila(self.client.get(self.url).content.decode(), "DIRECCION")
        self.assertIn(
            f'name="permiso_{self.perm_direccion.pk}_registrar_pago" class="form-check-input" checked',
            fila,
        )

    def test_rol_principal_adicional_e_individual_resuelven_facultad(self):
        self.perfil.roles_adicionales.add(self.rol_representante)
        self.perm_direccion.puede_registrar_pago = True
        self.perm_direccion.save(update_fields=["puede_registrar_pago"])
        self.assertTrue(usuario_tiene_permiso(self.usuario, "DIRECCION", "registrar_pago"))
        self.assertFalse(usuario_tiene_permiso(self.usuario, "DIRECCION", "autorizar"))

        self.perfil.roles_adicionales.clear()
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil, modulo=self.mod_direccion,
            puede_ver=True, puede_registrar_pago=True,
        )
        self.assertTrue(usuario_tiene_permiso(self.usuario, "DIRECCION", "registrar_pago"))

    def test_permiso_individual_se_administra_solo_en_fila_direccion(self):
        url = reverse("sistema:usuario_permisos_update", args=[self.usuario.pk])
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        permiso_direccion = PermisoUsuarioModulo.objects.get(
            perfil=self.perfil, modulo=self.mod_direccion
        )
        permiso_almacen = PermisoUsuarioModulo.objects.get(
            perfil=self.perfil, modulo=self.mod_almacen
        )
        html = respuesta.content.decode()
        self.assertIn(
            f'name="permiso_{permiso_direccion.pk}_registrar_pago"', html
        )
        self.assertNotIn(
            f'name="permiso_{permiso_almacen.pk}_registrar_pago"', html
        )

        guardado = self.client.post(url, {
            f"permiso_{permiso_direccion.pk}_registrar_pago": "on",
            f"permiso_{permiso_almacen.pk}_registrar_pago": "on",
        })
        self.assertEqual(guardado.status_code, 302)
        permiso_direccion.refresh_from_db()
        permiso_almacen.refresh_from_db()
        self.assertTrue(permiso_direccion.puede_registrar_pago)
        self.assertTrue(permiso_direccion.puede_ver)
        self.assertFalse(permiso_almacen.puede_registrar_pago)

    def test_permiso_individual_muestra_herencia_de_rol_sin_duplicarla(self):
        self.perfil.rol = self.rol_representante
        self.perfil.save(update_fields=["rol"])
        self.perm_direccion.puede_registrar_pago = True
        self.perm_direccion.save(update_fields=["puede_registrar_pago"])
        url = reverse("sistema:usuario_permisos_update", args=[self.usuario.pk])
        respuesta = self.client.get(url)
        permiso = PermisoUsuarioModulo.objects.get(
            perfil=self.perfil, modulo=self.mod_direccion
        )
        self.assertContains(
            respuesta,
            f'name="permiso_{permiso.pk}_registrar_pago"',
        )
        fila = respuesta.content.decode()
        posicion = fila.index(f'name="permiso_{permiso.pk}_registrar_pago"')
        control = fila[posicion:posicion + 400]
        self.assertIn("checked", control)
        self.assertIn("disabled", control)
