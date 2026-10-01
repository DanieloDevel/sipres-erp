from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Area, Puesto, Trabajador, PermisoLaboral, AsistenciaDiaria,
    ImportacionAsistencia, SolicitudVacaciones, IncapacidadTrabajador,
)
from .permisos_laborales_views import PermisoLaboralForm
from .services.permisos_laborales_service import registrar_permiso, cambiar_estado_permiso


class PermisoLaboralTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(username="rh-permisos", password="prueba")
        cls.sin_permiso = get_user_model().objects.create_user(username="sin-permiso")
        cls.trabajador = Trabajador.objects.create(
            nombre="ANA", apellido_paterno="PERMISOS", sexo="FEMENINO",
            curp="CURPPERMI00000001A", rfc="RFCPERMI0001",
            area=Area.objects.create(nombre="Área permisos"),
            puesto=Puesto.objects.create(nombre="Puesto permisos"),
            salario_real_diario="500.00", estado_laboral="ACTIVO",
        )
        cls.importacion = ImportacionAsistencia.objects.create(
            archivo="prueba.xlsx", nombre_archivo_original="prueba.xlsx", usuario_importo=cls.usuario)
        cls.inicio = timezone.localdate() + timedelta(days=30)
        cls.fin = cls.inicio + timedelta(days=2)

    def registrar(self, **kwargs):
        datos = dict(trabajador=self.trabajador, fecha_inicio=self.inicio,
                     fecha_fin=self.fin, motivo="Asunto personal")
        datos.update(kwargs)
        return registrar_permiso(PermisoLaboral(**datos), self.usuario)

    def asistencia(self, fecha=None, **kwargs):
        datos = dict(trabajador=self.trabajador, importacion=self.importacion,
                     id_biometrico="1", fecha=fecha or self.inicio, estado="FALTA", observaciones="Original")
        datos.update(kwargs)
        return AsistenciaDiaria.objects.create(**datos)

    def test_permiso_valido_sin_evidencia_y_auditoria(self):
        permiso = self.registrar()
        self.assertEqual(permiso.estado, "PENDIENTE")
        permiso = cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO", "Autorizado por RH")
        self.assertEqual(permiso.estado, "AUTORIZADO")
        self.assertEqual(permiso.movimientos.count(), 2)
        self.assertTrue(all(m.usuario == self.usuario for m in permiso.movimientos.all()))
        self.assertFalse(self.trabajador.solicitudes_vacaciones.exists())

    def test_rechaza_inactivo_y_excluye_del_formulario(self):
        self.trabajador.activo = False
        self.trabajador.estado_laboral = "BAJA"
        self.trabajador.save()
        with self.assertRaisesMessage(ValidationError, "activos"):
            self.registrar()
        self.assertFalse(PermisoLaboralForm().fields["trabajador"].queryset.filter(pk=self.trabajador.pk).exists())

    def test_revalida_trabajador_al_autorizar(self):
        permiso = self.registrar()
        Trabajador.objects.filter(pk=self.trabajador.pk).update(activo=False)
        with self.assertRaisesMessage(ValidationError, "activos"):
            cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO")

    def test_rechaza_rango_invalido(self):
        with self.assertRaises(ValidationError):
            self.registrar(fecha_fin=self.inicio - timedelta(days=1))
        self.assertFalse(PermisoLaboral.objects.exists())

    def test_bloquea_traslape_inclusive_y_cancelado_libera_periodo(self):
        permiso = self.registrar()
        with self.assertRaisesMessage(ValidationError, "otro permiso"):
            self.registrar(fecha_inicio=self.fin)
        cambiar_estado_permiso(permiso.pk, self.usuario, "CANCELADO", "Corrección")
        self.assertNotEqual(self.registrar().pk, permiso.pk)

    def test_bloquea_vacaciones_existentes(self):
        SolicitudVacaciones.objects.create(trabajador=self.trabajador,
            fecha_inicio=self.inicio, fecha_fin=self.fin)
        with self.assertRaisesMessage(ValidationError, "vacaciones"):
            self.registrar()

    def test_bloquea_incapacidad_existente(self):
        IncapacidadTrabajador.objects.create(trabajador=self.trabajador,
            fecha_inicio=self.inicio, fecha_fin=self.fin, registrado_por=self.usuario)
        with self.assertRaisesMessage(ValidationError, "incapacidad"):
            self.registrar()

    def test_bloquea_vacaciones_e_incapacidad_posteriores(self):
        self.registrar()
        for modelo in (SolicitudVacaciones, IncapacidadTrabajador):
            with self.subTest(modelo=modelo), self.assertRaisesMessage(ValidationError, "permiso laboral"):
                modelo(trabajador=self.trabajador, fecha_inicio=self.inicio, fecha_fin=self.fin).save()

    def test_autorizacion_justifica_solo_periodo_y_cancelacion_restaura(self):
        dentro = self.asistencia()
        fuera = self.asistencia(self.inicio - timedelta(days=1))
        fecha_actualizacion_fuera = fuera.actualizado_en
        permiso = self.registrar()
        dentro.refresh_from_db()
        self.assertEqual(dentro.estado, "FALTA")
        cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO")
        dentro.refresh_from_db()
        self.assertEqual(dentro.estado, "PERMISO_SIN_GOCE")
        self.assertEqual(dentro.permiso_sin_goce_id, permiso.pk)
        self.assertEqual(dentro.observaciones, "Original")
        nueva = self.asistencia(self.fin)
        self.assertEqual(nueva.estado, "PERMISO_SIN_GOCE")
        cambiar_estado_permiso(permiso.pk, self.usuario, "CANCELADO", "No se utilizará")
        dentro.refresh_from_db()
        fuera.refresh_from_db()
        self.assertEqual(dentro.estado, "FALTA")
        self.assertIsNone(dentro.permiso_sin_goce_id)
        self.assertEqual(fuera.estado, "FALTA")
        self.assertEqual(fuera.actualizado_en, fecha_actualizacion_fuera)

    def test_no_oculta_checadas_reales_ni_descansos(self):
        permiso = self.registrar()
        cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO")
        for estado, checadas in [("COMPLETA", 2), ("REGISTRO_INCOMPLETO", 1), ("DESCANSO", 0)]:
            registro = self.asistencia(estado=estado, cantidad_checadas=checadas, checadas_raw="08:00")
            self.assertEqual(registro.estado, estado)
            self.assertEqual(registro.checadas_raw, "08:00")

    def test_conserva_historial_despues_de_baja(self):
        permiso = self.registrar()
        cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO")
        self.trabajador.activo = False
        self.trabajador.estado_laboral = "BAJA"
        self.trabajador.save()
        permiso.refresh_from_db()
        self.assertEqual(permiso.estado, "AUTORIZADO")
        self.assertEqual(permiso.movimientos.count(), 2)
        self.client.force_login(self.usuario)
        self.assertContains(self.client.get(reverse("recursos_humanos:permiso_laboral_detail", args=[permiso.pk])), "Asunto personal")

    def test_permisos_de_acceso_y_transiciones(self):
        with self.assertRaises(PermissionDenied):
            registrar_permiso(PermisoLaboral(), self.sin_permiso)
        permiso = self.registrar()
        with self.assertRaises(PermissionDenied):
            cambiar_estado_permiso(permiso.pk, self.sin_permiso, "AUTORIZADO")
        with self.assertRaises(ValidationError):
            cambiar_estado_permiso(permiso.pk, self.usuario, "CANCELADO")
        cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO")
        with self.assertRaises(ValidationError):
            cambiar_estado_permiso(permiso.pk, self.usuario, "AUTORIZADO")
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(reverse("recursos_humanos:permisos_laborales")).status_code, 403)

    def test_formulario_y_pantallas(self):
        self.client.force_login(self.usuario)
        url = reverse("recursos_humanos:permiso_laboral_create")
        self.assertContains(self.client.get(url), "Guardar pendiente")
        respuesta = self.client.post(url, dict(trabajador=self.trabajador.pk,
            fecha_inicio=self.inicio.isoformat(), fecha_fin=self.fin.isoformat(), motivo="Prueba UI"))
        self.assertEqual(respuesta.status_code, 302)
        self.assertContains(self.client.get(respuesta.url), "Prueba UI")
        self.assertContains(self.client.get(reverse("recursos_humanos:permisos_laborales")), "ANA")
        respuesta = self.client.post(url, dict(trabajador=self.trabajador.pk,
            fecha_inicio=self.inicio.isoformat(), fecha_fin=self.fin.isoformat(), motivo="Duplicado"))
        self.assertContains(respuesta, "traslapa")
