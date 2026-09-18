from datetime import date

from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.recursos_humanos.models import (
    Area,
    Puesto,
    SolicitudVacaciones,
    Trabajador,
)
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.direccion.models import Empresa


class CalendarioVacacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(
            username='calendario-vacaciones',
            password='prueba',
        )
        area = Area.objects.create(nombre='Área calendario vacaciones')
        puesto = Puesto.objects.create(nombre='Puesto calendario vacaciones')
        cls.trabajador = Trabajador.objects.create(
            nombre='PERSONA',
            apellido_paterno='CALENDARIO',
            sexo=Trabajador.Sexo.FEMENINO,
            curp='CURPCALENDARIO001X',
            rfc='RFCCALENDAR01',
            area=area,
            puesto=puesto,
            salario_real_diario='500.00',
            usuario=cls.usuario,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_vacaciones_incluyen_completo_el_ultimo_dia(self):
        SolicitudVacaciones.objects.create(
            trabajador=self.trabajador,
            fecha_solicitud=date(2026, 9, 1),
            fecha_inicio=date(2026, 9, 14),
            fecha_fin=date(2026, 9, 17),
            fecha_reintegro=date(2026, 9, 18),
            dias_solicitados=3,
            estado=SolicitudVacaciones.EstadoSolicitud.APROBADA,
        )

        respuesta = self.client.get(
            reverse('mi_espacio:calendario_eventos'),
            {'start': '2026-09-01', 'end': '2026-10-01'},
        )

        self.assertEqual(respuesta.status_code, 200)
        vacaciones = [
            evento
            for evento in respuesta.json()
            if evento.get('extendedProps', {}).get('tipo') == 'vacaciones'
        ]
        self.assertEqual(len(vacaciones), 1)
        self.assertEqual(vacaciones[0]['start'], '2026-09-14')
        # FullCalendar usa una fecha final exclusiva: el 18 incluye el día 17.
        self.assertEqual(vacaciones[0]['end'], '2026-09-18')

    def test_vacaciones_fuera_del_rango_no_se_publican(self):
        SolicitudVacaciones.objects.create(
            trabajador=self.trabajador,
            fecha_solicitud=date(2026, 9, 1),
            fecha_inicio=date(2026, 9, 14),
            fecha_fin=date(2026, 9, 17),
            estado=SolicitudVacaciones.EstadoSolicitud.APROBADA,
        )
        respuesta = self.client.get(
            reverse('mi_espacio:calendario_eventos'),
            {'start': '2026-10-01', 'end': '2026-11-01'},
        )
        self.assertFalse(
            any(
                evento.get('extendedProps', {}).get('tipo') == 'vacaciones'
                for evento in respuesta.json()
            )
        )

# Create your tests here.


class OrganigramaMiEspacioTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.TemporaryDirectory()
        self.media_override = override_settings(
            MEDIA_ROOT=self.media_root.name
        )
        self.media_override.enable()

        self.addCleanup(
            self.media_override.disable
        )
        self.addCleanup(
            self.media_root.cleanup
        )

        self.empresa_usuario = Empresa.objects.create(
            nombre_comercial='EMPRESA DEL USUARIO',
            razon_social='EMPRESA DEL USUARIO, S.A. DE C.V.',
        )

        self.otra_empresa = Empresa.objects.create(
            nombre_comercial='OTRA EMPRESA',
            razon_social='OTRA EMPRESA, S.A. DE C.V.',
        )

        self.empresa_usuario.organigrama_pdf.save(
            'organigrama_usuario.pdf',
            SimpleUploadedFile(
                'organigrama_usuario.pdf',
                b'%PDF-1.4\nORGANIGRAMA EMPRESA USUARIO\n%%EOF',
                content_type='application/pdf',
            ),
            save=True,
        )

        self.otra_empresa.organigrama_pdf.save(
            'organigrama_otra.pdf',
            SimpleUploadedFile(
                'organigrama_otra.pdf',
                b'%PDF-1.4\nORGANIGRAMA OTRA EMPRESA\n%%EOF',
                content_type='application/pdf',
            ),
            save=True,
        )

        self.usuario = get_user_model().objects.create_user(
            username='trabajador-organigrama',
            password='prueba',
        )

        area = Area.objects.create(
            nombre='Área organigrama'
        )

        puesto = Puesto.objects.create(
            nombre='Puesto organigrama'
        )

        self.trabajador = Trabajador.objects.create(
            nombre='PERSONA',
            apellido_paterno='ORGANIGRAMA',
            sexo=Trabajador.Sexo.FEMENINO,
            curp='CURPORGANIGRAMA01X',
            rfc='RFCORGANI001',
            empresa=self.empresa_usuario,
            area=area,
            puesto=puesto,
            salario_real_diario='500.00',
            usuario=self.usuario,
        )

        self.client.force_login(
            self.usuario
        )

    def test_mi_espacio_entrega_organigrama_de_empresa_propia(self):
        respuesta = self.client.get(
            reverse(
                'mi_espacio:organigrama'
            )
        )

        self.assertEqual(
            respuesta.status_code,
            200,
        )

        self.assertEqual(
            respuesta['Content-Type'],
            'application/pdf',
        )

        contenido = b''.join(
            respuesta.streaming_content
        )

        self.assertIn(
            b'ORGANIGRAMA EMPRESA USUARIO',
            contenido,
        )

        self.assertNotIn(
            b'ORGANIGRAMA OTRA EMPRESA',
            contenido,
        )