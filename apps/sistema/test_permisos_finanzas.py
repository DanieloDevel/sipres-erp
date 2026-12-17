from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso


class PermisosFinanzasFormularioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuarios = get_user_model()
        cls.operador = usuarios.objects.create_user("admin-permisos-finanzas")
        cls.mod_sistema = ModuloSistema.objects.create(clave="SISTEMA", nombre="Sistema", orden=1)
        cls.mod_finanzas = ModuloSistema.objects.create(clave="FINANZAS", nombre="Finanzas", orden=2)
        cls.mod_ventas = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas", orden=3)
        rol_admin = RolSistema.objects.create(
            clave="ADMIN_PERMISOS_FINANZAS", nombre="Administrador de permisos",
            area=RolSistema.AreaSistema.DIRECCION, jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol = RolSistema.objects.create(
            clave="DIRECCION_REPRESENTANTE_LEGAL", nombre="Representante Legal",
            area=RolSistema.AreaSistema.DIRECCION, jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        perfil_admin = PerfilUsuarioSistema.objects.create(usuario=cls.operador, rol=rol_admin, activo=True)
        PermisoUsuarioModulo.objects.create(perfil=perfil_admin, modulo=cls.mod_sistema,
                                            puede_ver=True, puede_autorizar=True)
        cls.perm_finanzas = PermisoRolModulo.objects.create(rol=cls.rol, modulo=cls.mod_finanzas)
        cls.perm_ventas = PermisoRolModulo.objects.create(rol=cls.rol, modulo=cls.mod_ventas)

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser(username="sec03-admin-pruebas"))
        self.url = reverse("sistema:rol_permisos_update", args=(self.rol.pk,))

    @staticmethod
    def fila(html, clave):
        posicion = html.index(f"<small>{clave}</small>")
        return html[html.rfind("<tr>", 0, posicion):html.index("</tr>", posicion)]

    def test_casillas_fiscales_solo_aparecen_en_finanzas(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("_administrar_emisores", self.fila(html, "FINANZAS"))
        self.assertIn("_administrar_configuracion_fiscal", self.fila(html, "FINANZAS"))
        self.assertIn("_crear_prefactura", self.fila(html, "FINANZAS"))
        self.assertIn("_consultar_todas_prefacturas", self.fila(html, "FINANZAS"))
        self.assertIn("_reasignar_prefactura", self.fila(html, "FINANZAS"))
        self.assertNotIn("_administrar_emisores", self.fila(html, "VENTAS"))
        self.assertNotIn("_crear_prefactura", self.fila(html, "VENTAS"))

    def test_persistencia_restringida_al_modulo_finanzas(self):
        respuesta = self.client.post(self.url, {
            f"permiso_{self.perm_finanzas.pk}_administrar_emisores": "on",
            f"permiso_{self.perm_finanzas.pk}_administrar_configuracion_fiscal": "on",
            f"permiso_{self.perm_finanzas.pk}_crear_prefactura": "on",
            f"permiso_{self.perm_finanzas.pk}_editar_prefactura": "on",
            f"permiso_{self.perm_finanzas.pk}_consultar_todas_prefacturas": "on",
            f"permiso_{self.perm_finanzas.pk}_reasignar_prefactura": "on",
            f"permiso_{self.perm_finanzas.pk}_confirmar_envio_prefactura": "on",
            f"permiso_{self.perm_finanzas.pk}_registrar_aceptacion_prefactura": "on",
            f"permiso_{self.perm_ventas.pk}_administrar_emisores": "on",
            f"permiso_{self.perm_ventas.pk}_crear_prefactura": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.perm_finanzas.refresh_from_db(); self.perm_ventas.refresh_from_db()
        self.assertTrue(self.perm_finanzas.puede_ver)
        representante = get_user_model().objects.create_user("representante-prueba")
        PerfilUsuarioSistema.objects.create(
            usuario=representante,
            rol=self.rol,
            activo=True,
        )
        self.assertTrue(usuario_tiene_permiso(
            representante,
            "FINANZAS", "administrar_emisores",
        ))
        self.assertTrue(usuario_tiene_permiso(
            representante,
            "FINANZAS", "crear_prefactura",
        ))
        self.assertFalse(self.perm_ventas.puede_administrar_emisores)
        self.assertTrue(self.perm_finanzas.puede_crear_prefactura)
        self.assertTrue(self.perm_finanzas.puede_editar_prefactura)
        self.assertTrue(self.perm_finanzas.puede_consultar_todas_prefacturas)
        self.assertTrue(self.perm_finanzas.puede_reasignar_prefactura)
        self.assertTrue(self.perm_finanzas.puede_confirmar_envio_prefactura)
        self.assertTrue(self.perm_finanzas.puede_registrar_aceptacion_prefactura)
        self.assertFalse(self.perm_ventas.puede_crear_prefactura)

    def test_permiso_individual_persiste_solo_en_finanzas(self):
        objetivo = get_user_model().objects.create_user("facturador-individual-prueba")
        perfil = PerfilUsuarioSistema.objects.create(
            usuario=objetivo,
            rol=self.rol,
            activo=True,
        )
        url = reverse("sistema:usuario_permisos_update", args=(objetivo.pk,))
        self.client.get(url)
        permiso_finanzas = PermisoUsuarioModulo.objects.get(
            perfil=perfil,
            modulo=self.mod_finanzas,
        )
        permiso_ventas = PermisoUsuarioModulo.objects.get(
            perfil=perfil,
            modulo=self.mod_ventas,
        )

        respuesta = self.client.post(
            url,
            {
                f"permiso_{permiso_finanzas.pk}_crear_prefactura": "on",
                f"permiso_{permiso_ventas.pk}_crear_prefactura": "on",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        permiso_finanzas.refresh_from_db()
        permiso_ventas.refresh_from_db()
        self.assertTrue(permiso_finanzas.puede_ver)
        self.assertTrue(permiso_finanzas.puede_crear_prefactura)
        self.assertTrue(
            usuario_tiene_permiso(objetivo, "FINANZAS", "crear_prefactura")
        )
        self.assertFalse(permiso_ventas.puede_crear_prefactura)
