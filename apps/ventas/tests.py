from unittest.mock import patch
import json
from decimal import Decimal

from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.ventas.models import (
    Cliente,
    ContactoCliente,
    Cotizacion,
    CotizacionDetalle,
    ControlAnticipoCotizacion,
    ExpedienteServicio,
    DireccionCliente,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.ventas.views import generar_requisicion_material_desde_cotizacion
from apps.ventas.forms import ClienteForm, ExpedienteServicioForm
from apps.ventas.services.responsables import (
    obtener_cotizadores_ventas,
    obtener_responsable_ventas_fijo,
)
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.ventas.services.flujo_expediente import (
    validar_expediente_para_cotizar,
    marcar_expediente_cotizado,
)


@override_settings(SITE_SURVEY_API_KEY="clave-prueba")
class TransicionesFlujoVentasTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-flujo", password="prueba", email="admin@example.com",
        )
        rol = RolSistema.objects.create(
            nombre="Cotizador flujo", area="VENTAS", jerarquia="OPERATIVO_AREA",
        )
        self.cotizador = get_user_model().objects.create_user(username="cotizador-flujo")
        PerfilUsuarioSistema.objects.create(usuario=self.cotizador, rol=rol)
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente flujo")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente, descripcion_solicitud="Servicio de prueba",
            requiere_site_survey=False, site_survey_externo_id="SS-FLUJO",
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            cotizador_responsable=self.cotizador,
        )
        self.site = SiteSurveyEntrada.objects.create(
            sistema_origen="pruebas", folio_externo="SS-FLUJO",
            titulo_proyecto="Proyecto", cliente_nombre="Cliente",
            cliente_direccion="Sitio", expediente=self.expediente,
            cliente_vinculado=self.cliente, fecha_revision=timezone.now(),
            estado=SiteSurveyEntrada.Estado.EXPEDIENTE_CREADO,
        )
        self.client.force_login(self.usuario)

    def rutas_creacion(self):
        return [
            reverse("ventas:cotizacion_create", args=[self.expediente.pk]),
            reverse("ventas:site_survey_crear_cotizacion", args=[self.site.pk]),
        ]

    def test_ambas_rutas_exigen_cotizador_vigente(self):
        self.cotizador.is_active = False
        self.cotizador.save(update_fields=["is_active"])
        for ruta in self.rutas_creacion():
            for metodo in (self.client.get, self.client.post):
                with self.subTest(ruta=ruta, metodo=metodo.__name__):
                    self.assertEqual(metodo(ruta).status_code, 302)
        self.assertFalse(Cotizacion.objects.exists())

    def test_ambas_rutas_bloquean_levantamiento_pendiente(self):
        self.expediente.requiere_site_survey = True
        self.expediente.save(update_fields=["requiere_site_survey"])
        for ruta in self.rutas_creacion():
            for metodo in (self.client.get, self.client.post):
                self.assertEqual(metodo(ruta).status_code, 302)
        self.assertFalse(Cotizacion.objects.exists())

    def test_ambas_rutas_permiten_expediente_validado(self):
        for ruta in self.rutas_creacion():
            self.assertEqual(self.client.get(ruta).status_code, 200)

    def test_bloquea_expedientes_terminales_y_folio_ausente(self):
        for estado in ("CERRADO", "CANCELADO"):
            self.expediente.estado = estado
            with self.assertRaises(ValidationError):
                validar_expediente_para_cotizar(self.expediente)
        self.expediente.estado = "LISTO_PARA_COTIZAR"
        self.expediente.site_survey_externo_id = ""
        with self.assertRaises(ValidationError):
            validar_expediente_para_cotizar(self.expediente)

    def test_cotizacion_adicional_no_retrocede_operacion(self):
        self.expediente.estado = "LISTO_PARA_OPERACION"
        self.expediente.save(update_fields=["estado"])
        validar_expediente_para_cotizar(self.expediente)
        marcar_expediente_cotizado(self.expediente)
        self.expediente.refresh_from_db()
        self.assertEqual(self.expediente.estado, "LISTO_PARA_OPERACION")

    def test_revisar_nuevamente_conserva_estado_y_auditoria(self):
        fecha = self.site.fecha_revision
        self.expediente.estado = "COTIZADO"
        self.expediente.save(update_fields=["estado"])
        self.client.post(reverse("ventas:site_survey_marcar_revisado", args=[self.site.pk]))
        self.site.refresh_from_db()
        self.expediente.refresh_from_db()
        self.assertEqual(self.site.estado, "EXPEDIENTE_CREADO")
        self.assertEqual(self.site.fecha_revision, fecha)
        self.assertEqual(self.expediente.estado, "COTIZADO")

    def test_primera_revision_de_otro_site_no_retrocede_operacion(self):
        self.site.fecha_revision = None
        self.site.estado = "RECIBIDO"
        self.site.save(update_fields=["fecha_revision", "estado"])
        self.expediente.estado = "LISTO_PARA_OPERACION"
        self.expediente.save(update_fields=["estado"])
        self.client.post(reverse("ventas:site_survey_marcar_revisado", args=[self.site.pk]))
        self.expediente.refresh_from_db()
        self.site.refresh_from_db()
        self.assertEqual(self.expediente.estado, "LISTO_PARA_OPERACION")
        self.assertIsNotNone(self.site.fecha_revision)

    def test_api_conserva_expediente_avanzado_y_reintento_no_duplica(self):
        self.expediente.estado = "CERRADO"
        self.expediente.save(update_fields=["estado"])
        payload = {
            "sistema_origen": "pruebas", "folio_externo": "SS-NUEVO",
            "expediente_sipres_folio": self.expediente.folio,
            "titulo_proyecto": "Otro levantamiento",
            "cliente": {"nombre": "Cliente", "direccion": "Sitio"},
            "levantamiento": {"descripcion": "Descripción", "materiales_sugeridos": "Cable"},
        }
        for esperado in (201, 200):
            respuesta = self.client.post(
                "/api/site-surveys/recibir/", data=json.dumps(payload),
                content_type="application/json", HTTP_X_SIPRES_API_KEY="clave-prueba",
            )
            self.assertEqual(respuesta.status_code, esperado)
        self.expediente.refresh_from_db()
        self.assertEqual(self.expediente.estado, "CERRADO")
        self.assertEqual(self.expediente.site_survey_externo_id, "SS-FLUJO")
        self.assertEqual(self.expediente.cotizador_responsable, self.cotizador)
        self.assertEqual(SiteSurveyEntrada.objects.filter(folio_externo="SS-NUEVO").count(), 1)

    def test_reenviar_requisicion_conserva_cierre_fechas_y_partidas(self):
        cotizacion = Cotizacion.objects.create(
            expediente=self.expediente, cliente=self.cliente,
            asunto="Cotización", estado="ACEPTADA", fecha_envio_proyectos=timezone.now(),
        )
        requisicion, _ = generar_requisicion_material_desde_cotizacion(cotizacion)
        fecha = timezone.now()
        requisicion.estado = "COMPLETA"
        requisicion.fecha_envio_almacen = fecha
        requisicion.resultado_almacen_enviado = True
        requisicion.proyectos_reviso_resultado_almacen = True
        requisicion.save()
        self.expediente.estado = "LISTO_PARA_OPERACION"
        self.expediente.save(update_fields=["estado"])
        for _ in range(2):
            respuesta = self.client.post(reverse(
                "ventas:cotizacion_generar_requisicion_material", args=[cotizacion.pk],
            ))
            self.assertEqual(respuesta.status_code, 302)
        requisicion.refresh_from_db()
        self.expediente.refresh_from_db()
        self.assertEqual(requisicion.estado, "COMPLETA")
        self.assertEqual(requisicion.fecha_envio_almacen, fecha)
        self.assertTrue(requisicion.proyectos_reviso_resultado_almacen)
        self.assertTrue(requisicion.resultado_almacen_enviado)
        self.assertEqual(self.expediente.estado, "LISTO_PARA_OPERACION")
        self.assertEqual(RequisicionMaterialVenta.objects.count(), 1)

    def test_ventas_entrega_a_proyectos_solo_con_pago_habilitado_y_sin_duplicar(self):
        cotizacion = Cotizacion.objects.create(
            expediente=self.expediente, cliente=self.cliente,
            asunto="Cotización para Proyectos", estado="ACEPTADA",
        )
        url = reverse("ventas:cotizacion_enviar_proyectos", args=[cotizacion.pk])
        self.client.post(url)
        cotizacion.refresh_from_db()
        self.assertIsNone(cotizacion.fecha_envio_proyectos)
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        )
        self.client.post(url)
        cotizacion.refresh_from_db()
        fecha = cotizacion.fecha_envio_proyectos
        self.assertIsNotNone(fecha)
        self.assertEqual(cotizacion.enviada_proyectos_por, self.usuario)
        self.client.post(url)
        cotizacion.refresh_from_db()
        self.assertEqual(cotizacion.fecha_envio_proyectos, fecha)

    def test_proyectos_no_genera_requisicion_sin_entrega_formal_de_ventas(self):
        cotizacion = Cotizacion.objects.create(
            expediente=self.expediente, cliente=self.cliente,
            asunto="Sin entrega", estado="ACEPTADA",
        )
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        )
        self.client.post(reverse("ventas:cotizacion_generar_requisicion_material", args=[cotizacion.pk]))
        self.assertFalse(RequisicionMaterialVenta.objects.filter(cotizacion=cotizacion).exists())

    def test_detalle_cotizacion_regresa_a_bandeja_que_lo_abrio(self):
        cotizacion = Cotizacion.objects.create(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización abierta desde Proyectos",
            estado="ACEPTADA",
        )

        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[cotizacion.pk]),
            {"embed": "1", "origen": "proyectos_aprobadas"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            reverse("ventas:proyectos_cotizaciones_aprobadas") + "?embed=1",
        )
        self.assertContains(
            respuesta,
            "Volver a cotizaciones aprobadas de Proyectos",
        )

        respuesta_expediente = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk]),
            {
                "embed": "1",
                "origen": "cotizacion",
                "cotizacion_id": str(cotizacion.pk),
                "cotizacion_origen": "proyectos_aprobadas",
            },
        )
        self.assertContains(
            respuesta_expediente,
            reverse("ventas:cotizacion_detail", args=[cotizacion.pk])
            + "?embed=1&origen=proyectos_aprobadas",
        )
        self.assertContains(respuesta_expediente, "Volver a cotización")

    def test_origen_contextual_invalido_no_rompe_detalle_expediente(self):
        respuesta = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk]),
            {
                "embed": "1",
                "origen": "cotizacion",
                "cotizacion_id": "no-es-id",
                "cotizacion_origen": "desconocido",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Volver a expedientes")


class GeneracionRequisicionTests(TestCase):
    def setUp(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente requisición")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de requisición atómica",
        )
        self.cotizacion = Cotizacion.objects.create(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización requisición",
        )
        for partida in (1, 2):
            CotizacionDetalle.objects.create(
                cotizacion=self.cotizacion,
                partida=partida,
                tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
                descripcion=f"Material {partida}",
            )

    def test_reintento_no_duplica_requisicion_ni_partidas(self):
        requisicion, creada = generar_requisicion_material_desde_cotizacion(
            self.cotizacion,
        )
        misma_requisicion, creada_de_nuevo = (
            generar_requisicion_material_desde_cotizacion(self.cotizacion)
        )

        self.assertTrue(creada)
        self.assertFalse(creada_de_nuevo)
        self.assertEqual(requisicion.pk, misma_requisicion.pk)
        self.assertEqual(RequisicionMaterialVenta.objects.count(), 1)
        self.assertEqual(requisicion.detalles.count(), 2)

    def test_error_intermedio_revierte_requisicion_y_partidas(self):
        crear_original = RequisicionMaterialVentaDetalle.objects.create
        llamadas = 0

        def crear_con_error(**kwargs):
            nonlocal llamadas
            llamadas += 1
            if llamadas == 2:
                raise RuntimeError("Error simulado en segunda partida")
            return crear_original(**kwargs)

        with patch.object(
            RequisicionMaterialVentaDetalle.objects,
            "create",
            side_effect=crear_con_error,
        ):
            with self.assertRaises(RuntimeError):
                generar_requisicion_material_desde_cotizacion(self.cotizacion)

        self.assertFalse(
            RequisicionMaterialVenta.objects.filter(
                cotizacion=self.cotizacion,
            ).exists()
        )
        self.assertEqual(RequisicionMaterialVentaDetalle.objects.count(), 0)


@override_settings(SITE_SURVEY_API_KEY="clave-prueba")
class SiteSurveyInstaladoresApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        area = Area.objects.create(nombre="Técnicos")
        puesto = Puesto.objects.create(nombre="Operativo de área")
        cls.tecnico = Trabajador.objects.create(
            nombre="Osvaldo",
            apellido_paterno="Montano",
            apellido_materno="Escudero",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="TEST000101HVZRRS02",
            rfc="TEST000101AA2",
            area=area,
            puesto=puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )

    def _payload(self, folio):
        return {
            "sistema_origen": "pruebas",
            "folio_externo": folio,
            "titulo_proyecto": "Proyecto API",
            "cliente": {"nombre": "Cliente API", "direccion": "Dirección"},
            "levantamiento": {"descripcion": "Descripción", "materiales_sugeridos": "Cable"},
        }

    def test_api_guarda_lista_y_vincula_por_id(self):
        payload = self._payload("SS-INST-001")
        payload["personal"] = {
            "instaladores": [{"trabajador_id": self.tecnico.pk, "nombre": self.tecnico.nombre_completo}]
        }
        respuesta = self.client.post(
            "/api/site-surveys/recibir/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_SIPRES_API_KEY="clave-prueba",
        )
        self.assertEqual(respuesta.status_code, 201)
        asignacion = SiteSurveyInstaladorAsignado.objects.get()
        self.assertEqual(asignacion.trabajador, self.tecnico)

    def test_api_legacy_vincula_nombre_exacto(self):
        payload = self._payload("SS-INST-002")
        payload["personal"] = {"tecnico_nombre": self.tecnico.nombre_completo}
        respuesta = self.client.post(
            "/api/site-surveys/recibir/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_SIPRES_API_KEY="clave-prueba",
        )
        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get(folio_externo="SS-INST-002")
        self.assertEqual(site_survey.instaladores_asignados.get().trabajador, self.tecnico)

    def test_api_vincula_expediente_solicitante(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente desde asistente")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Servicio que requiere levantamiento",
            requiere_site_survey=True,
            estado=ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
        )
        payload = self._payload("SS-VINCULADO-001")
        payload["expediente_sipres_folio"] = expediente.folio
        payload["ubicacion_gps"] = {"lat": "19.54321000", "lng": "-96.91234500"}

        respuesta = self.client.post(
            "/api/site-surveys/recibir/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_SIPRES_API_KEY="clave-prueba",
        )

        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get(folio_externo="SS-VINCULADO-001")
        expediente.refresh_from_db()
        self.assertEqual(site_survey.expediente, expediente)
        self.assertEqual(site_survey.cliente_vinculado, cliente)
        self.assertEqual(site_survey.lat, Decimal("19.54321000"))
        self.assertEqual(
            expediente.estado,
            ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO,
        )


class ExpedienteAsistenteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.rol_jefa = RolSistema.objects.create(
            nombre="Ventas - Jefa",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_operativo = RolSistema.objects.create(
            nombre="Ventas - Operativo",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.jefa = User.objects.create_user(username="jefa.ventas")
        cls.cotizador = User.objects.create_user(username="cotizador.ventas")
        PerfilUsuarioSistema.objects.create(usuario=cls.jefa, rol=cls.rol_jefa)
        PerfilUsuarioSistema.objects.create(usuario=cls.cotizador, rol=cls.rol_operativo)

    def test_responsable_es_la_unica_jefatura(self):
        self.assertEqual(obtener_responsable_ventas_fijo(), self.jefa)

    def test_cotizadores_excluyen_jefatura(self):
        self.assertEqual(list(obtener_cotizadores_ventas()), [self.cotizador])

    def test_formulario_incluye_pregunta_de_site_survey(self):
        self.assertIn("requiere_site_survey", ExpedienteServicioForm().fields)

    def test_alta_guiada_exige_contacto_y_direccion(self):
        form = ClienteForm(
            data={
                "nombre_comercial": "Cliente incompleto",
                "tipo_cliente": Cliente.TipoCliente.NUEVO,
                "activo": True,
            },
            requerir_datos_expediente=True,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("contacto_nombre", form.errors)
        self.assertIn("direccion_servicio", form.errors)

    def test_expediente_rechaza_cliente_sin_relaciones(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente incompleto")
        form = ExpedienteServicioForm(data={
            "cliente": cliente.pk,
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
            "descripcion_solicitud": "Solicitud",
            "requiere_site_survey": True,
            "activo": True,
        })
        self.assertFalse(form.is_valid())
        self.assertIn("contacto activo", str(form.errors))
        self.assertIn("dirección activa de servicio", str(form.errors))

    def test_expediente_acepta_cliente_completo(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente completo")
        contacto = ContactoCliente.objects.create(
            cliente=cliente,
            nombre="Contacto",
            principal=True,
        )
        direccion = DireccionCliente.objects.create(
            cliente=cliente,
            tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio",
            direccion="Dirección de prueba",
            principal=True,
        )
        form = ExpedienteServicioForm(data={
            "cliente": cliente.pk,
            "contacto": contacto.pk,
            "direccion_servicio": direccion.pk,
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
            "descripcion_solicitud": "Solicitud",
            "requiere_site_survey": True,
            "cotizador_responsable": self.cotizador.pk,
            "activo": True,
        })
        self.assertTrue(form.is_valid(), form.errors)

# Create your tests here.
