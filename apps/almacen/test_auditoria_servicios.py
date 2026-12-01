from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.almacen.models import ParticipacionServicioAlmacen, PreparacionServicioAlmacen
from apps.almacen.services.disponibilidad_personal import liberar_personal_servicio
from apps.almacen.services.visitas import ErrorProgramacionVisita, programar_visita_servicio
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import EventoOperativo
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio, RequisicionMaterialVenta


class AuditoriaCicloServicioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="auditoria-servicio")
        area = Area.objects.create(nombre="Operación auditada")
        puesto = Puesto.objects.create(nombre="Técnico auditado")

        def trabajador(numero):
            return Trabajador.objects.create(
                nombre=f"Técnico {numero}", apellido_paterno="Auditoría",
                sexo=Trabajador.Sexo.OTRO, curp=f"AUDSER{numero:012d}"[:18],
                rfc=f"AUDSER{numero:07d}"[:13], area=area, puesto=puesto,
                salario_real_diario="500.00",
                estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            )

        cls.tecnico = trabajador(1)
        cls.participante = trabajador(2)
        cliente = Cliente.objects.create(nombre_comercial="Cliente servicio auditado")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Servicio auditado"
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=cls.expediente, cliente=cliente, asunto="Servicio"
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=cls.expediente, cliente=cliente
        )

    def visita(self, numero=1):
        return PreparacionServicioAlmacen.objects.create(
            requisicion=self.requisicion, numero_visita=numero
        )

    def programar(self, visita, fecha=None, responsables=None, participantes=None):
        queryset = Trabajador.objects.filter(pk__in=[self.tecnico.pk, self.participante.pk])
        with patch(
            "apps.almacen.services.visitas.responsables_tecnicos_servicio_activos",
            return_value=queryset,
        ), patch(
            "apps.almacen.services.visitas.trabajadores_activos_para_servicio",
            return_value=queryset,
        ):
            return programar_visita_servicio(
                visita.pk, self.usuario,
                fecha or (timezone.localdate() + timedelta(days=1)),
                instaladores_ids=responsables or [self.tecnico.pk],
                participantes_adicionales_ids=participantes or [],
            )

    def test_programacion_y_reprogramacion_generan_eventos_efectivos(self):
        visita = self.visita()
        self.programar(visita)
        self.programar(visita, timezone.localdate() + timedelta(days=2))
        eventos = EventoOperativo.objects.filter(
            accion__in=["VISITA_PROGRAMADA", "VISITA_REPROGRAMADA"]
        ).order_by("pk")
        self.assertEqual(list(eventos.values_list("accion", flat=True)), [
            "VISITA_PROGRAMADA", "VISITA_REPROGRAMADA"
        ])
        self.assertEqual(eventos[1].antes["atributos"]["responsables_ids"], [self.tecnico.pk])

    def test_conflicto_no_genera_evento_exitoso(self):
        primera = self.visita(1)
        segunda = self.visita(2)
        self.programar(primera)
        with self.assertRaises(ErrorProgramacionVisita):
            self.programar(segunda)
        self.assertEqual(EventoOperativo.objects.filter(accion="VISITA_PROGRAMADA").count(), 1)

    def test_liberacion_parcial_registra_quien_permanece(self):
        visita = self.visita()
        inicio = timezone.now() - timedelta(hours=2)
        self.programar(
            visita, fecha=inicio.date(),
            responsables=[self.tecnico.pk], participantes=[self.participante.pk],
        )
        participaciones = visita.participaciones_personal.all()
        participaciones.update(inicio_programado=inicio)
        liberar_personal_servicio(
            preparacion_id=visita.pk, trabajadores_ids=[self.tecnico.pk],
            usuario=self.usuario,
        )
        evento = EventoOperativo.objects.get(accion="PERSONAL_LIBERADO")
        self.assertEqual(evento.metadatos["liberados_ids"], [self.tecnico.pk])
        self.assertEqual(evento.metadatos["permanecen_ids"], [self.participante.pk])
        self.assertTrue(evento.metadatos["parcial"])
        self.assertEqual(
            visita.participaciones_personal.get(trabajador=self.participante).estado,
            ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )

