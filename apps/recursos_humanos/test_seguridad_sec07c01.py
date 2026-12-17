"""SEC07C-001: RRHH no puede modificar la propia autoridad por adscripción."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.recursos_humanos.services.cuentas_trabajador_service import validar_edicion_propia_trabajador
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema


class SeguridadAutoridadPropiaSEC07C01Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(nombre_comercial="Empresa prueba", razon_social="Empresa prueba")
        cls.area = Area.objects.create(nombre="RH prueba", area_sistema="RRHH")
        cls.area_dir = Area.objects.create(nombre="Direccion prueba", area_sistema="DIRECCION")
        cls.puesto = Puesto.objects.create(nombre="Operativo prueba", jerarquia_sistema="OPERATIVO_AREA")
        cls.jefe = Puesto.objects.create(nombre="Jefatura prueba", jerarquia_sistema="JEFE_AREA")
        cls.rol = RolSistema.objects.create(nombre="RH operativo prueba", area="RRHH", jerarquia="OPERATIVO_AREA")
        cls.rol_jefe = RolSistema.objects.create(nombre="RH jefe prueba", area="RRHH", jerarquia="JEFE_AREA")
        cls.rol_dir = RolSistema.objects.create(nombre="Direccion jefe prueba", area="DIRECCION", jerarquia="JEFE_AREA")
        modulo = ModuloSistema.objects.create(clave="RRHH", nombre="RH")
        PermisoRolModulo.objects.create(rol=cls.rol, modulo=modulo, puede_ver=True, puede_editar=True)
        for i, nombre in enumerate(("editor", "otro"), 1):
            usuario = get_user_model().objects.create_user(username="sec07c01-"+nombre)
            trabajador = Trabajador.objects.create(nombre="Persona", apellido_paterno=nombre, sexo=Trabajador.Sexo.OTRO,
                curp=f"TEST000101HVZXXX0{i}", rfc=f"TEST000101AB{i}", salario_real_diario="315.04", empresa=cls.empresa,
                area=cls.area, puesto=cls.puesto, usuario=usuario, activo=True)
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=cls.rol, trabajador=trabajador)
            setattr(cls,nombre,usuario)
            setattr(cls,"trab_"+nombre,trabajador)

    def datos(self, trabajador, **cambios):
        datos = dict(nombre=trabajador.nombre, apellido_paterno=trabajador.apellido_paterno, nacionalidad="Mexicana",
            sexo=trabajador.sexo, curp=trabajador.curp, rfc=trabajador.rfc, salario_real_diario="315.04",
            estado_cartilla_militar=Trabajador.EstadoCartilla.NO_APLICA, empresa=trabajador.empresa_id, area=trabajador.area_id,
            puesto=trabajador.puesto_id, fecha_ingreso=trabajador.fecha_ingreso.strftime("%Y-%m-%d"),
            estado_laboral=trabajador.estado_laboral, activo="on")
        datos.update(cambios)
        return datos

    def editar(self, trabajador, **cambios):
        self.client.force_login(self.editor)
        return self.client.post(reverse("recursos_humanos:trabajador_update", args=[trabajador.pk]),self.datos(trabajador,**cambios))

    def test_propio_puesto_denegado(self):
        self.assertEqual(self.editar(self.trab_editor, puesto=self.jefe.pk).status_code,403)
        self.trab_editor.refresh_from_db()
        self.assertEqual(self.trab_editor.puesto_id,self.puesto.pk)
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=self.editor).rol_id,self.rol.pk)

    def test_propia_area_denegada(self):
        self.assertEqual(self.editar(self.trab_editor, area=self.area_dir.pk, puesto=self.jefe.pk).status_code,403)
        self.trab_editor.refresh_from_db()
        self.assertEqual(self.trab_editor.area_id,self.area.pk)

    def test_dato_ordinario_propio_permitido(self):
        respuesta=self.editar(self.trab_editor, telefono="2280000000")
        self.assertEqual(respuesta.status_code,302)
        self.trab_editor.refresh_from_db()
        self.assertEqual(self.trab_editor.telefono,"2280000000")
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=self.editor).rol_id,self.rol.pk)

    def test_tercero_conserva_sincronizacion(self):
        self.assertEqual(self.editar(self.trab_otro, puesto=self.jefe.pk).status_code,302)
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=self.otro).rol_id,self.rol_jefe.pk)

    def test_discrepancia_preexistente_no_sincroniza_propia(self):
        PerfilUsuarioSistema.objects.filter(usuario=self.editor).update(rol=self.rol_jefe)
        with transaction.atomic(), self.assertRaises(PermissionDenied):
            validar_edicion_propia_trabajador(self.editor,self.trab_editor,self.trab_editor)
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=self.editor).rol_id,self.rol_jefe.pk)

    def test_vinculo_solo_perfil_tambien_protegido(self):
        Trabajador.objects.filter(pk=self.trab_editor.pk).update(usuario=None)
        anterior=Trabajador.objects.get(pk=self.trab_editor.pk)
        propuesto=Trabajador.objects.get(pk=anterior.pk)
        propuesto.puesto=self.jefe
        with transaction.atomic(), self.assertRaises(PermissionDenied):
            validar_edicion_propia_trabajador(self.editor,anterior,propuesto)

    def test_propio_estado_denegado(self):
        anterior=Trabajador.objects.get(pk=self.trab_editor.pk)
        propuesto=Trabajador.objects.get(pk=anterior.pk)
        propuesto.activo=False
        with transaction.atomic(), self.assertRaises(PermissionDenied):
            validar_edicion_propia_trabajador(self.editor,anterior,propuesto)
