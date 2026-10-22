from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.recursos_humanos.services.instaladores_service import (
    claves_roles_tecnicos_instalacion,
    responsables_tecnicos_servicio_activos,
    resolver_tecnico_instalador,
    trabajador_puede_ser_responsable_tecnico,
)
from apps.sistema.models import PerfilUsuarioSistema, RolSistema


class ElegibilidadInstaladoresPorRolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.area = Area.objects.create(nombre="Área laboral de pruebas")
        cls.puesto = Puesto.objects.create(nombre="Puesto laboral de pruebas")

    def crear_rol(self, area, jerarquia, *, activo=True, institucional=True):
        clave = (
            RolSistema.clave_institucional(area, jerarquia)
            if institucional
            else f"ESPECIAL_{area}_{jerarquia}_{RolSistema.objects.count()}"
        )
        rol, _ = RolSistema.objects.get_or_create(
            clave=clave,
            defaults={
                "nombre": f"Rol {clave}",
                "area": area,
                "jerarquia": jerarquia,
                "activo": activo,
            },
        )
        if rol.activo != activo:
            rol.activo = activo
            rol.save(update_fields=["activo", "actualizado_en"])
        return rol

    def crear_trabajador(
        self,
        sufijo,
        *,
        rol=None,
        rol_adicional=None,
        trabajador_activo=True,
        usuario_activo=True,
        perfil_activo=True,
        con_usuario=True,
        indicador=False,
    ):
        trabajador = Trabajador.objects.create(
            nombre="Persona",
            apellido_paterno=f"Prueba{sufijo}",
            sexo=Trabajador.Sexo.OTRO,
            area=self.area,
            puesto=self.puesto,
            estado_laboral=(
                Trabajador.EstadoLaboral.ACTIVO
                if trabajador_activo
                else Trabajador.EstadoLaboral.BAJA
            ),
            activo=trabajador_activo,
            fecha_baja=None if trabajador_activo else "2026-01-01",
            puede_realizar_instalaciones=indicador,
        )
        if not con_usuario:
            return trabajador
        usuario = get_user_model().objects.create_user(
            username=f"tecnico-rol-{sufijo}",
            is_active=usuario_activo,
        )
        trabajador.usuario = usuario
        trabajador.save(update_fields=["usuario", "actualizado_en"])
        perfil = PerfilUsuarioSistema.objects.create(
            usuario=usuario,
            trabajador=trabajador,
            rol=rol,
            activo=perfil_activo,
        )
        if rol_adicional:
            perfil.roles_adicionales.add(rol_adicional)
        return trabajador

    def ids_elegibles(self):
        return set(
            responsables_tecnicos_servicio_activos().values_list("pk", flat=True)
        )

    def test_claves_autorizadas_son_institucionales_tecnicas_exactas(self):
        claves = claves_roles_tecnicos_instalacion()
        self.assertIn("INSTITUCIONAL_TECNICOS_JEFE_AREA", claves)
        self.assertIn("INSTITUCIONAL_TECNICOS_OPERATIVO_AREA", claves)
        self.assertIn("INSTITUCIONAL_SOPORTE_TECNICO_AUXILIAR_AREA", claves)
        self.assertNotIn("ESPECIAL_TECNICOS_JEFE_AREA", claves)

    def test_roles_principales_tecnicos_y_soporte_habilitan(self):
        jefe = self.crear_rol("TECNICOS", "JEFE_AREA")
        operativo = self.crear_rol("TECNICOS", "OPERATIVO_AREA")
        soporte = self.crear_rol("SOPORTE_TECNICO", "AUXILIAR_AREA")
        trabajadores = {
            self.crear_trabajador("jefe", rol=jefe),
            self.crear_trabajador("operativo", rol=operativo),
            self.crear_trabajador("soporte", rol=soporte),
        }
        self.assertEqual(self.ids_elegibles(), {item.pk for item in trabajadores})

    def test_rol_tecnico_adicional_habilita_sin_duplicar(self):
        principal = self.crear_rol("VENTAS", "AUXILIAR_AREA")
        adicional = self.crear_rol("TECNICOS", "OPERATIVO_AREA")
        trabajador = self.crear_trabajador(
            "adicional", rol=principal, rol_adicional=adicional
        )
        consulta = responsables_tecnicos_servicio_activos().filter(pk=trabajador.pk)
        self.assertEqual(consulta.count(), 1)
        self.assertTrue(trabajador_puede_ser_responsable_tecnico(trabajador))

    def test_permiso_o_indicador_sin_rol_tecnico_no_habilitan(self):
        rol_no_tecnico = self.crear_rol("VENTAS", "OPERATIVO_AREA")
        trabajador = self.crear_trabajador(
            "indicador", rol=rol_no_tecnico, indicador=True
        )
        self.assertNotIn(trabajador.pk, self.ids_elegibles())

    def test_rechaza_vinculaciones_y_estados_inactivos(self):
        rol = self.crear_rol("TECNICOS", "AUXILIAR_AREA")
        rol_inactivo = self.crear_rol(
            "SOPORTE_TECNICO", "JEFE_AREA", activo=False
        )
        casos = [
            self.crear_trabajador("sinusuario", rol=rol, con_usuario=False),
            self.crear_trabajador("usuarioinactivo", rol=rol, usuario_activo=False),
            self.crear_trabajador("perfilinactivo", rol=rol, perfil_activo=False),
            self.crear_trabajador("rolinactivo", rol=rol_inactivo),
            self.crear_trabajador("baja", rol=rol, trabajador_activo=False),
        ]
        self.assertTrue({item.pk for item in casos}.isdisjoint(self.ids_elegibles()))

    def test_resolver_site_survey_utiliza_la_misma_regla(self):
        rol = self.crear_rol("TECNICOS", "JEFE_AREA")
        autorizado = self.crear_trabajador("resolver", rol=rol)
        no_autorizado = self.crear_trabajador(
            "resolver-no", rol=self.crear_rol("VENTAS", "JEFE_AREA")
        )
        self.assertEqual(
            resolver_tecnico_instalador(trabajador_id=autorizado.pk), autorizado
        )
        self.assertIsNone(
            resolver_tecnico_instalador(trabajador_id=no_autorizado.pk)
        )

