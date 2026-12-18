from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.ventas.models import (
    Cliente,
    CorreccionCotizacion,
    Cotizacion,
    ExpedienteServicio,
    RevisionCotizacion,
)
from apps.ventas.services.autorizaciones import (
    aprobar_revision,
    reenviar_cotizacion_corregida,
    solicitar_correccion,
)
from apps.ventas.services.presentacion_correcciones import presentar_correccion


class FlujoRevisionCotizacionesTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="revisor")
        self.cotizador = get_user_model().objects.create_user(username="cotizador")
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente revisión")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio de prueba",
            cotizador_responsable=self.cotizador,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente,
            expediente=self.expediente,
            asunto="Cotización en revisión",
            total=Decimal("100.00"),
            estado=Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        )

    def test_flujo_feliz_no_permite_saltar_etapas(self):
        with self.assertRaises(ValidationError):
            aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario)
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario)
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario)
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.DIRECCION, self.usuario)
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado, Cotizacion.EstadoCotizacion.APROBADA)
        self.assertEqual(self.cotizacion.revisiones_autorizacion.count(), 3)

    def test_correccion_conserva_snapshots_inmutables(self):
        _, correccion = solicitar_correccion(
            self.cotizacion.pk,
            RevisionCotizacion.Etapa.VENTAS,
            self.usuario,
            "Ajustar concepto comercial",
        )
        antes = correccion.snapshot_antes
        self.cotizacion.asunto = "Asunto corregido"
        self.cotizacion.save(update_fields=["asunto"])
        cotizacion, _ = reenviar_cotizacion_corregida(self.cotizacion.pk, self.cotizador)
        correccion.refresh_from_db()
        self.assertEqual(correccion.snapshot_antes, antes)
        self.assertEqual(correccion.snapshot_despues["asunto"], "Asunto corregido")
        self.assertEqual(correccion.estado, CorreccionCotizacion.Estado.ATENDIDA)
        self.assertEqual(cotizacion.estado, Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS)

    def test_varias_correcciones_tienen_consecutivo_independiente(self):
        _, primera = solicitar_correccion(self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario, "Primera")
        reenviar_cotizacion_corregida(self.cotizacion.pk, self.cotizador)
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
        self.cotizacion.save(update_fields=["estado"])
        _, segunda = solicitar_correccion(self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario, "Segunda")
        self.assertEqual((primera.numero, segunda.numero), (1, 2))
        self.assertNotEqual(primera.snapshot_antes, {})
        self.assertNotEqual(segunda.snapshot_antes, {})

    def test_correccion_proyectos_retorna_solo_a_proyectos(self):
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario)
        _, correccion = solicitar_correccion(
            self.cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario, "Ajuste técnico"
        )
        cotizacion, correccion = reenviar_cotizacion_corregida(self.cotizacion.pk, self.cotizador)
        self.assertEqual(cotizacion.estado, Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS)
        self.assertEqual(correccion.estado, CorreccionCotizacion.Estado.ATENDIDA)
        self.assertEqual(
            cotizacion.revisiones_autorizacion.filter(
                etapa=RevisionCotizacion.Etapa.VENTAS,
                decision=RevisionCotizacion.Decision.APROBADA,
            ).count(),
            1,
        )
        aprobar_revision(cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario)
        cotizacion.refresh_from_db()
        self.assertEqual(cotizacion.estado, Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION)
        self.assertEqual(
            cotizacion.revisiones_autorizacion.filter(
                etapa=RevisionCotizacion.Etapa.PROYECTOS,
                decision=RevisionCotizacion.Decision.APROBADA,
            ).latest("pk").ciclo,
            2,
        )

    def test_correccion_direccion_retorna_solo_a_direccion_y_finaliza(self):
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario)
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario)
        _, correccion = solicitar_correccion(
            self.cotizacion.pk, RevisionCotizacion.Etapa.DIRECCION, self.usuario, "Ajuste financiero"
        )
        cotizacion, _ = reenviar_cotizacion_corregida(self.cotizacion.pk, self.cotizador)
        self.assertEqual(cotizacion.estado, Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION)
        aprobar_revision(cotizacion.pk, RevisionCotizacion.Etapa.DIRECCION, self.usuario)
        cotizacion.refresh_from_db()
        correccion.refresh_from_db()
        self.assertEqual(cotizacion.estado, Cotizacion.EstadoCotizacion.APROBADA)
        self.assertTrue(correccion.snapshot_despues)
        self.assertEqual(cotizacion.revisiones_autorizacion.count(), 4)

    def test_etapa_retorno_no_proviene_del_cliente(self):
        aprobar_revision(self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario)
        solicitar_correccion(
            self.cotizacion.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario, "Ajuste técnico"
        )
        cotizacion, _ = reenviar_cotizacion_corregida(self.cotizacion.pk, self.cotizador)
        self.assertEqual(cotizacion.estado, Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS)

    def test_usuario_no_autorizado_no_puede_reenviar(self):
        intruso = get_user_model().objects.create_user(username="intruso")
        solicitar_correccion(
            self.cotizacion.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario, "Ajuste"
        )
        with self.assertRaises(ValidationError):
            reenviar_cotizacion_corregida(self.cotizacion.pk, intruso)

    def test_presentacion_detecta_cambios_comerciales_sin_ids_tecnicos(self):
        antes = {
            "cotizacion_id": self.cotizacion.pk, "folio": self.cotizacion.folio,
            "version": 1, "estado": "CORRECCION_SOLICITADA",
            "cliente": {"id": self.cliente.pk, "nombre": "Cliente histórico"},
            "expediente": {"id": self.expediente.pk, "folio": self.expediente.folio},
            "asunto": "Equipo original", "condicion_pago": "CONTADO",
            "subtotal": "850.00", "iva": "136.00", "total": "986.00",
            "partidas": [{"id": 10, "partida": 1, "producto": "Switch Grandstream", "descripcion": "Modelo X", "cantidad": "1", "unidad": "PZA", "precio_unitario": "850.00", "importe": "850.00"}],
        }
        despues = {
            **antes, "asunto": "Equipo corregido", "subtotal": "1840.00", "iva": "294.40", "total": "2134.40",
            "partidas": [
                {"id": 10, "partida": 1, "producto": "Switch Hikvision", "descripcion": "Modelo Y", "cantidad": "2", "unidad": "PZA", "precio_unitario": "920.00", "importe": "1840.00"},
                {"id": 11, "partida": 2, "producto": "Videobalun UTP", "descripcion": "", "cantidad": "4", "unidad": "PZA", "precio_unitario": "0", "importe": "0"},
            ],
        }
        correccion = CorreccionCotizacion.objects.create(
            cotizacion=self.cotizacion, numero=1, etapa_origen=RevisionCotizacion.Etapa.PROYECTOS,
            solicitada_por=self.usuario, motivo="Cambiar equipo", estado=CorreccionCotizacion.Estado.ATENDIDA,
            snapshot_antes=antes, snapshot_despues=despues,
        )
        presentada = presentar_correccion(correccion)
        resumen = " ".join(item["detalle"] for item in presentada["resumen"])
        self.assertIn("1 → 2", resumen)
        self.assertIn("Switch Grandstream", resumen)
        self.assertIn("Switch Hikvision", resumen)
        self.assertTrue(any("agregada" in item["titulo"] for item in presentada["resumen"]))
        self.assertNotIn("cotizacion_id", presentada["antes"])

    def test_detalle_renderiza_snapshots_y_no_json_crudo_aun_autorizada(self):
        self.usuario.is_superuser = True
        self.usuario.save(update_fields=["is_superuser"])
        CorreccionCotizacion.objects.create(
            cotizacion=self.cotizacion, numero=1, etapa_origen=RevisionCotizacion.Etapa.DIRECCION,
            solicitada_por=self.usuario, motivo="Ajustar margen", estado=CorreccionCotizacion.Estado.ATENDIDA,
            snapshot_antes={"folio": "HIST-ANTES", "cliente": {"nombre": "Cliente anterior"}, "expediente": {"folio": "EXP-A"}, "partidas": [], "total": "100.00"},
            snapshot_despues={"folio": "HIST-DESPUES", "cliente": {"nombre": "Cliente posterior"}, "expediente": {"folio": "EXP-A"}, "partidas": [], "total": "120.00"},
        )
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.APROBADA
        self.cotizacion.asunto = "Dato actual que no sustituye snapshot"
        self.cotizacion.save(update_fields=["estado", "asunto"])
        self.client.force_login(self.usuario)
        respuesta = self.client.get(f"/ventas/cotizaciones/{self.cotizacion.pk}/?embed=1")
        self.assertContains(respuesta, "Antes de la corrección")
        self.assertContains(respuesta, "HIST-ANTES")
        self.assertContains(respuesta, "HIST-DESPUES")
        self.assertContains(respuesta, "Ajustar margen")
        self.assertNotContains(respuesta, "&#x27;cotizacion_id&#x27;")
