"""SEC-07C-03: frontera de autoridad administrativa en altas y ediciones RRHH."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.recursos_humanos import test_seguridad_sec07c01 as anterior
from apps.recursos_humanos.models import Trabajador
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, PermisoUsuarioModulo


class SeguridadAutoridadAdministrativaSEC07C03Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        anterior.SeguridadAutoridadPropiaSEC07C01Tests.setUpTestData.__func__(cls)
        cls.sistema = ModuloSistema.objects.create(clave="SISTEMA", nombre="Sistema prueba")
        PermisoRolModulo.objects.create(rol=cls.rol_dir, modulo=cls.sistema, puede_ver=True, puede_editar=True)
        PermisoRolModulo.objects.filter(rol=cls.rol, modulo__clave="RRHH").update(puede_crear=True)
        cls.superusuario = get_user_model().objects.create_superuser("sec07c03-admin", password="Temporal#7894Az")

    datos = anterior.SeguridadAutoridadPropiaSEC07C01Tests.datos
    editar = anterior.SeguridadAutoridadPropiaSEC07C01Tests.editar

    def alta(self, **cambios):
        self.client.force_login(self.editor)
        datos = self.datos(self.trab_otro, nombre="Nueva", apellido_paterno="Persona", curp="TEST000101HVZXXX03", rfc="TEST000101AB3")
        datos.update(cambios)
        return self.client.post(reverse("recursos_humanos:trabajador_create"), datos)

    def test_alta_no_concede_autoridad_administrativa(self):
        respuesta = self.alta(area=self.area_dir.pk, puesto=self.jefe.pk)
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Trabajador.objects.filter(curp="TEST000101HVZXXX03").exists())

    def test_alta_ordinaria_conservada(self):
        respuesta = self.alta()
        self.assertTemplateUsed(respuesta, "recursos_humanos/trabajadores/credenciales.html")
        trabajador = Trabajador.objects.get(curp="TEST000101HVZXXX03")
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=trabajador.usuario).rol_id, self.rol.pk)

    def test_edicion_no_concede_autoridad_administrativa(self):
        self.assertEqual(self.editar(self.trab_otro, area=self.area_dir.pk, puesto=self.jefe.pk).status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.area_id, self.area.pk)
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=self.otro).rol_id, self.rol.pk)

    def test_staff_no_admite_cambio_de_correo(self):
        get_user_model().objects.filter(pk=self.otro.pk).update(is_staff=True)
        self.assertEqual(self.editar(self.trab_otro, correo="ajeno@example.com").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertFalse(self.trab_otro.correo)

    def test_rol_adicional_administrativo_protege_correo(self):
        perfil = PerfilUsuarioSistema.objects.get(usuario=self.otro)
        perfil.roles_adicionales.add(self.rol_dir)
        self.assertEqual(self.editar(self.trab_otro, correo="ajeno@example.com").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertFalse(self.trab_otro.correo)

    def test_concesion_individual_protege_correo(self):
        perfil = PerfilUsuarioSistema.objects.get(usuario=self.otro)
        PermisoUsuarioModulo.objects.create(perfil=perfil, modulo=self.sistema, puede_editar=True)
        self.assertEqual(self.editar(self.trab_otro, correo="ajeno@example.com").status_code, 403)
        self.trab_otro.refresh_from_db()
        self.assertFalse(self.trab_otro.correo)

    def test_dato_laboral_ordinario_en_staff_permitido(self):
        get_user_model().objects.filter(pk=self.otro.pk).update(is_staff=True)
        self.assertEqual(self.editar(self.trab_otro, telefono="2280000000").status_code, 302)
        self.trab_otro.refresh_from_db()
        self.assertEqual(self.trab_otro.telefono, "2280000000")

    def test_superusuario_autorizado_puede_asignar_rol(self):
        self.client.force_login(self.superusuario)
        respuesta = self.client.post(reverse("recursos_humanos:trabajador_update", args=[self.trab_otro.pk]),
            self.datos(self.trab_otro, area=self.area_dir.pk, puesto=self.jefe.pk))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(PerfilUsuarioSistema.objects.get(usuario=self.otro).rol_id, self.rol_dir.pk)
