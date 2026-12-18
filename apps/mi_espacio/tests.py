from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.recursos_humanos.models import (
    Area,
    PersonalExterno,
    PersonaOperativa,
    Puesto,
    SolicitudVacaciones,
    Trabajador,
)
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from apps.direccion.models import Empresa
from apps.almacen.models import PreparacionServicioAlmacen
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    RequisicionMaterialVenta,
)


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


class CancelacionVacacionesMiEspacioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(
            username="vacaciones-propias", password="prueba"
        )
        cls.usuario_ajeno = get_user_model().objects.create_user(
            username="vacaciones-ajenas", password="prueba"
        )
        area = Area.objects.create(nombre="Área cancelación vacaciones")
        puesto = Puesto.objects.create(nombre="Puesto cancelación vacaciones")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA", apellido_paterno="PROPIETARIA",
            sexo=Trabajador.Sexo.FEMENINO, curp="CURPVACACION00001X",
            rfc="RFCVACACION01", area=area, puesto=puesto,
            salario_real_diario="500.00", usuario=cls.usuario,
        )
        cls.trabajador_ajeno = Trabajador.objects.create(
            nombre="PERSONA", apellido_paterno="AJENA",
            sexo=Trabajador.Sexo.FEMENINO, curp="CURPVACACION00002X",
            rfc="RFCVACACION02", area=area, puesto=puesto,
            salario_real_diario="500.00", usuario=cls.usuario_ajeno,
        )

    def crear_solicitud(self):
        hoy = timezone.now().date()
        return SolicitudVacaciones.objects.create(
            trabajador=self.trabajador,
            fecha_solicitud=hoy,
            fecha_inicio=hoy + timedelta(days=14),
            fecha_fin=hoy + timedelta(days=15),
            estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        )

    def test_get_no_cancela_solicitud(self):
        solicitud = self.crear_solicitud()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(
            reverse("mi_espacio:vacaciones_cancelar", args=[solicitud.pk])
        )

        self.assertEqual(respuesta.status_code, 405)
        solicitud.refresh_from_db()
        self.assertEqual(
            solicitud.estado, SolicitudVacaciones.EstadoSolicitud.SOLICITADA
        )

    def test_propietario_cancela_mediante_post(self):
        solicitud = self.crear_solicitud()
        self.client.force_login(self.usuario)

        respuesta = self.client.post(
            reverse("mi_espacio:vacaciones_cancelar", args=[solicitud.pk])
        )

        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.assertEqual(
            solicitud.estado, SolicitudVacaciones.EstadoSolicitud.CANCELADA
        )

    def test_otro_trabajador_no_puede_cancelar(self):
        solicitud = self.crear_solicitud()
        self.client.force_login(self.usuario_ajeno)

        respuesta = self.client.post(
            reverse("mi_espacio:vacaciones_cancelar", args=[solicitud.pk])
        )

        self.assertEqual(respuesta.status_code, 404)
        solicitud.refresh_from_db()
        self.assertEqual(
            solicitud.estado, SolicitudVacaciones.EstadoSolicitud.SOLICITADA
        )

    def test_cancelacion_exige_csrf(self):
        solicitud = self.crear_solicitud()
        cliente_csrf = Client(enforce_csrf_checks=True)
        cliente_csrf.force_login(self.usuario)

        respuesta = cliente_csrf.post(
            reverse("mi_espacio:vacaciones_cancelar", args=[solicitud.pk])
        )

        self.assertEqual(respuesta.status_code, 403)
        solicitud.refresh_from_db()
        self.assertEqual(
            solicitud.estado, SolicitudVacaciones.EstadoSolicitud.SOLICITADA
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


class CalendarioVisitasServicioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario_asignado = get_user_model().objects.create_user(
            username="instalador-calendario",
            password="prueba",
        )
        cls.usuario_no_asignado = get_user_model().objects.create_user(
            username="instalador-no-asignado",
            password="prueba",
        )
        cls.usuario_nuevo = get_user_model().objects.create_user(
            username="instalador-nuevo",
            password="prueba",
        )
        area = Area.objects.create(nombre="Instalaciones calendario")
        puesto = Puesto.objects.create(nombre="Técnico calendario")

        def crear_trabajador(usuario, sufijo):
            return Trabajador.objects.create(
                nombre="TÉCNICO",
                apellido_paterno=sufijo,
                sexo=Trabajador.Sexo.FEMENINO,
                curp=f"CURPVISITA{sufijo:0<8}"[:18],
                rfc=f"RFCVIS{sufijo:0<7}"[:13],
                area=area,
                puesto=puesto,
                salario_real_diario="500.00",
                usuario=usuario,
            )

        cls.trabajador_asignado = crear_trabajador(
            cls.usuario_asignado,
            "ASIGNADO",
        )
        cls.trabajador_no_asignado = crear_trabajador(
            cls.usuario_no_asignado,
            "NOASIGNA",
        )
        cls.trabajador_nuevo = crear_trabajador(
            cls.usuario_nuevo,
            "NUEVO",
        )
        cliente = Cliente.objects.create(nombre_comercial="Corporativo Nova Oriente")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Canalización eléctrica para ampliación de oficinas",
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=cliente,
            asunto="Visita programada",
        )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
        )
        cls.visita = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=1,
            fecha_programada=date(2026, 9, 25),
            hora_programada=time(9, 0),
            observaciones_programacion="Presentarse en recepción.",
        )
        cls.visita.instaladores_programados.add(cls.trabajador_asignado)

    def eventos(self, usuario, inicio="2026-09-01", fin="2026-10-01"):
        self.client.force_login(usuario)
        respuesta = self.client.get(
            reverse("mi_espacio:calendario_eventos"),
            {"start": inicio, "end": fin},
        )
        self.assertEqual(respuesta.status_code, 200)
        return [
            evento
            for evento in respuesta.json()
            if evento.get("extendedProps", {}).get("tipo") == "VISITA_SERVICIO"
        ]

    def test_tecnico_asignado_ve_visita_y_no_asignado_no(self):
        eventos = self.eventos(self.usuario_asignado)
        self.assertEqual(len(eventos), 1)
        self.assertIn("Corporativo Nova Oriente", eventos[0]["title"])
        self.assertIn("Visita 1", eventos[0]["title"])
        self.assertEqual(self.eventos(self.usuario_no_asignado), [])

    def test_participante_adicional_tambien_ve_la_visita_con_su_rol(self):
        self.visita.participantes_adicionales.add(self.trabajador_no_asignado)
        eventos = self.eventos(self.usuario_no_asignado)
        self.assertEqual(len(eventos), 1)
        self.assertEqual(
            eventos[0]["extendedProps"]["rol_participacion"],
            "PARTICIPANTE_ADICIONAL",
        )

    def test_personal_externo_asignado_ve_la_visita_sin_expediente_laboral(self):
        usuario = get_user_model().objects.create_user(
            username="externo-calendario", password="prueba"
        )
        empresa = Empresa.objects.create(
            nombre_comercial="Empresa calendario externo",
            razon_social="Empresa calendario externo",
        )
        externo = PersonalExterno.objects.create(
            nombre="PERSONA", apellido_paterno="EXTERNA",
            empresa=empresa, area=self.trabajador_asignado.area,
            puesto=self.trabajador_asignado.puesto,
            modalidad="Residencia profesional", fecha_inicio=date(2026, 1, 1),
            usuario=usuario,
        )
        persona = PersonaOperativa.objects.create(
            personal_externo=externo, usuario=usuario
        )
        self.visita.instaladores_operativos.add(persona)
        eventos = self.eventos(usuario)
        self.assertEqual(len(eventos), 1)
        self.assertEqual(
            eventos[0]["extendedProps"]["rol_participacion"],
            "RESPONSABLE_TECNICO",
        )

    def test_visita_fuera_de_rango_no_aparece(self):
        self.assertEqual(
            self.eventos(
                self.usuario_asignado,
                inicio="2026-10-01",
                fin="2026-11-01",
            ),
            [],
        )

    def test_reprogramacion_solo_publica_fecha_actual(self):
        self.visita.fecha_programada = date(2026, 9, 27)
        self.visita.save(update_fields=["fecha_programada"])
        eventos = self.eventos(self.usuario_asignado)
        self.assertEqual(len(eventos), 1)
        self.assertTrue(eventos[0]["start"].startswith("2026-09-27T09:00:00"))

    def test_cambiar_instaladores_actualiza_visibilidad_sin_copias(self):
        self.visita.instaladores_programados.remove(self.trabajador_asignado)
        self.assertEqual(self.eventos(self.usuario_asignado), [])
        self.visita.instaladores_programados.add(self.trabajador_nuevo)
        self.assertEqual(len(self.eventos(self.usuario_nuevo)), 1)

    def test_visita_sin_fecha_y_cancelada_no_aparecen(self):
        self.visita.fecha_programada = None
        self.visita.save(update_fields=["fecha_programada"])
        self.assertEqual(self.eventos(self.usuario_asignado), [])

        self.visita.fecha_programada = date(2026, 9, 25)
        self.visita.estado = PreparacionServicioAlmacen.Estado.CANCELADA
        self.visita.save(update_fields=["fecha_programada", "estado"])
        self.assertEqual(self.eventos(self.usuario_asignado), [])

    def test_visita_con_hora_genera_evento_temporizado(self):
        evento = self.eventos(self.usuario_asignado)[0]
        self.assertFalse(evento["allDay"])
        self.assertTrue(evento["start"].startswith("2026-09-25T09:00:00"))
        self.assertTrue(evento["title"].startswith("09:00 ·"))
        self.assertEqual(evento["extendedProps"]["estado"], "PENDIENTE")
        self.assertIn("EXP-", evento["extendedProps"]["descripcion"])

    def test_visita_sin_hora_genera_evento_de_dia_completo(self):
        self.visita.hora_programada = None
        self.visita.save(update_fields=["hora_programada"])
        evento = self.eventos(self.usuario_asignado)[0]
        self.assertTrue(evento["allDay"])
        self.assertEqual(evento["start"], "2026-09-25")
        self.assertFalse(evento["title"].startswith("09:00 ·"))
