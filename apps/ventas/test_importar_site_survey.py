from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
import json
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    PrecioProductoCotizable,
    ProductoCotizable,
    SiteSurveyEntrada,
)
from apps.sistema.models import EventoOperativo
from apps.ventas.services.propuestas_site_survey import presentar_propuestas
from apps.ventas.views import construir_sugerencias_desde_site_survey


@override_settings(SITE_SURVEY_IMPORT_MAX_BYTES=2048)
class ImportarSiteSurveyArchivoTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="sipres-site-survey-test-")
        self.override_media = override_settings(MEDIA_ROOT=self.media_root)
        self.override_media.enable()
        self.addCleanup(self.override_media.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)
        self.editor = get_user_model().objects.create_superuser(
            username="editor-importacion-site-survey", password="prueba"
        )
        self.sin_permiso = get_user_model().objects.create_user(
            username="lector-importacion-site-survey", password="prueba"
        )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente ficticio")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio ficticio",
            requiere_site_survey=True,
            estado=ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente,
            expediente=self.expediente,
            asunto="Cotización ficticia",
            creada_por=self.editor,
        )
        self.url = reverse("ventas:site_survey_importar_archivo")
        self.client.force_login(self.editor)

    def payload(self, folio="SS-FICTICIO-001"):
        return {
            "sistema_origen": "SISTEMA-FICTICIO",
            "folio_externo": folio,
            "titulo_proyecto": "Proyecto ficticio",
            "cliente": {
                "nombre": "Cliente ficticio",
                "direccion": "Dirección ficticia",
            },
            "levantamiento": {
                "descripcion": "Levantamiento ficticio",
                "materiales_sugeridos": "2 PZA Equipo ficticio",
            },
            "propuestas": [],
        }

    def archivo(self, payload=None, contenido=None, nombre="levantamiento.json"):
        if contenido is None:
            contenido = json.dumps(payload or self.payload()).encode("utf-8")
        return SimpleUploadedFile(nombre, contenido, content_type="application/json")

    def importar(self, payload=None, contenido=None, nombre="levantamiento.json", **datos):
        return self.client.post(
            self.url,
            {"archivo": self.archivo(payload, contenido, nombre), **datos},
        )

    def test_importa_sin_expediente_ni_cotizacion_y_no_crea_partidas(self):
        existente = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=1,
            descripcion="Partida previa",
            cantidad=1,
            costo_unitario=10,
        )
        respuesta = self.importar()
        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get()
        self.assertEqual(site_survey.origen, SiteSurveyEntrada.Origen.MANUAL)
        self.assertIsNone(site_survey.cotizacion)
        self.assertIsNone(site_survey.expediente)
        self.assertIsNone(site_survey.cliente_vinculado)
        self.assertTrue(site_survey.archivo_original.name.endswith(".json"))
        self.assertEqual(list(self.cotizacion.detalles.all()), [existente])
        self.assertEqual(
            respuesta.json()["redirect_url"],
            reverse("ventas:site_survey_detail", args=[site_survey.pk]),
        )
        listado = self.client.get(reverse("ventas:site_surveys_index"))
        detalle = self.client.get(reverse("ventas:site_survey_detail", args=[site_survey.pk]))
        self.assertContains(listado, site_survey.folio_externo)
        self.assertContains(detalle, site_survey.titulo_proyecto)

    def test_vincula_expediente_existente_solo_cuando_el_folio_es_valido(self):
        payload = self.payload("SS-CON-EXPEDIENTE")
        payload["expediente_sipres_folio"] = self.expediente.folio
        self.assertEqual(self.importar(payload=payload).status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get()
        self.assertEqual(site_survey.expediente, self.expediente)
        self.assertEqual(site_survey.cliente_vinculado, self.cliente)
        self.assertIsNone(site_survey.cotizacion)

        payload = self.payload("SS-EXPEDIENTE-INEXISTENTE")
        payload["expediente_sipres_folio"] = "EXP-INEXISTENTE"
        self.assertEqual(self.importar(payload=payload).status_code, 409)
        self.assertEqual(SiteSurveyEntrada.objects.count(), 1)

    def test_importa_sin_referencia_y_vincula_expediente_confirmado(self):
        payload = self.payload("SS-SELECCION-MANUAL")

        respuesta = self.importar(
            payload=payload,
            expediente=self.expediente.pk,
            confirmar_vinculacion="on",
        )

        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get(folio_externo="SS-SELECCION-MANUAL")
        self.expediente.refresh_from_db()
        self.assertEqual(site_survey.expediente, self.expediente)
        self.assertEqual(site_survey.cliente_vinculado, self.cliente)
        self.assertNotIn("expediente_sipres_folio", site_survey.datos_originales_json)
        self.assertEqual(
            self.expediente.estado,
            ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO,
        )
        evento = EventoOperativo.objects.get(accion="SITE_SURVEY_VINCULADO_EXPEDIENTE")
        self.assertEqual(evento.actor_usuario, self.editor)
        self.assertEqual(evento.referencias["expediente_nuevo_id"], self.expediente.pk)
        self.assertEqual(evento.metadatos["origen_referencia"], "SELECCION_MANUAL")

    def test_exige_confirmacion_para_seleccion_manual(self):
        respuesta = self.importar(payload=self.payload(), expediente=self.expediente.pk)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("confirmar_vinculacion", respuesta.json()["errors"])
        self.assertFalse(SiteSurveyEntrada.objects.exists())

    def test_rechaza_discrepancia_entre_json_y_seleccion(self):
        otro_cliente = Cliente.objects.create(nombre_comercial="Otro cliente")
        otro_expediente = ExpedienteServicio.objects.create(
            cliente=otro_cliente,
            descripcion_solicitud="Otro servicio",
            requiere_site_survey=True,
            estado=ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
        )
        payload = self.payload("SS-DISCREPANCIA")
        payload["expediente_sipres_folio"] = self.expediente.folio

        respuesta = self.importar(
            payload=payload,
            expediente=otro_expediente.pk,
            confirmar_vinculacion="on",
        )

        self.assertEqual(respuesta.status_code, 409)
        self.assertFalse(SiteSurveyEntrada.objects.exists())

    def test_reimportacion_identica_puede_vincular_un_registro_sin_expediente(self):
        payload = self.payload("SS-VINCULO-POSTERIOR")
        self.assertEqual(self.importar(payload=payload).status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get()
        self.assertIsNone(site_survey.expediente_id)

        respuesta = self.importar(
            payload=payload,
            expediente=self.expediente.pk,
            confirmar_vinculacion="on",
        )

        self.assertEqual(respuesta.status_code, 200)
        site_survey.refresh_from_db()
        self.assertEqual(site_survey.expediente, self.expediente)
        self.assertEqual(SiteSurveyEntrada.objects.count(), 1)

    def test_rechaza_reasignar_site_survey_a_otro_expediente(self):
        payload = self.payload("SS-NO-REASIGNAR")
        self.assertEqual(
            self.importar(
                payload=payload,
                expediente=self.expediente.pk,
                confirmar_vinculacion="on",
            ).status_code,
            201,
        )
        otro_cliente = Cliente.objects.create(nombre_comercial="Cliente alterno")
        otro_expediente = ExpedienteServicio.objects.create(
            cliente=otro_cliente,
            descripcion_solicitud="Servicio alterno",
            requiere_site_survey=True,
            estado=ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
        )

        respuesta = self.importar(
            payload=payload,
            expediente=otro_expediente.pk,
            confirmar_vinculacion="on",
        )

        self.assertEqual(respuesta.status_code, 409)
        site_survey = SiteSurveyEntrada.objects.get()
        self.assertEqual(site_survey.expediente, self.expediente)

    def test_rechaza_expediente_cerrado_o_no_elegible(self):
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado"])
        payload = self.payload("SS-EXPEDIENTE-CERRADO")
        payload["expediente_sipres_folio"] = self.expediente.folio

        respuesta = self.importar(payload=payload)

        self.assertEqual(respuesta.status_code, 409)
        self.assertFalse(SiteSurveyEntrada.objects.exists())

    def test_revision_de_vinculo_manual_habilita_expediente_para_cotizar(self):
        respuesta = self.importar(
            payload=self.payload("SS-FLUJO-MANUAL"),
            expediente=self.expediente.pk,
            confirmar_vinculacion="on",
        )
        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get()

        revision = self.client.post(
            reverse("ventas:site_survey_marcar_revisado", args=[site_survey.pk])
        )

        self.assertEqual(revision.status_code, 302)
        site_survey.refresh_from_db()
        self.expediente.refresh_from_db()
        self.assertIsNotNone(site_survey.fecha_revision)
        self.assertFalse(self.expediente.requiere_site_survey)
        self.assertEqual(
            self.expediente.estado,
            ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        )

    def test_rechaza_archivo_vacio_json_invalido_utf8_y_raiz_inesperada(self):
        casos = (
            (b"", "vacío"),
            (b"{invalido", "no es válido"),
            (b"\xff\xfe", "UTF-8"),
            (b"[]", "contrato"),
        )
        for indice, (contenido, mensaje) in enumerate(casos):
            with self.subTest(indice=indice):
                respuesta = self.importar(contenido=contenido)
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn(mensaje, respuesta.json()["message"])
        self.assertFalse(SiteSurveyEntrada.objects.exists())

    def test_rechaza_campos_faltantes_y_estructuras_invalidas(self):
        respuesta = self.importar(payload={"cliente": []})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("folio_externo", respuesta.json()["errors"])
        payload = self.payload("SS-ESTRUCTURA")
        payload["propuestas"] = 123
        respuesta = self.importar(payload=payload)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("propuestas", respuesta.json()["errors"])
        payload = self.payload("SS-CANTIDAD-INVALIDA")
        payload["propuestas"] = [{"descripcion": "Equipo ficticio", "cantidad": -1}]
        respuesta = self.importar(payload=payload)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("propuestas.0.cantidad", respuesta.json()["errors"])

    def test_protege_autenticacion_permiso_y_tamano(self):
        self.client.logout()
        self.assertEqual(self.importar().status_code, 302)
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.importar().status_code, 403)
        self.client.force_login(self.editor)
        self.assertEqual(self.importar(contenido=b" " * 2049).status_code, 413)
        self.assertFalse(SiteSurveyEntrada.objects.exists())

    def test_reimportacion_identica_es_idempotente_y_diferente_es_conflicto(self):
        payload = self.payload()
        self.assertEqual(self.importar(payload=payload).status_code, 201)
        segunda = self.importar(payload=payload)
        self.assertEqual(segunda.status_code, 200)
        self.assertFalse(segunda.json()["created"])
        cambiado = self.payload()
        cambiado["levantamiento"]["materiales_sugeridos"] = "3 PZA Equipo ficticio"
        conflicto = self.importar(payload=cambiado)
        self.assertEqual(conflicto.status_code, 409)
        self.assertEqual(SiteSurveyEntrada.objects.count(), 1)

    def test_boton_esta_en_site_surveys_y_no_en_cotizacion(self):
        listado = self.client.get(reverse("ventas:site_surveys_index"))
        detalle_cotizacion = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        self.assertContains(listado, "Importar Site Survey")
        self.assertContains(listado, reverse("ventas:site_survey_importar_archivo"))
        self.assertNotContains(detalle_cotizacion, "Importar Site Survey")

    def test_conserva_mismo_texto_con_cantidades_distintas_y_deduplica_identico(self):
        payload = self.payload("SS-CANTIDADES")
        payload["levantamiento"]["materiales_sugeridos"] = "2 PZA Equipo ficticio"
        payload["propuestas"] = [
            {"descripcion": "Equipo ficticio", "cantidad": 2, "unidad": "PZA"},
            {"descripcion": "Equipo ficticio", "cantidad": 3, "unidad": "PZA"},
        ]
        self.assertEqual(self.importar(payload=payload).status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get()
        sugerencias = construir_sugerencias_desde_site_survey(site_survey)
        self.assertEqual(len(sugerencias), 2)
        self.assertEqual({item["cantidad"] for item in sugerencias}, {Decimal("2"), Decimal("3")})

    def test_incorporacion_selectiva_recalcula_totales(self):
        payload = self.payload("SS-TOTALES")
        self.importar(payload=payload)
        site_survey = SiteSurveyEntrada.objects.get()
        site_survey.cotizacion = self.cotizacion
        site_survey.expediente = self.expediente
        site_survey.cliente_vinculado = self.cliente
        site_survey.save(update_fields=["cotizacion", "expediente", "cliente_vinculado"])
        producto = ProductoCotizable.objects.create(
            nombre="Equipo ficticio",
            descripcion_cotizacion="Equipo ficticio",
            unidad_cotizacion="PZA",
        )
        PrecioProductoCotizable.objects.create(
            producto=producto, costo=Decimal("100.00"), precio_unitario=Decimal("135.00")
        )
        propuestas = presentar_propuestas(
            site_survey=site_survey,
            cotizacion=self.cotizacion,
            sugerencias=construir_sugerencias_desde_site_survey(site_survey),
        )
        respuesta = self.client.post(
            reverse("ventas:site_survey_agregar_sugerencia_cotizacion", args=[site_survey.pk]),
            {
                "cotizacion_id": self.cotizacion.pk,
                "clave": propuestas[0]["clave"],
                "producto_id": producto.pk,
                "cantidad": "2",
                "unidad": "PZA",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.detalles.count(), 1)
        self.assertEqual(self.cotizacion.subtotal, Decimal("270.00"))
        self.assertEqual(self.cotizacion.iva, Decimal("43.20"))
        self.assertEqual(self.cotizacion.total, Decimal("313.20"))
