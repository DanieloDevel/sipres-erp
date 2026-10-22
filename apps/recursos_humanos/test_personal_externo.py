from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.direccion.models import Empresa
from apps.recursos_humanos.forms import PersonalExternoForm
from apps.recursos_humanos.models import Area, PersonalExterno, Puesto, Trabajador
from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema,
)


class PersonalExternoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("rh-ext-admin", "", "prueba")
        cls.cuenta = get_user_model().objects.create_user("cuenta-externa", password="prueba")
        cls.empresa = Empresa.objects.create(nombre_comercial="Empresa prueba", razon_social="Empresa prueba")
        cls.area = Area.objects.create(nombre="Área externa")
        cls.puesto = Puesto.objects.create(nombre="Auxiliar de área")
        cls.modulo_direccion = ModuloSistema.objects.create(clave="DIRECCION", nombre="Dirección")
        cls.rol_direccion = RolSistema.objects.create(
            clave="DIRECCION_GERENCIA_PRUEBA", nombre="Gerencia prueba",
            area="DIRECCION", jerarquia="JEFE_AREA",
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_direccion, modulo=cls.modulo_direccion, puede_ver=True,
        )
        cls.directivo = get_user_model().objects.create_user(
            "directivo-supervisor", first_name="Nombre", last_name="Directivo", password="prueba",
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.directivo, rol=cls.rol_direccion,
            empresa=cls.empresa, area=cls.area, activo=True,
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def datos(self, **cambios):
        datos = {
            "nombre": "Persona", "apellido_paterno": "Externa", "apellido_materno": "",
            "correo": "", "telefono": "", "curp": "", "rfc": "",
            "modalidad": "Asesoría externa especializada",
            "empresa": self.empresa.pk, "area": self.area.pk, "usuario": self.cuenta.pk,
            "puesto": self.puesto.pk,
            "institucion_educativa": "", "carrera": "", "supervisor_interno": "",
            "fecha_inicio": "2026-10-19", "fecha_termino": "",
            "estado": PersonalExterno.Estado.ACTIVO, "observaciones": "",
        }
        datos.update(cambios)
        return datos

    def test_alta_consulta_edicion_y_finalizacion_sin_campos_laborales(self):
        respuesta = self.client.post(reverse("recursos_humanos:personal_externo_create"), self.datos())
        self.assertEqual(respuesta.status_code, 302)
        persona = PersonalExterno.objects.get()
        self.assertEqual(persona.usuario, self.cuenta)
        self.assertFalse(hasattr(persona, "salario_real_diario"))
        detalle = self.client.get(reverse("recursos_humanos:personal_externo_detail", args=[persona.pk]))
        self.assertContains(detalle, "no habilita nómina")
        respuesta = self.client.post(reverse("recursos_humanos:personal_externo_update", args=[persona.pk]), self.datos(estado=PersonalExterno.Estado.FINALIZADO, fecha_termino="2026-12-19"))
        self.assertEqual(respuesta.status_code, 302)
        persona.refresh_from_db()
        self.assertEqual(persona.estado, PersonalExterno.Estado.FINALIZADO)

    def test_una_cuenta_no_puede_ser_trabajador_y_externo(self):
        Trabajador.objects.create(nombre="Laboral", apellido_paterno="Prueba", sexo=Trabajador.Sexo.FEMENINO, area=self.area, puesto=self.puesto, usuario=self.cuenta)
        persona = PersonalExterno(empresa=self.empresa, area=self.area, puesto=self.puesto, usuario=self.cuenta, nombre="Externa", apellido_paterno="Prueba", modalidad="Otro externo", fecha_inicio=date.today())
        with self.assertRaises(ValidationError):
            persona.full_clean()

    def test_usuario_sin_permiso_no_consulta(self):
        self.client.force_login(self.cuenta)
        self.assertEqual(self.client.get(reverse("recursos_humanos:personal_externo")).status_code, 403)

    def test_modalidad_libre_normaliza_espacios_y_apellido_puede_quedar_pendiente(self):
        respuesta = self.client.post(
            reverse("recursos_humanos:personal_externo_create"),
            self.datos(apellido_paterno="", modalidad="  Residencia   profesional  "),
        )
        self.assertEqual(respuesta.status_code, 302)
        persona = PersonalExterno.objects.get()
        self.assertEqual(persona.modalidad, "Residencia profesional")
        self.assertEqual(persona.apellido_paterno, "")
        self.assertEqual(persona.estado_expediente, PersonalExterno.EstadoExpediente.PENDIENTE)
        self.assertIn("apellido_paterno", persona.informacion_pendiente["campos"])

    def test_expediente_se_completa_al_confirmar_datos_opcionales(self):
        persona = PersonalExterno.objects.create(
            empresa=self.empresa, area=self.area, puesto=self.puesto,
            nombre="Persona", apellido_paterno="Confirmada", correo="externa@example.com",
            telefono="0000000000", curp="AAAA000101HDFBBB01", rfc="AAAA000101AAA",
            modalidad="Asesoría externa", fecha_inicio=date.today(),
        )
        self.assertEqual(persona.estado_expediente, PersonalExterno.EstadoExpediente.COMPLETO)
        self.assertEqual(persona.informacion_pendiente, {"campos": []})

    def test_directivo_sin_trabajador_puede_supervisar_y_muestra_nombre(self):
        respuesta = self.client.post(
            reverse("recursos_humanos:personal_externo_create"),
            self.datos(supervisor_interno=self.directivo.pk),
        )
        self.assertEqual(respuesta.status_code, 302)
        persona = PersonalExterno.objects.get()
        self.assertEqual(persona.supervisor_interno, self.directivo)
        self.assertEqual(persona.supervisor_nombre, "Nombre Directivo")
        detalle = self.client.get(reverse("recursos_humanos:personal_externo_detail", args=[persona.pk]))
        self.assertContains(detalle, "Nombre Directivo")

    def test_supervisor_trabajador_con_cuenta_conserva_compatibilidad(self):
        trabajador = Trabajador.objects.create(
            nombre="Supervisor", apellido_paterno="Laboral",
            sexo=Trabajador.Sexo.FEMENINO, empresa=self.empresa,
            area=self.area, puesto=self.puesto, usuario=self.directivo,
        )
        perfil = self.directivo.perfil_sistema
        perfil.trabajador = trabajador
        perfil.save(update_fields=["trabajador", "actualizado_en"])
        persona = PersonalExterno.objects.create(
            empresa=self.empresa, area=self.area, puesto=self.puesto,
            nombre="Externa", modalidad="Residencia profesional",
            fecha_inicio=date.today(), supervisor_interno=self.directivo,
        )
        self.assertEqual(persona.supervisor_nombre, "Nombre Directivo")

    def test_rechaza_supervisor_inactivo_no_autorizado_o_de_otra_empresa(self):
        inactivo = get_user_model().objects.create_user("supervisor-inactivo", is_active=False)
        PerfilUsuarioSistema.objects.create(
            usuario=inactivo, rol=self.rol_direccion, empresa=self.empresa,
            area=self.area, activo=True,
        )
        form = PersonalExternoForm(data=self.datos(supervisor_interno=inactivo.pk))
        self.assertFalse(form.is_valid())

        sin_permiso = get_user_model().objects.create_user("supervisor-sin-permiso", password="prueba")
        perfil_sin_permiso = PerfilUsuarioSistema.objects.create(
            usuario=sin_permiso, empresa=self.empresa, area=self.area, activo=True,
        )
        self.assertTrue(perfil_sin_permiso.activo)
        form = PersonalExternoForm(data=self.datos(supervisor_interno=sin_permiso.pk))
        self.assertFalse(form.is_valid())

        otra_empresa = Empresa.objects.create(nombre_comercial="Otra", razon_social="Otra")
        otro = get_user_model().objects.create_user("supervisor-otra", password="prueba")
        PerfilUsuarioSistema.objects.create(
            usuario=otro, rol=self.rol_direccion, empresa=otra_empresa,
            area=self.area, activo=True,
        )
        persona = PersonalExterno(
            empresa=self.empresa, area=self.area, puesto=self.puesto,
            nombre="Externa", modalidad="Residencia", fecha_inicio=date.today(),
            supervisor_interno=otro,
        )
        with self.assertRaises(ValidationError):
            persona.full_clean()

    def test_asociacion_legacy_sin_cuenta_se_conserva_visible(self):
        trabajador = Trabajador.objects.create(
            nombre="Histórico", apellido_paterno="Supervisor",
            sexo=Trabajador.Sexo.FEMENINO, empresa=self.empresa,
            area=self.area, puesto=self.puesto,
        )
        persona = PersonalExterno.objects.create(
            empresa=self.empresa, area=self.area, puesto=self.puesto,
            nombre="Externa", modalidad="Residencia", fecha_inicio=date.today(),
            supervisor_trabajador_legacy=trabajador,
        )
        self.assertEqual(persona.supervisor_nombre, trabajador.nombre_completo)
