import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from apps.almacen.models import ParticipacionServicioAlmacen
from apps.almacen.services.disponibilidad_personal import estado_disponibilidad_trabajador
from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.recursos_humanos.services.instaladores_service import (
    responsables_tecnicos_servicio_activos,
)
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
)


class TransferenciaInstaladoresPilotoTests(TestCase):
    def setUp(self):
        self.modulo, _ = ModuloSistema.objects.get_or_create(
            clave="CENTRO_REPORTES",
            defaults={"nombre": "Centro de reportes", "activo": True},
        )
        self.empresa = Empresa.objects.create(
            nombre_comercial="GDS Prueba", razon_social="GDS Prueba SA"
        )
        self.area_tecnica = Area.objects.create(
            nombre="Técnicos", area_sistema="TECNICOS"
        )
        self.area_otra = Area.objects.create(
            nombre="Proyectos piloto", area_sistema="PROYECTOS"
        )
        self.operativo = Puesto.objects.create(
            nombre="Operativo de área", jerarquia_sistema="OPERATIVO_AREA"
        )
        self.jefe = Puesto.objects.create(
            nombre="Jefe piloto", jerarquia_sistema="JEFE_AREA"
        )
        self.instalador_inactivo = Trabajador.objects.create(
            nombre="Alejandro", apellido_paterno="Prueba", sexo=Trabajador.Sexo.OTRO,
            curp="PRUEBA000000000001", rfc="PRUEBA0000001",
            empresa=self.empresa, area=self.area_tecnica, puesto=self.operativo,
            salario_real_diario=Decimal("100"), activo=False,
            estado_laboral=Trabajador.EstadoLaboral.BAJA,
            fecha_baja="2026-01-01",
        )
        self.tecnico_permiso = Trabajador.objects.create(
            nombre="Técnico", apellido_paterno="Permiso", sexo=Trabajador.Sexo.OTRO,
            curp="PRUEBA000000000002", rfc="PRUEBA0000002",
            empresa=self.empresa, area=self.area_otra, puesto=self.jefe,
            salario_real_diario=Decimal("100"), activo=True,
        )
        usuario = get_user_model().objects.create_user("tecnico-origen", password="no-se-exporta")
        self.tecnico_permiso.usuario = usuario
        self.tecnico_permiso.save(update_fields=["usuario", "actualizado_en"])
        perfil = PerfilUsuarioSistema.objects.create(
            usuario=usuario, trabajador=self.tecnico_permiso, activo=True
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=self.modulo, puede_ver=True
        )
        self.temporal = tempfile.TemporaryDirectory(prefix="sipres-instaladores-")
        self.archivo = Path(self.temporal.name) / "instaladores.json"

    def tearDown(self):
        self.temporal.cleanup()

    def test_importa_sanitizado_activo_disponible_e_idempotente(self):
        ruta = "apps.recursos_humanos.management.commands.transferir_instaladores_piloto._nombre_base"
        with patch(ruta, return_value="db_sipres"):
            call_command("transferir_instaladores_piloto", exportar=str(self.archivo))

        PermisoUsuarioModulo.objects.filter(perfil__usuario__username="tecnico-origen").delete()
        PerfilUsuarioSistema.objects.filter(usuario__username="tecnico-origen").delete()
        get_user_model().objects.filter(username="tecnico-origen").delete()
        Trabajador.objects.all().delete()
        Area.objects.filter(pk__in=[self.area_tecnica.pk, self.area_otra.pk]).delete()
        Puesto.objects.filter(pk__in=[self.operativo.pk, self.jefe.pk]).delete()
        Empresa.objects.filter(pk=self.empresa.pk).delete()

        with patch(ruta, return_value="sipres_piloto"):
            call_command("transferir_instaladores_piloto", importar=str(self.archivo))
            call_command("transferir_instaladores_piloto", importar=str(self.archivo))

        trabajadores = list(Trabajador.objects.order_by("nombre"))
        self.assertEqual(len(trabajadores), 2)
        self.assertTrue(all(item.activo for item in trabajadores))
        self.assertTrue(all(item.fecha_baja is None for item in trabajadores))
        self.assertTrue(all(item.estado_laboral == Trabajador.EstadoLaboral.ACTIVO for item in trabajadores))
        self.assertTrue(all(item.salario_real_diario == Decimal("0.01") for item in trabajadores))
        # La transferencia histórica no confirma por sí sola la capacidad
        # operativa. GDS debe habilitarla expresamente después de revisar a
        # cada persona.
        self.assertFalse(
            responsables_tecnicos_servicio_activos().exists()
        )
        self.assertEqual(ParticipacionServicioAlmacen.objects.count(), 0)
        self.assertTrue(all(
            estado_disponibilidad_trabajador(item).estado == "DISPONIBLE"
            for item in trabajadores
        ))
        cuenta = get_user_model().objects.get(username=f"piloto.tecnico.{self.tecnico_permiso.pk}")
        self.assertFalse(cuenta.has_usable_password())

    def test_importacion_no_sobrescribe_homonimo_del_piloto(self):
        ruta = "apps.recursos_humanos.management.commands.transferir_instaladores_piloto._nombre_base"
        with patch(ruta, return_value="db_sipres"):
            call_command("transferir_instaladores_piloto", exportar=str(self.archivo))
        # El origen ya contiene este nombre; al no portar el marcador técnico,
        # debe tratarse como colisión y no reutilizarse silenciosamente.
        Trabajador.objects.create(
            nombre=self.instalador_inactivo.nombre,
            apellido_paterno=self.instalador_inactivo.apellido_paterno,
            sexo=Trabajador.Sexo.OTRO,
            curp="PILOTO000000000001", rfc="PILOT00000001",
            empresa=self.empresa, area=self.area_tecnica, puesto=self.operativo,
            salario_real_diario=Decimal("100"), activo=True,
        )
        with patch(ruta, return_value="sipres_piloto"):
            with self.assertRaisesMessage(Exception, "Ya existe en piloto"):
                call_command("transferir_instaladores_piloto", importar=str(self.archivo))
