from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import (
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services.disponibilidad_personal import (
    ErrorDisponibilidadPersonal,
    estado_disponibilidad_trabajador,
    inicio_programado_aware,
    liberar_personal_servicio,
    sincronizar_asignaciones_programacion,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio, RequisicionMaterialVenta


class DisponibilidadPersonalServicioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="agenda-servicios")
        area = Area.objects.create(nombre="Agenda técnica")
        puesto = Puesto.objects.create(nombre="Técnico de agenda")

        def trabajador(numero):
            return Trabajador.objects.create(
                nombre=f"Persona {numero}",
                apellido_paterno="Agenda",
                sexo=Trabajador.Sexo.OTRO,
                curp=f"AGENDA{numero:012d}"[:18],
                rfc=f"AGENDA{numero:07d}"[:13],
                area=area,
                puesto=puesto,
                salario_real_diario="500.00",
                estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            )

        cls.tecnico = trabajador(1)
        cls.participante = trabajador(2)
        cliente = Cliente.objects.create(nombre_comercial="Cliente agenda")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Servicio de agenda"
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente, cliente=cliente, asunto="Agenda"
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=expediente, cliente=cliente
        )

    def nueva_visita(self, numero):
        return PreparacionServicioAlmacen.objects.create(
            requisicion=self.requisicion, numero_visita=numero
        )

    def asignar(self, visita, inicio, responsables=None, participantes=None):
        sincronizar_asignaciones_programacion(
            preparacion=visita,
            usuario=self.usuario,
            inicio_programado=inicio,
            responsables=responsables or [],
            participantes=participantes or [],
        )

    def test_reserva_futura_bloquea_otra_programacion(self):
        ahora = timezone.now()
        primera = self.nueva_visita(1)
        segunda = self.nueva_visita(2)
        self.asignar(primera, ahora + timedelta(days=1), [self.tecnico])

        estado = estado_disponibilidad_trabajador(self.tecnico, ahora=ahora)
        self.assertEqual(estado.estado, "PROGRAMADO")
        with self.assertRaisesRegex(ErrorDisponibilidadPersonal, "debe liberarse"):
            self.asignar(segunda, ahora + timedelta(days=2), [self.tecnico])

    def test_inicio_programado_cambia_a_ocupado_y_admite_madrugada(self):
        visita = self.nueva_visita(1)
        ahora = timezone.now()
        inicio = ahora - timedelta(hours=2)
        self.asignar(visita, inicio, [self.tecnico])
        estado = estado_disponibilidad_trabajador(self.tecnico, ahora=ahora)
        self.assertEqual(estado.estado, "OCUPADO")
        self.assertTrue(estado.bloquea)

    def test_jornada_prolongada_se_advierte_mientras_sigue_ocupado(self):
        visita = self.nueva_visita(1)
        ahora = timezone.now()
        self.asignar(visita, ahora - timedelta(hours=9), [self.tecnico])
        estado = estado_disponibilidad_trabajador(self.tecnico, ahora=ahora)
        self.assertEqual(estado.estado, "JORNADA_PROLONGADA")
        self.assertTrue(estado.bloquea)

    def test_reprogramacion_conserva_ciclo_anterior_cancelado(self):
        visita = self.nueva_visita(1)
        ahora = timezone.now()
        self.asignar(visita, ahora + timedelta(days=2), [self.tecnico])
        self.asignar(visita, ahora + timedelta(days=3), [self.tecnico])
        estados = list(
            ParticipacionServicioAlmacen.objects.filter(
                preparacion=visita, trabajador=self.tecnico
            ).values_list("estado", flat=True)
        )
        self.assertCountEqual(
            estados,
            [
                ParticipacionServicioAlmacen.Estado.CANCELADA,
                ParticipacionServicioAlmacen.Estado.ASIGNADA,
            ],
        )

    def test_sin_hora_reserva_desde_el_inicio_del_dia(self):
        inicio = inicio_programado_aware(timezone.localdate() + timedelta(days=1))
        self.assertEqual(inicio.timetz().replace(tzinfo=None), time.min)
        self.assertTrue(timezone.is_aware(inicio))

    def test_liberacion_individual_habilita_programacion_inmediata(self):
        ahora = timezone.now()
        visita = self.nueva_visita(1)
        segunda = self.nueva_visita(2)
        self.asignar(
            visita,
            ahora - timedelta(hours=2),
            [self.tecnico],
            [self.participante],
        )
        with patch("apps.almacen.services.disponibilidad_personal.timezone.now", return_value=ahora):
            liberadas, cambio = liberar_personal_servicio(
                preparacion_id=visita.pk,
                trabajadores_ids=[self.tecnico.pk],
                usuario=self.usuario,
                motivo="Regresó primero.",
            )
        self.assertTrue(cambio)
        self.assertEqual([item.trabajador_id for item in liberadas], [self.tecnico.pk])
        self.assertEqual(
            ParticipacionServicioAlmacen.objects.get(
                preparacion=visita, trabajador=self.participante
            ).estado,
            ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )
        self.asignar(segunda, ahora + timedelta(minutes=1), [self.tecnico])

    def test_liberacion_es_idempotente(self):
        ahora = timezone.now()
        visita = self.nueva_visita(1)
        self.asignar(visita, ahora - timedelta(hours=1), [self.tecnico])
        with patch("apps.almacen.services.disponibilidad_personal.timezone.now", return_value=ahora):
            liberar_personal_servicio(
                preparacion_id=visita.pk,
                trabajadores_ids=[self.tecnico.pk],
                usuario=self.usuario,
            )
            _, cambio = liberar_personal_servicio(
                preparacion_id=visita.pk,
                trabajadores_ids=[self.tecnico.pk],
                usuario=self.usuario,
            )
        self.assertFalse(cambio)

    def test_vale_pendiente_impide_liberacion(self):
        ahora = timezone.now()
        visita = self.nueva_visita(1)
        self.asignar(visita, ahora - timedelta(hours=1), [self.tecnico])
        ValeSalidaAlmacen.objects.create(
            preparacion=visita,
            numero_salida=1,
            folio=f"VALE-AGENDA-{visita.pk}",
            estado=ValeSalidaAlmacen.Estado.ENTREGADO,
        )
        with self.assertRaisesRegex(ErrorDisponibilidadPersonal, "todavía no está conciliado"):
            liberar_personal_servicio(
                preparacion_id=visita.pk,
                trabajadores_ids=[self.tecnico.pk],
                usuario=self.usuario,
            )

    @override_settings(
        SERVICIOS_JORNADA_PROLONGADA_HORAS=8,
        SERVICIOS_AVISO_POST_LIBERACION_HORAS=12,
    )
    def test_jornada_prolongada_no_bloquea_y_expira(self):
        ahora = timezone.now()
        visita = self.nueva_visita(1)
        self.asignar(visita, ahora - timedelta(hours=10), [self.tecnico])
        with patch("apps.almacen.services.disponibilidad_personal.timezone.now", return_value=ahora):
            liberar_personal_servicio(
                preparacion_id=visita.pk,
                trabajadores_ids=[self.tecnico.pk],
                usuario=self.usuario,
            )
        estado = estado_disponibilidad_trabajador(self.tecnico, ahora=ahora)
        self.assertEqual(estado.estado, "JORNADA_PROLONGADA")
        self.assertFalse(estado.bloquea)
        expirado = estado_disponibilidad_trabajador(
            self.tecnico, ahora=ahora + timedelta(hours=13)
        )
        self.assertEqual(expirado.estado, "DISPONIBLE")

    def test_no_libera_antes_del_inicio(self):
        visita = self.nueva_visita(1)
        self.asignar(visita, timezone.now() + timedelta(hours=2), [self.tecnico])
        with self.assertRaisesRegex(ErrorDisponibilidadPersonal, "todavía no inicia"):
            liberar_personal_servicio(
                preparacion_id=visita.pk,
                trabajadores_ids=[self.tecnico.pk],
                usuario=self.usuario,
            )

    def test_cancelacion_previa_libera_reserva_sin_borrar_historial(self):
        visita = self.nueva_visita(1)
        self.asignar(visita, timezone.now() + timedelta(days=1), [self.tecnico])
        visita.estado = PreparacionServicioAlmacen.Estado.CANCELADA
        visita.save(update_fields=["estado", "actualizado_en"])
        estado = estado_disponibilidad_trabajador(self.tecnico)
        self.assertEqual(estado.estado, "DISPONIBLE")
        self.assertTrue(
            ParticipacionServicioAlmacen.objects.filter(
                preparacion=visita, trabajador=self.tecnico
            ).exists()
        )

    def test_cancelacion_despues_del_inicio_conserva_ocupacion(self):
        visita = self.nueva_visita(1)
        self.asignar(visita, timezone.now() - timedelta(hours=1), [self.tecnico])
        visita.estado = PreparacionServicioAlmacen.Estado.CANCELADA
        visita.save(update_fields=["estado", "actualizado_en"])
        estado = estado_disponibilidad_trabajador(self.tecnico)
        self.assertEqual(estado.estado, "OCUPADO")


class HistorialParticipacionPreparacionRenderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="almacen-historial-personal",
            email="historial-personal@example.test",
            password="prueba",
        )
        cls.liberador = get_user_model().objects.create_user(
            username="usuario-liberador",
            first_name="Usuario",
            last_name="Liberador",
        )
        area = Area.objects.create(nombre="Historial de servicio")
        puesto = Puesto.objects.create(nombre="Técnico de historial")

        def trabajador(numero):
            return Trabajador.objects.create(
                nombre=f"Historial {numero}",
                apellido_paterno="Almacén",
                sexo=Trabajador.Sexo.OTRO,
                curp=f"HISTORIAL{numero:09d}"[:18],
                rfc=f"HIST{numero:09d}"[:13],
                area=area,
                puesto=puesto,
                salario_real_diario="500.00",
                estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            )

        cliente = Cliente.objects.create(nombre_comercial="Cliente historial")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Render de historial de participación",
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=cliente,
            asunto="Historial de participación",
        )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        )
        cls.preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=1,
            estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        )
        cls.vale_regreso = ValeSalidaAlmacen.objects.create(
            preparacion=cls.preparacion,
            numero_salida=1,
            folio="VALE-HISTORIAL-REGRESO",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        inicio = timezone.now() - timedelta(hours=2)
        cls.pendiente = ParticipacionServicioAlmacen.objects.create(
            preparacion=cls.preparacion,
            trabajador=trabajador(1),
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=inicio,
        )
        cls.liberada_con_usuario = ParticipacionServicioAlmacen.objects.create(
            preparacion=cls.preparacion,
            trabajador=trabajador(2),
            rol=ParticipacionServicioAlmacen.Rol.PARTICIPANTE_ADICIONAL,
            inicio_programado=inicio,
            estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            fecha_liberacion=timezone.now(),
            liberada_por=cls.liberador,
        )
        cls.liberada_sin_usuario = ParticipacionServicioAlmacen.objects.create(
            preparacion=cls.preparacion,
            trabajador=trabajador(3),
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=inicio,
            estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            fecha_liberacion=timezone.now(),
            liberada_por=None,
        )

    def _assert_renderiza_historial(self, *, embed=False):
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:preparacion_servicio", args=[self.preparacion.pk]
        )
        if embed:
            url = f"{url}?embed=1"

        respuesta = self.client.get(url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Historial 1 Almacén")
        self.assertContains(respuesta, "Historial 2 Almacén")
        self.assertContains(respuesta, "Historial 3 Almacén")
        self.assertContains(respuesta, "Usuario Liberador")
        self.assertContains(respuesta, "—")

    def test_renderiza_pendiente_liberada_y_referencia_historica_nula(self):
        self._assert_renderiza_historial()
        respuesta = self.client.get(
            reverse("almacen:preparacion_servicio", args=[self.preparacion.pk])
        )
        self.assertNotContains(
            respuesta, "Registrar materiales y liberar instaladores"
        )

    def test_renderiza_historial_con_embed(self):
        self._assert_renderiza_historial(embed=True)

    def test_liberacion_se_presenta_en_regreso_y_conserva_historial(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            f"{reverse('almacen:registrar_devolucion', args=[self.vale_regreso.pk])}?embed=1"
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta, "Liberar personal pendiente"
        )
        self.assertContains(respuesta, "Historial de participación")
        self.assertContains(respuesta, "Usuario Liberador")
        self.assertContains(respuesta, "—")

    def test_endpoint_rechaza_liberacion_fuera_del_regreso(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(
            reverse("almacen:liberar_personal_visita", args=[self.preparacion.pk]),
            {"trabajadores": [self.pendiente.trabajador_id]},
        )

        self.assertEqual(respuesta.status_code, 403)
        self.pendiente.refresh_from_db()
        self.assertEqual(
            self.pendiente.estado,
            ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )

    def test_endpoint_de_regreso_libera_y_es_idempotente(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "almacen:liberar_personal_visita", args=[self.preparacion.pk]
        )
        datos = {
            "vale_id": self.vale_regreso.pk,
            "trabajadores": [self.pendiente.trabajador_id],
            "motivo_liberacion": "Regreso confirmado.",
        }

        primera = self.client.post(url, datos)
        segunda = self.client.post(url, datos)

        self.assertRedirects(
            primera,
            f"{reverse('almacen:registrar_devolucion', args=[self.vale_regreso.pk])}?embed=1",
            fetch_redirect_response=False,
        )
        self.assertEqual(segunda.status_code, 302)
        self.pendiente.refresh_from_db()
        self.assertEqual(
            self.pendiente.estado,
            ParticipacionServicioAlmacen.Estado.LIBERADA,
        )
        self.assertEqual(self.pendiente.liberada_por, self.usuario)
        self.assertEqual(self.pendiente.motivo_liberacion, "Regreso confirmado.")
