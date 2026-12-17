from datetime import date, time
from io import BytesIO
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from openpyxl import Workbook
from apps.direccion.models import Empresa
from apps.recursos_humanos.models import (Area, Puesto, Trabajador, HorarioLaboral,
    DetalleHorarioLaboral, AsistenciaDiaria, ImportacionAsistencia, IncapacidadTrabajador)
from apps.sistema.models import ModuloSistema, PermisoRolModulo, RolSistema, PerfilUsuarioSistema


def archivo_excel(valido=True):
    wb = Workbook()
    if valido:
        wb.active.append(['ID de Empleado', 'Nombre', 'Apellido', 'Departamento', 'Cargo', 'Fecha', 'Cantidad de Checadas', 'Hora'])
        wb.active.append(['91234', 'ANA', 'PRUEBA', 'Prueba', 'Prueba', date(2026, 10, 15), 2, '09:00:00,18:00:00'])
    else:
        wb.active.append(['Encabezado incorrecto'])
    b = BytesIO(); wb.save(b); wb.close()
    return SimpleUploadedFile('biometrico.xlsx', b.getvalue())


class ImportacionModalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for modulo in ('RRHH', 'DIRECCION'):
            m = ModuloSistema.objects.create(clave=modulo, nombre=modulo)
            for crear in (True, False):
                clave = modulo + ('_EDITOR' if crear else '_LECTOR')
                rol = RolSistema.objects.create(clave='MODAL_' + clave, nombre=clave, area=modulo, jerarquia='OPERATIVO_AREA')
                PermisoRolModulo.objects.create(rol=rol, modulo=m, puede_ver=True, puede_crear=crear)
                usuario = get_user_model().objects.create_user(clave.lower(), password='prueba')
                PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
                setattr(cls, clave.lower(), usuario)
        empresa = Empresa.objects.create(nombre_comercial='GDS PRUEBA', razon_social='GDS PRUEBA SA')
        area = Area.objects.create(nombre='Prueba modal')
        puesto = Puesto.objects.create(nombre='Operativo modal')
        horario = HorarioLaboral.objects.create(nombre='Horario modal')
        DetalleHorarioLaboral.objects.create(horario=horario, dia_semana=DetalleHorarioLaboral.DiaSemana.JUEVES, labora=True, hora_entrada=time(9), hora_salida=time(18))
        cls.trabajador = Trabajador.objects.create(nombre='ANA', apellido_paterno='PRUEBA', sexo=Trabajador.Sexo.FEMENINO, curp='CURPMODAL000000001', rfc='RFCMODAL00001', empresa=empresa, area=area, puesto=puesto, horario_laboral=horario, id_biometrico='91234', fecha_ingreso=date(2026, 1, 1), salario_real_diario='500.00')

    def rutas(self, modulo):
        ns = 'direccion' if modulo == 'direccion' else 'recursos_humanos'
        lista = reverse(ns + ':asistencias_diarias')
        accion = reverse(ns + ':asistencias_importar_excel') + '?embed=1'
        if modulo == 'rrhh': accion += '&origen=diarias'
        return lista, accion

    def importar(self, modulo):
        lista, accion = self.rutas(modulo)
        usuario = getattr(self, modulo + '_editor')
        self.client.force_login(usuario)
        respuesta = self.client.get(lista + '?embed=1')
        self.assertContains(respuesta, 'id="modalImportarAsistencia"')
        self.assertContains(respuesta, 'enctype="multipart/form-data"')
        respuesta = self.client.post(accion, {'archivo': archivo_excel()})
        self.assertRedirects(respuesta, lista + '?embed=1', fetch_redirect_response=False)
        i = ImportacionAsistencia.objects.get()
        self.assertEqual(i.usuario_importo_id, usuario.pk)
        self.assertEqual(i.total_registros, 1)
        self.assertEqual(i.estado, 'PROCESADO')
        a = AsistenciaDiaria.objects.get(importacion=i, trabajador=self.trabajador)
        self.assertEqual((a.hora_entrada, a.hora_salida), (time(9), time(18)))
        self.assertEqual(a.estado, 'COMPLETA')

    def test_importacion_real_rrhh(self): self.importar('rrhh')
    def test_importacion_real_direccion(self): self.importar('direccion')

    def test_incapacidad_con_checadas_no_pierde_estado(self):
        IncapacidadTrabajador.objects.create(trabajador=self.trabajador,
            fecha_inicio=date(2026, 10, 15), fecha_fin=date(2026, 10, 15))
        self.client.force_login(self.direccion_editor)
        lista, accion = self.rutas('direccion')
        r = self.client.post(accion, {'archivo': archivo_excel()})
        self.assertRedirects(r, lista + '?embed=1', fetch_redirect_response=False)
        a = AsistenciaDiaria.objects.get(trabajador=self.trabajador)
        self.assertEqual(a.estado, 'INCAPACIDAD')
        self.assertIn('incapacidad registrada', a.observaciones)

    def test_solo_lectura_no_importa(self):
        for modulo in ('rrhh', 'direccion'):
            lista, accion = self.rutas(modulo)
            self.client.force_login(getattr(self, modulo + '_lector'))
            self.assertNotContains(self.client.get(lista), 'id="modalImportarAsistencia"')
            self.assertEqual(self.client.post(accion, {'archivo': archivo_excel()}).status_code, 403)
        self.assertFalse(ImportacionAsistencia.objects.exists())

    def test_direccion_no_accede_a_importador_rrhh(self):
        self.client.force_login(self.direccion_editor)
        self.assertEqual(self.client.post(self.rutas('rrhh')[1], {'archivo': archivo_excel()}).status_code, 403)

    def test_direccion_post_y_csrf(self):
        c = Client(enforce_csrf_checks=True); c.force_login(self.direccion_editor)
        lista, accion = self.rutas('direccion')
        self.assertEqual(c.get(accion).status_code, 405)
        self.assertEqual(c.post(accion, {'archivo': archivo_excel()}).status_code, 403)
        c.get(lista)
        token = c.cookies[settings.CSRF_COOKIE_NAME].value
        self.assertEqual(c.post(accion, {'archivo': archivo_excel(), 'csrfmiddlewaretoken': token}).status_code, 302)
        self.assertEqual(ImportacionAsistencia.objects.count(), 1)

    def test_archivo_falso_y_encabezado_erroneo(self):
        for modulo in ('rrhh', 'direccion'):
            lista, accion = self.rutas(modulo)
            self.client.force_login(getattr(self, modulo + '_editor'))
            for archivo in (SimpleUploadedFile('falso.xlsx', b'no Excel'), archivo_excel(False)):
                r = self.client.post(accion, {'archivo': archivo})
                self.assertRedirects(r, lista + '?embed=1&importar=1', fetch_redirect_response=False)
                self.assertFalse(ImportacionAsistencia.objects.exists())
                self.assertFalse(AsistenciaDiaria.objects.exists())

    def test_historial_y_pantalla_legacy(self):
        self.client.force_login(self.rrhh_editor)
        lista = reverse('recursos_humanos:asistencias_importaciones')
        self.assertContains(self.client.get(lista), 'id="modalImportarAsistencia"')
        self.assertEqual(self.client.get(reverse('recursos_humanos:asistencias_importar_excel')).status_code, 200)
        r = self.client.post(reverse('recursos_humanos:asistencias_importar_excel') + '?embed=1&origen=historial', {'archivo': archivo_excel()})
        self.assertRedirects(r, lista + '?embed=1', fetch_redirect_response=False)
