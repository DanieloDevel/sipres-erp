from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_ventas import registrar_evento_ventas
from apps.sistema.services.auditoria_operativa import ErrorAuditoriaOperativa
from apps.ventas.models import (
    Cliente,
    ControlAnticipoCotizacion,
    Cotizacion,
    ExpedienteServicio,
    RevisionCotizacion,
    SiteSurveyEntrada,
)
from apps.ventas.services.autorizaciones import aprobar_revision, solicitar_correccion
from apps.ventas.services.pagos import registrar_pago_cotizacion


class AuditoriaOperativaVentasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="auditoria-ventas", password="prueba", email="audit@test.local"
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente auditoría")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio auditado",
            requiere_site_survey=False,
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def cotizacion(self, **cambios):
        datos = {
            "expediente": self.expediente,
            "cliente": self.cliente,
            "asunto": "Servicio de prueba",
            "estado": Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
            "total": Decimal("1000.00"),
            "creada_por": self.usuario,
        }
        datos.update(cambios)
        return crear_cotizacion_con_folio_prueba(**datos)

    def test_aprobacion_y_correccion_crean_eventos_compactos(self):
        cotizacion = self.cotizacion()
        aprobar_revision(cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario)
        solicitar_correccion(
            cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS,
            self.usuario, "Ajustar alcance técnico.",
        )
        eventos = EventoOperativo.objects.filter(entidad_tipo__in=[
            "ventas.RevisionCotizacion", "ventas.CorreccionCotizacion"
        ]).order_by("pk")
        self.assertEqual(eventos.count(), 2)
        self.assertEqual(eventos[0].accion, "COTIZACION_REVISION_APROBADA")
        self.assertEqual(eventos[1].accion, "COTIZACION_CORRECCION_SOLICITADA")
        self.assertNotIn("Ajustar alcance", str(eventos[1].metadatos))

    def test_pago_audita_importe_sin_referencia_bancaria(self):
        cotizacion = self.cotizacion(estado=Cotizacion.EstadoCotizacion.ACEPTADA)
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            porcentaje_requerido=Decimal("50.00"),
            monto_requerido=Decimal("500.00"),
        )
        registrar_pago_cotizacion(
            cotizacion.pk, self.usuario, Decimal("100.00"), None,
            "Transferencia", "REFERENCIA-SENSIBLE", "Observación privada",
        )
        evento = EventoOperativo.objects.get(accion="PAGO_COTIZACION_REGISTRADO")
        self.assertEqual(evento.metadatos["importe"], "100.00")
        serializado = str({"antes": evento.antes, "despues": evento.despues,
                           "referencias": evento.referencias, "metadatos": evento.metadatos})
        self.assertNotIn("REFERENCIA-SENSIBLE", serializado)
        self.assertNotIn("Observación privada", serializado)

    def test_nueva_version_conserva_vinculo_a_version_anterior(self):
        v1 = self.cotizacion(
            estado=Cotizacion.EstadoCotizacion.RECHAZADA,
        )
        respuesta = self.client.post(
            reverse("ventas:cotizacion_copiar_nueva_version", args=[v1.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        v2 = Cotizacion.objects.get(consecutivo=v1.consecutivo, version=2)
        evento = EventoOperativo.objects.get(accion="COTIZACION_NUEVA_VERSION")
        self.assertEqual(evento.entidad_id, str(v2.pk))
        self.assertEqual(evento.referencias["cotizacion_anterior_id"], v1.pk)

    def test_aceptacion_adicional_traza_respuesta_y_transicion_con_correlacion(self):
        original = self.cotizacion(estado=Cotizacion.EstadoCotizacion.ACEPTADA)
        adicional = self.cotizacion(
            estado=Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
            tipo_cotizacion=Cotizacion.TipoCotizacion.ADICIONAL,
            cotizacion_original=original,
        )
        respuesta = self.client.post(
            reverse("ventas:cotizacion_cliente_acepta", args=[adicional.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        adicional.refresh_from_db()
        self.expediente.refresh_from_db()
        self.assertEqual(adicional.estado, Cotizacion.EstadoCotizacion.ACEPTADA)
        eventos = list(EventoOperativo.objects.filter(
            accion__in=["COTIZACION_RESPUESTA_CLIENTE", "EXPEDIENTE_ESTADO_CAMBIADO"]
        ).order_by("pk"))
        self.assertEqual(len(eventos), 2)
        self.assertEqual(eventos[0].correlacion_id, eventos[1].correlacion_id)
        self.assertEqual(eventos[1].metadatos["tipo_cotizacion"], Cotizacion.TipoCotizacion.ADICIONAL)
        self.assertEqual(
            self.expediente.estado,
            ExpedienteServicio.EstadoExpediente.PENDIENTE_ANTICIPO,
        )
        self.assertFalse(hasattr(adicional, "requisicion_material"))

    def test_evento_exitoso_se_revierte_con_la_operacion(self):
        try:
            with transaction.atomic():
                registrar_evento_ventas(
                    accion="CLIENTE_EDITADO", descripcion="Cambio de prueba.",
                    actor=self.usuario, entidad_tipo="ventas.Cliente",
                    entidad_id=self.cliente.pk, entidad_etiqueta="Cliente",
                    antes={"atributos": {"activo": True}},
                    despues={"atributos": {"activo": False}},
                )
                raise RuntimeError("rollback deliberado")
        except RuntimeError:
            pass
        self.assertFalse(EventoOperativo.objects.filter(accion="CLIENTE_EDITADO").exists())

    @override_settings(
        SITE_SURVEY_API_KEY="clave-prueba",
        SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=True,
    )
    def test_site_survey_api_audita_aceptacion_y_rechazo_sin_payload(self):
        rechazo = self.client.post(
            reverse("api_recibir_site_survey"),
            data="{}", content_type="application/json",
            HTTP_X_SIPRES_API_KEY="incorrecta",
        )
        self.assertEqual(rechazo.status_code, 401)
        payload = {
            "folio_externo": "SS-AUD-001", "sistema_origen": "APP-SITE",
            "titulo_proyecto": "Red local", "cliente": {
                "nombre": "Cliente externo", "direccion": "Dirección de prueba"
            },
            "levantamiento": {"descripcion": "Instalación", "materiales_sugeridos": "Cable"},
        }
        aceptado = self.client.post(
            reverse("api_recibir_site_survey"), data=payload,
            content_type="application/json", HTTP_X_SIPRES_API_KEY="clave-prueba",
        )
        self.assertEqual(aceptado.status_code, 201)
        self.assertTrue(SiteSurveyEntrada.objects.filter(folio_externo="SS-AUD-001").exists())
        self.assertTrue(EventoOperativo.objects.filter(
            accion="OPERACION_VENTAS_RECHAZADA",
            resultado=EventoOperativo.Resultado.RECHAZADO,
        ).exists())
        evento = EventoOperativo.objects.get(accion="SITE_SURVEY_RECIBIDO")
        self.assertEqual(evento.actor_tipo, EventoOperativo.ActorTipo.API)
        self.assertNotIn("cliente", str(evento.metadatos).lower())

    def test_creacion_cotizacion_registra_responsable_y_confirmacion(self):
        """El flujo normal y el excepcional comparten auditoría restringida."""
        cotizacion = self.cotizacion(estado=Cotizacion.EstadoCotizacion.BORRADOR)
        for fuera_asignacion in (False, True):
            with self.subTest(fuera_asignacion=fuera_asignacion):
                evento, creado = registrar_evento_ventas(
                    accion="COTIZACION_CREADA",
                    descripcion="Cotización de prueba creada.",
                    actor=self.usuario,
                    cotizacion=cotizacion,
                    entidad_tipo="ventas.Cotizacion",
                    entidad_id=cotizacion.pk,
                    despues={"estado": {"estado": "BORRADOR"}},
                    metadatos={
                        "tipo_cotizacion": cotizacion.tipo_cotizacion,
                        "numero_version": cotizacion.version,
                        "creacion_fuera_asignacion": fuera_asignacion,
                        "cotizador_responsable_id": self.usuario.pk,
                    },
                    clave_deduplicacion=f"prueba-auditoria-asignacion-{fuera_asignacion}",
                )
                self.assertTrue(creado)
                evento.refresh_from_db()
                self.assertEqual(evento.metadatos["creacion_fuera_asignacion"], fuera_asignacion)
                self.assertEqual(evento.metadatos["cotizador_responsable_id"], self.usuario.pk)

    def test_metadatos_de_asignacion_no_se_admiten_en_otros_eventos(self):
        """No ampliar la lista blanca de todos los eventos comerciales."""
        with self.assertRaises(ErrorAuditoriaOperativa):
            registrar_evento_ventas(
                accion="CLIENTE_CREADO",
                descripcion="Cliente ficticio creado.",
                actor=self.usuario,
                entidad_tipo="ventas.Cliente",
                entidad_id=self.cliente.pk,
                metadatos={"creacion_fuera_asignacion": True},
            )
        self.assertFalse(EventoOperativo.objects.filter(
            accion="CLIENTE_CREADO",
        ).exists())
