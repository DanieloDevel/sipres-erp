from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from apps.finanzas.services.permisos_prefacturas import (
    AlcanceConsultaPrefacturas,
    alcance_consulta_prefacturas,
    filtrar_prefacturas_por_alcance,
    puede_confirmar_envio_prefactura,
    puede_crear_prefactura,
    puede_editar_prefactura,
    puede_reasignar_prefactura,
    puede_registrar_aceptacion_prefactura,
)
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
    RolSistema,
)


class PermisosPrefacturasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuarios = get_user_model()
        cls.modulo = ModuloSistema.objects.create(
            clave="FINANZAS", nombre="Finanzas", activo=True
        )
        cls.rol_operativo = RolSistema.objects.create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.VENTAS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            nombre="Facturador de prueba",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.rol_jefatura = RolSistema.objects.create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.VENTAS,
                RolSistema.Jerarquia.JEFE_AREA,
            ),
            nombre="Jefatura de Ventas",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.facturador = usuarios.objects.create_user("facturador-prefacturas")
        cls.jefatura = usuarios.objects.create_user("jefatura-prefacturas")
        cls.solo_consulta = usuarios.objects.create_user("consulta-prefacturas")
        for usuario, rol in (
            (cls.facturador, cls.rol_operativo),
            (cls.jefatura, cls.rol_jefatura),
            (cls.solo_consulta, cls.rol_operativo),
        ):
            perfil = PerfilUsuarioSistema.objects.create(
                usuario=usuario, rol=rol, activo=True
            )
            PermisoUsuarioModulo.objects.create(
                perfil=perfil, modulo=cls.modulo, puede_ver=True
            )

    def permiso(self, usuario):
        return usuario.perfil_sistema.permisos_modulo_usuario.get(modulo=self.modulo)

    def test_ver_finanzas_no_concede_acciones_ni_consulta_global(self):
        self.assertFalse(puede_crear_prefactura(self.solo_consulta))
        self.assertEqual(
            alcance_consulta_prefacturas(self.solo_consulta),
            AlcanceConsultaPrefacturas.PROPIAS,
        )

    def test_usuario_anonimo_no_tiene_alcance_ni_acciones(self):
        anonimo = AnonymousUser()
        self.assertFalse(puede_crear_prefactura(anonimo))
        self.assertEqual(
            alcance_consulta_prefacturas(anonimo),
            AlcanceConsultaPrefacturas.NINGUNO,
        )

    def test_accion_explicita_tambien_exige_acceso_general(self):
        permiso = self.permiso(self.facturador)
        permiso.puede_ver = False
        permiso.puede_crear_prefactura = True
        permiso.save(update_fields=("puede_ver", "puede_crear_prefactura"))
        self.assertFalse(puede_crear_prefactura(self.facturador))

    def test_acciones_operativas_se_resuelven_por_el_rbac_oficial(self):
        permiso = self.permiso(self.facturador)
        permiso.puede_crear_prefactura = True
        permiso.puede_editar_prefactura = True
        permiso.puede_confirmar_envio_prefactura = True
        permiso.puede_registrar_aceptacion_prefactura = True
        permiso.save(
            update_fields=(
                "puede_crear_prefactura",
                "puede_editar_prefactura",
                "puede_confirmar_envio_prefactura",
                "puede_registrar_aceptacion_prefactura",
            )
        )
        self.assertTrue(puede_crear_prefactura(self.facturador))
        self.assertTrue(puede_editar_prefactura(self.facturador))
        self.assertTrue(puede_confirmar_envio_prefactura(self.facturador))
        self.assertTrue(puede_registrar_aceptacion_prefactura(self.facturador))

    def test_consulta_global_exige_permiso_y_rol_institucional_habilitado(self):
        self.assertEqual(
            alcance_consulta_prefacturas(self.jefatura),
            AlcanceConsultaPrefacturas.PROPIAS,
        )
        permiso_operativo = self.permiso(self.facturador)
        permiso_operativo.puede_consultar_todas_prefacturas = True
        permiso_operativo.save(update_fields=("puede_consultar_todas_prefacturas",))
        self.assertEqual(
            alcance_consulta_prefacturas(self.facturador),
            AlcanceConsultaPrefacturas.PROPIAS,
        )

        permiso_jefatura = self.permiso(self.jefatura)
        permiso_jefatura.puede_consultar_todas_prefacturas = True
        permiso_jefatura.save(update_fields=("puede_consultar_todas_prefacturas",))
        self.assertEqual(
            alcance_consulta_prefacturas(self.jefatura),
            AlcanceConsultaPrefacturas.TODAS,
        )

    def test_queryset_de_usuario_ordinario_se_filtra_por_responsable(self):
        queryset = Mock()
        filtrado = Mock()
        queryset.filter.return_value = filtrado
        resultado = filtrar_prefacturas_por_alcance(queryset, self.facturador)
        self.assertIs(resultado, filtrado)
        queryset.filter.assert_called_once_with(responsable_id=self.facturador.pk)

    def test_reasignacion_exige_permiso_y_jefatura_competente(self):
        for usuario in (self.facturador, self.jefatura):
            permiso = self.permiso(usuario)
            permiso.puede_reasignar_prefactura = True
            permiso.save(update_fields=("puede_reasignar_prefactura",))
        self.assertFalse(puede_reasignar_prefactura(self.facturador))
        self.assertFalse(puede_reasignar_prefactura(self.jefatura))
        self.assertTrue(
            puede_reasignar_prefactura(
                self.jefatura, area=RolSistema.AreaSistema.VENTAS
            )
        )
        self.assertFalse(
            puede_reasignar_prefactura(
                self.jefatura, area=RolSistema.AreaSistema.COMPRAS
            )
        )
