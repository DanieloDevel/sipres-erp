import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.sistema.models import EventoOperativo, ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import Cliente, ExpedienteServicio, SiteSurveyEntrada
from apps.ventas.services.bandeja_cotizador import (
    es_coordinacion_ventas, es_jefatura_ventas, puede_gestionar_site_surveys,
)


class AsignacionSiteSurveysTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.coordinacion = User.objects.create_user("coordinacion-ss", password="test", first_name="Coordinación")
        cls.cotizador_a = User.objects.create_user("cotizador-a-ss", password="test", first_name="Cotizador", last_name="A")
        cls.cotizador_b = User.objects.create_user("cotizador-b-ss", password="test", first_name="Cotizador", last_name="B")
        cls.ajeno = User.objects.create_user("ajeno-ss", password="test")
        modulo, _ = ModuloSistema.objects.get_or_create(clave="VENTAS", defaults={"nombre": "Ventas"})
        roles = {}
        for jerarquia in (RolSistema.Jerarquia.JEFE_AREA, RolSistema.Jerarquia.OPERATIVO_AREA):
            rol, _ = RolSistema.objects.get_or_create(
                area=RolSistema.AreaSistema.VENTAS,
                jerarquia=jerarquia,
                defaults={"nombre": f"Ventas {jerarquia}"},
            )
            roles[jerarquia] = rol
            permiso, _ = PermisoRolModulo.objects.get_or_create(rol=rol, modulo=modulo)
            permiso.puede_ver = permiso.puede_crear = permiso.puede_editar = True
            permiso.save()
        PerfilUsuarioSistema.objects.create(usuario=cls.coordinacion, rol=roles[RolSistema.Jerarquia.JEFE_AREA])
        PerfilUsuarioSistema.objects.create(usuario=cls.cotizador_a, rol=roles[RolSistema.Jerarquia.OPERATIVO_AREA])
        PerfilUsuarioSistema.objects.create(usuario=cls.cotizador_b, rol=roles[RolSistema.Jerarquia.OPERATIVO_AREA])
        cls.rol_jefatura = roles[RolSistema.Jerarquia.JEFE_AREA]

    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="sipres-ss-asignacion-")
        self.media_override = override_settings(MEDIA_ROOT=self.media_root, SITE_SURVEY_IMPORT_MAX_BYTES=4096)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, True)

    @staticmethod
    def crear_survey(folio="SS-ASIGNACION-001", **extra):
        datos = {
            "sistema_origen": "PRUEBA-ASIGNACION",
            "folio_externo": folio,
            "titulo_proyecto": "Proyecto de conectividad ficticio",
            "cliente_nombre": "Cliente ficticio",
            "cliente_direccion": "Dirección ficticia",
        }
        datos.update(extra)
        return SiteSurveyEntrada.objects.create(**datos)

    @staticmethod
    def payload(folio="SS-IMPORTACION-COORD"):
        return {
            "sistema_origen": "PRUEBA-ASIGNACION",
            "folio_externo": folio,
            "titulo_proyecto": "Proyecto ficticio",
            "cliente": {"nombre": "Cliente ficticio", "direccion": "Dirección ficticia"},
            "levantamiento": {"descripcion": "Levantamiento autorizado", "materiales_sugeridos": "1 equipo"},
            "propuestas": [],
        }

    def importar(self, usuario, folio="SS-IMPORTACION-COORD"):
        self.client.force_login(usuario)
        archivo = SimpleUploadedFile(
            "survey.json", json.dumps(self.payload(folio)).encode(), content_type="application/json"
        )
        return self.client.post(reverse("ventas:site_survey_importar_archivo"), {"archivo": archivo})

    def test_coordinacion_importa_sin_expediente(self):
        respuesta = self.importar(self.coordinacion)
        self.assertEqual(respuesta.status_code, 201)
        self.assertIsNone(SiteSurveyEntrada.objects.get().expediente_id)

    def test_operativo_sin_expediente_recibe_json_controlado(self):
        respuesta = self.importar(self.cotizador_a, "SS-OPERATIVO-BLOQUEADO")
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(respuesta.json()["ok"])
        self.assertIn("sin expediente asignado", respuesta.json()["message"])
        self.assertFalse(SiteSurveyEntrada.objects.exists())

    def test_coordinacion_asigna_y_reasigna_con_auditoria(self):
        survey = self.crear_survey()
        self.client.force_login(self.coordinacion)
        url = reverse("ventas:site_survey_asignar_cotizador", args=[survey.pk])
        primera = self.client.post(url, {"cotizador": self.cotizador_a.pk, "comentario": "Primera atención"})
        self.assertEqual(primera.status_code, 200)
        survey.refresh_from_db()
        self.assertEqual(survey.cotizador_asignado, self.cotizador_a)
        self.assertEqual(survey.asignado_por, self.coordinacion)
        self.assertIsNotNone(survey.asignado_en)
        segunda = self.client.post(url, {"cotizador": self.cotizador_b.pk, "comentario": "Cambio de carga"})
        self.assertEqual(segunda.status_code, 200)
        survey.refresh_from_db()
        self.assertEqual(survey.cotizador_asignado, self.cotizador_b)
        eventos = EventoOperativo.objects.filter(accion="SITE_SURVEY_COTIZADOR_ASIGNADO")
        self.assertEqual(eventos.count(), 2)
        self.assertEqual(eventos.order_by("pk").last().referencias["cotizador_anterior_id"], self.cotizador_a.pk)

    def test_reenvio_identico_no_duplica_evento(self):
        survey = self.crear_survey()
        self.client.force_login(self.coordinacion)
        url = reverse("ventas:site_survey_asignar_cotizador", args=[survey.pk])
        self.client.post(url, {"cotizador": self.cotizador_a.pk})
        repetida = self.client.post(url, {"cotizador": self.cotizador_a.pk})
        self.assertEqual(repetida.status_code, 200)
        self.assertFalse(repetida.json()["changed"])
        self.assertEqual(EventoOperativo.objects.filter(accion="SITE_SURVEY_COTIZADOR_ASIGNADO").count(), 1)

    def test_cotizador_ve_solo_sus_asignados(self):
        propio = self.crear_survey("SS-PROPIO", cotizador_asignado=self.cotizador_a)
        ajeno = self.crear_survey("SS-AJENO", cotizador_asignado=self.cotizador_b)
        self.client.force_login(self.cotizador_a)
        lista = self.client.get(reverse("ventas:site_surveys_index"))
        self.assertContains(lista, propio.folio_externo)
        self.assertNotContains(lista, ajeno.folio_externo)
        self.assertEqual(self.client.get(reverse("ventas:site_survey_detail", args=[propio.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("ventas:site_survey_detail", args=[ajeno.pk])).status_code, 403)

    def test_bandeja_presenta_estados_kpis_drawer_y_breadcrumbs(self):
        self.crear_survey("SS-SIN-ASIGNAR")
        self.crear_survey("SS-ASIGNADO", cotizador_asignado=self.cotizador_a)
        self.crear_survey(
            "SS-EN-COTIZACION", cotizador_asignado=self.cotizador_b,
            estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA,
        )
        self.client.force_login(self.coordinacion)
        respuesta = self.client.get(reverse("ventas:site_surveys_index"))
        self.assertEqual(respuesta.context["kpis"]["recibidos"], 3)
        self.assertEqual(respuesta.context["kpis"]["sin_asignar"], 1)
        self.assertEqual(respuesta.context["kpis"]["asignados"], 1)
        self.assertEqual(respuesta.context["kpis"]["en_cotizacion"], 1)
        self.assertContains(respuesta, "Levantamientos recibidos")
        self.assertContains(respuesta, "Sin asignar")
        self.assertContains(respuesta, "En cotización")
        self.assertNotContains(respuesta, "siteSurveyAssignmentDrawer")
        self.assertContains(respuesta, "sipresNavigationContext")
        self.assertNotContains(respuesta, "js-open-site-survey-assignment")

    def test_operativo_no_puede_asignar_por_post_directo(self):
        survey = self.crear_survey()
        self.client.force_login(self.cotizador_a)
        respuesta = self.client.post(
            reverse("ventas:site_survey_asignar_cotizador", args=[survey.pk]),
            {"cotizador": self.cotizador_a.pk},
        )
        self.assertEqual(respuesta.status_code, 403)
        survey.refresh_from_db()
        self.assertIsNone(survey.cotizador_asignado_id)

    def _usuario_delegado(self):
        permiso = Permission.objects.get(
            content_type__app_label="ventas",
            content_type__model="sitesurveyentrada",
            codename="gestionar_site_surveys",
        )
        self.cotizador_a.user_permissions.add(permiso)
        return get_user_model().objects.get(pk=self.cotizador_a.pk)

    def test_delegada_importa_y_no_es_jefatura(self):
        delegada = self._usuario_delegado()
        self.assertTrue(puede_gestionar_site_surveys(delegada))
        self.assertFalse(es_jefatura_ventas(delegada))
        respuesta = self.importar(delegada, "SS-DELEGADA-IMPORTA")
        self.assertEqual(respuesta.status_code, 201)
        self.assertIsNone(SiteSurveyEntrada.objects.get(folio_externo="SS-DELEGADA-IMPORTA").expediente_id)

    def test_delegada_distribuye_y_ve_bandeja_completa(self):
        delegada = self._usuario_delegado()
        survey = self.crear_survey("SS-DELEGADA-DISTRIBUYE")
        self.client.force_login(delegada)
        respuesta = self.client.get(reverse("ventas:site_surveys_index"))
        self.assertContains(respuesta, "SS-DELEGADA-DISTRIBUYE")
        self.assertNotContains(respuesta, "siteSurveyAssignmentDrawer")
        bandeja = self.client.get(reverse("ventas:site_surveys_asignacion_index"))
        self.assertEqual(bandeja.status_code, 200)
        self.assertContains(bandeja, "SS-DELEGADA-DISTRIBUYE")
        url = reverse("ventas:site_survey_asignar_cotizador", args=[survey.pk])
        self.assertEqual(self.client.post(url, {"cotizador": self.cotizador_b.pk}).status_code, 200)
        self.assertEqual(self.client.post(url, {"cotizador": delegada.pk}).status_code, 200)
        survey.refresh_from_db()
        self.assertEqual(survey.cotizador_asignado_id, delegada.pk)

    def test_delegada_puede_revisar_sin_heredar_jefatura(self):
        delegada = self._usuario_delegado()
        survey = self.crear_survey("SS-SOLO-CONSULTA")
        self.client.force_login(delegada)
        self.assertEqual(self.client.get(reverse("ventas:site_survey_detail", args=[survey.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("ventas:site_survey_marcar_revisado", args=[survey.pk])).status_code, 302)
        survey.refresh_from_db()
        self.assertIsNotNone(survey.fecha_revision)

    def test_revocacion_bloquea_gestion_y_no_cambia_rol(self):
        delegada = self._usuario_delegado()
        delegada.user_permissions.clear()
        delegada = get_user_model().objects.get(pk=delegada.pk)
        self.assertFalse(puede_gestionar_site_surveys(delegada))
        self.assertFalse(es_jefatura_ventas(delegada))
        survey = self.crear_survey("SS-REVOCADA")
        self.client.force_login(delegada)
        self.assertNotContains(self.client.get(reverse("ventas:site_surveys_index")), survey.folio_externo)
        self.assertEqual(self.client.post(reverse("ventas:site_survey_asignar_cotizador", args=[survey.pk]), {"cotizador": self.cotizador_b.pk}).status_code, 403)

    def test_rol_adicional_de_jefatura_habilita_coordinacion(self):
        perfil = self.cotizador_a.perfil_sistema
        perfil.roles_adicionales.add(self.rol_jefatura)
        self.assertTrue(es_coordinacion_ventas(self.cotizador_a))

    def test_submodulo_exclusivo_para_gestion_ventas(self):
        survey = self.crear_survey("SS-SUBMODULO-CONTROL")
        url = reverse("ventas:site_surveys_asignacion_index")
        self.client.force_login(self.cotizador_b)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.coordinacion)
        self.assertContains(self.client.get(url), survey.folio_externo)
        delegado = self._usuario_delegado()
        self.client.force_login(delegado)
        respuesta = self.client.get(url)
        self.assertContains(respuesta, "Asignación de cotizaciones")
        self.assertContains(respuesta, "Revisar")

    def test_delegada_prepara_cliente_y_expediente_asignado_a_otro(self):
        delegado = self._usuario_delegado()
        survey = self.crear_survey(
            "SS-CREACION-DESDE-SURVEY", cliente_contacto="Contacto de prueba",
        )
        self.client.force_login(delegado)
        self.assertEqual(self.client.post(reverse("ventas:site_survey_marcar_revisado", args=[survey.pk])).status_code, 302)
        self.assertEqual(self.client.post(reverse("ventas:site_survey_registrar_cliente", args=[survey.pk])).status_code, 302)
        survey.refresh_from_db()
        self.assertIsNotNone(survey.cliente_vinculado_id)
        cliente = survey.cliente_vinculado
        contacto = cliente.contactos.filter(activo=True).first()
        direccion = cliente.direcciones.filter(activo=True).first()
        self.assertIsNotNone(contacto)
        self.assertIsNotNone(direccion)
        url = reverse("ventas:site_survey_crear_expediente", args=[survey.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        respuesta = self.client.post(url, {
            "cliente": cliente.pk,
            "contacto": contacto.pk,
            "direccion_servicio": direccion.pk,
            "telefono_contacto": "2281234567",
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.VISITA_GDS_CLIENTE,
            "descripcion_solicitud": "Servicio de conectividad de prueba",
            "site_survey_externo_id": survey.folio_externo,
            "cotizador_responsable": self.cotizador_b.pk,
            "activo": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        survey.refresh_from_db()
        self.assertIsNotNone(survey.expediente_id)
        self.assertEqual(survey.expediente.cotizador_responsable_id, self.cotizador_b.pk)
        self.assertEqual(self.client.get(reverse("ventas:site_survey_detail", args=[survey.pk])).status_code, 200)
        # Gestionar la recepción NO autoriza crear una cotización de otro responsable.
        self.assertEqual(self.client.post(reverse("ventas:site_survey_crear_cotizacion", args=[survey.pk])).status_code, 403)

    def test_reasignacion_expediente_acotada_idempotente_y_auditada(self):
        delegado = self._usuario_delegado()
        cliente = Cliente.objects.create(nombre_comercial="Cliente de prueba")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Red corporativa",
            cotizador_responsable=self.cotizador_b,
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        )
        survey = self.crear_survey("SS-CON-EXPEDIENTE", expediente=expediente)
        url = reverse("ventas:site_survey_reasignar_expediente", args=[survey.pk])
        self.client.force_login(self.cotizador_b)
        self.assertEqual(self.client.post(url, {"cotizador": delegado.pk}).status_code, 403)
        self.client.force_login(delegado)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"cotizador": delegado.pk, "comentario": "Cambio de carga"}).status_code, 302)
        expediente.refresh_from_db()
        survey.refresh_from_db()
        self.assertEqual(expediente.cotizador_responsable_id, delegado.pk)
        self.assertEqual(survey.cotizador_asignado_id, delegado.pk)
        self.assertEqual(survey.asignado_por_id, delegado.pk)
        eventos = EventoOperativo.objects.filter(accion="EXPEDIENTE_COTIZADOR_REASIGNADO")
        self.assertEqual(eventos.count(), 1)
        self.assertEqual(eventos.first().referencias.get("cotizador_nuevo_id"), delegado.pk)
        self.assertEqual(self.client.post(url, {"cotizador": delegado.pk}).status_code, 302)
        self.assertEqual(eventos.count(), 1)
