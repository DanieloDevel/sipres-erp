from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
"""Pruebas de visibilidad y control de asignaciones, con DB de test aislada."""
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema,
)
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio, SiteSurveyEntrada
from apps.ventas.services.bandeja_cotizador import (
    cotizaciones_alcance, es_jefatura_ventas,
)


class BandejaCotizadorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.jefa = User.objects.create_user(username="jefa-ventas-test", password="test")
        cls.operativo = User.objects.create_user(username="operativo-ventas-test", password="test")
        cls.auxiliar = User.objects.create_user(username="auxiliar-ventas-test", password="test")
        cls.ajeno = User.objects.create_user(username="ajeno-ventas-test", password="test")
        modulo = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        for usuario, jerarquia in (
            (cls.jefa, RolSistema.Jerarquia.JEFE_AREA),
            (cls.operativo, RolSistema.Jerarquia.OPERATIVO_AREA),
            (cls.auxiliar, RolSistema.Jerarquia.AUXILIAR_AREA),
            (cls.ajeno, RolSistema.Jerarquia.OPERATIVO_AREA),
        ):
            rol, _ = RolSistema.objects.get_or_create(
                area=RolSistema.AreaSistema.VENTAS,
                jerarquia=jerarquia,
                defaults={"nombre": f"Ventas {jerarquia}"},
            )
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            PermisoRolModulo.objects.get_or_create(
                rol=rol, modulo=modulo,
                defaults={"puede_ver": True, "puede_crear": True, "puede_editar": True},
            )

        cls.cliente_a = Cliente.objects.create(nombre_comercial="Cliente A ficticio")
        cls.cliente_b = Cliente.objects.create(nombre_comercial="Cliente B ficticio")
        cls.exp_pendiente = ExpedienteServicio.objects.create(
            cliente=cls.cliente_a, descripcion_solicitud="Pendiente de red",
            cotizador_responsable=cls.operativo,
        )
        cls.exp_b = ExpedienteServicio.objects.create(
            cliente=cls.cliente_b, descripcion_solicitud="Otro servicio",
            cotizador_responsable=cls.ajeno,
        )
        cls.cot_b = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente_b, expediente=cls.exp_b,
            version=1, asunto="Cotización ajena",
            creada_por=cls.ajeno,
        )

    def test_jefatura_tiene_alcance_general(self):
        self.assertTrue(es_jefatura_ventas(self.jefa))
        self.assertEqual(cotizaciones_alcance(self.jefa).count(), 1)
        self.client.force_login(self.jefa)
        respuesta = self.client.get(reverse("ventas:cotizaciones"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Todas")
        self.assertContains(respuesta, "Cliente A ficticio")
        self.assertContains(respuesta, "Cliente B ficticio")

    def test_operativo_ve_pendiente_y_no_ve_trabajo_ajeno(self):
        self.client.force_login(self.operativo)
        respuesta = self.client.get(reverse("ventas:cotizaciones") + "?alcance=todas")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["alcance"], "mias")
        self.assertContains(respuesta, "Cliente A ficticio")
        self.assertNotContains(respuesta, "Cliente B ficticio")
        self.assertNotContains(respuesta, "aria-label=\"Alcance de cotizaciones\"")
        self.assertEqual(self.client.get(reverse("ventas:cotizacion_detail", args=[self.cot_b.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("ventas:cotizacion_versiones", args=[self.cot_b.consecutivo])).status_code, 403)

    def test_auxiliar_ve_cotizacion_que_elabora_sin_ser_responsable(self):
        cot = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente_a, expediente=self.exp_pendiente,
            version=1, asunto="Trabajo auxiliar", creada_por=self.auxiliar,
        )
        self.assertEqual(list(cotizaciones_alcance(self.auxiliar).values_list("pk", flat=True)), [cot.pk])
        self.client.force_login(self.auxiliar)
        respuesta = self.client.get(reverse("ventas:cotizaciones"))
        self.assertContains(respuesta, str(cot.consecutivo))
        self.assertNotContains(respuesta, "Cliente B ficticio")

    def test_seguimiento_tras_reasignacion_conserva_creador(self):
        cot = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente_a, expediente=self.exp_pendiente,
            version=1, asunto="Borrador histórico", creada_por=self.operativo,
        )
        self.exp_pendiente.cotizador_responsable = self.ajeno
        self.exp_pendiente.save(update_fields=["cotizador_responsable"])
        self.assertTrue(cotizaciones_alcance(self.operativo).filter(pk=cot.pk).exists())
        self.assertTrue(cotizaciones_alcance(self.ajeno).filter(pk=cot.pk).exists())

    def test_creacion_ajena_post_requiere_confirmacion(self):
        self.client.force_login(self.operativo)
        with patch("apps.ventas.services.flujo_expediente.validar_expediente_para_cotizar"):
            respuesta = self.client.post(reverse("ventas:cotizacion_create", args=[self.exp_b.pk]), {})
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Cotizacion.objects.count(), 1)

    def test_importacion_json_no_permite_expediente_ajeno(self):
        self.client.force_login(self.operativo)
        archivo = SimpleUploadedFile(
            "site-survey.json", b'{"sistema_origen":"GDS","folio_externo":"SS-PRUEBA"}',
            content_type="application/json",
        )
        respuesta = self.client.post(
            reverse("ventas:site_survey_importar_archivo"),
            {"archivo": archivo, "expediente": str(self.exp_b.pk)},
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(SiteSurveyEntrada.objects.count(), 0)

    def test_jefatura_mediante_rol_adicional(self):
        perfil = self.auxiliar.perfil_sistema
        rol_jefe = self.jefa.perfil_sistema.rol
        perfil.roles_adicionales.add(rol_jefe)
        self.assertTrue(es_jefatura_ventas(self.auxiliar))


class VinculoSiteSurveyCotizacionTests(TestCase):
    """Regresión: crear desde expediente y abrir sugerencias de un SS existente."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.usuario = User.objects.create_superuser(
            username="tester-vinculo-ss", password="prueba-no-real"
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente SS de prueba")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="4 piezas de cámara IP",
            requiere_site_survey=False,
            cotizador_responsable=cls.usuario,
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente,
            expediente=cls.expediente,

            version=1,
            asunto="Servicio SS ficticio",
            creada_por=cls.usuario,
        )
        cls.site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="PRUEBA",
            folio_externo="SS-VINCULO-PRUEBA",
            titulo_proyecto="Proyecto de prueba",
            cliente_nombre="Cliente SS de prueba",
            cliente_direccion="Domicilio ficticio",
            materiales_sugeridos="4 piezas de cámara IP",
            expediente=cls.expediente,
            cliente_vinculado=cls.cliente,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_cotizacion_existente_muestra_sugerencias_sin_escribir_en_get(self):
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Sugerir partidas")
        self.assertContains(respuesta, "Abrir Site Survey")
        self.site_survey.refresh_from_db()
        self.assertIsNone(self.site_survey.cotizacion_id)

    def test_primer_post_valido_vincula_survey_con_cotizacion_existente(self):
        respuesta = self.client.post(
            reverse("ventas:site_survey_agregar_sugerencias_masivas", args=[self.site_survey.pk]),
            {"cotizacion_id": self.cotizacion.pk, "accion": "seleccionadas", "claves": []},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.site_survey.refresh_from_db()
        self.assertEqual(self.site_survey.cotizacion_id, self.cotizacion.pk)

    def test_no_asocia_survey_a_cotizacion_de_otro_expediente(self):
        otro = ExpedienteServicio.objects.create(
            cliente=self.cliente, descripcion_solicitud="Otro expediente"
        )
        otra_cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente, expediente=otro, asunto="Cotización diferente",
            version=1,
        )
        respuesta = self.client.post(
            reverse("ventas:site_survey_agregar_sugerencias_masivas", args=[self.site_survey.pk]),
            {"cotizacion_id": otra_cotizacion.pk, "accion": "seleccionadas"},
        )
        self.assertEqual(respuesta.status_code, 404)
        self.site_survey.refresh_from_db()
        self.assertIsNone(self.site_survey.cotizacion_id)

    def test_multiples_surveys_no_se_vinculan_automaticamente(self):
        SiteSurveyEntrada.objects.create(
            sistema_origen="PRUEBA", folio_externo="SS-VINCULO-OTRO",
            titulo_proyecto="Segundo levantamiento",
            cliente_nombre="Cliente SS de prueba",
            cliente_direccion="Domicilio ficticio",
            expediente=self.expediente,
        )
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "Sugerir partidas")
        respuesta_post = self.client.post(
            reverse("ventas:site_survey_agregar_sugerencias_masivas", args=[self.site_survey.pk]),
            {"cotizacion_id": self.cotizacion.pk, "accion": "seleccionadas"},
        )
        self.assertEqual(respuesta_post.status_code, 404)

    def test_vinculo_nuevo_no_reasigna_survey_existente(self):
        from apps.ventas.views import _vincular_site_survey_a_nueva_cotizacion
        with self.captureOnCommitCallbacks(execute=True):
            survey = _vincular_site_survey_a_nueva_cotizacion(self.cotizacion)
        self.assertIsNotNone(survey)
        self.site_survey.refresh_from_db()
        self.assertEqual(self.site_survey.cotizacion_id, self.cotizacion.pk)
        segundo = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente, expediente=self.expediente,
            asunto="Otra cotización",
        )
        self.assertIsNone(_vincular_site_survey_a_nueva_cotizacion(segundo))
        self.site_survey.refresh_from_db()
        self.assertEqual(self.site_survey.cotizacion_id, self.cotizacion.pk)
