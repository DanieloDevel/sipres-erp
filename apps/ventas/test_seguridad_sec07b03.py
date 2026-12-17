"""SEC07B-003: doble alcance (levantamiento y cotización) en propuestas."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import Cliente, ExpedienteServicio, SiteSurveyEntrada, RevisionPropuestaSiteSurvey
from apps.ventas.services.bandeja_cotizador import cotizaciones_alcance, puede_ver_expediente_cotizador
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from apps.ventas.services.propuestas_site_survey import presentar_propuestas
from apps.ventas.views import construir_sugerencias_desde_site_survey


class SeguridadPropuestasSEC07B03Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        for nombre, jerarquia, editar in (("actual", "OPERATIVO_AREA", True),
                ("historico", "OPERATIVO_AREA", True), ("jefa", "JEFE_AREA", True),
                ("ajeno", "OPERATIVO_AREA", True), ("lector", "AUXILIAR_AREA", False)):
            rol = RolSistema.objects.create(clave="SEC07B03_"+nombre.upper(), nombre=nombre,
                area="VENTAS", jerarquia=jerarquia)
            PermisoRolModulo.objects.create(rol=rol, modulo=modulo, puede_ver=True, puede_editar=editar)
            usuario = get_user_model().objects.create_user(username="sec07b03-"+nombre, password="prueba")
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            setattr(cls, nombre, usuario)
        cliente = Cliente.objects.create(nombre_comercial="Cliente SEC07B03")
        cls.exp = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Prueba",
            cotizador_responsable=cls.actual)
        cls.cot_historica = crear_cotizacion_con_folio_prueba(cliente=cliente, expediente=cls.exp,
            asunto="Serie anterior", creada_por=cls.historico)
        cls.cot = crear_cotizacion_con_folio_prueba(cliente=cliente, expediente=cls.exp,
            asunto="Otra serie", creada_por=cls.actual)
        cls.survey = SiteSurveyEntrada.objects.create(folio_externo="SS-SEC07B03", titulo_proyecto="Prueba",
            cliente_nombre="Cliente SEC07B03", cliente_direccion="Domicilio ficticio", expediente=cls.exp,
            cliente_vinculado=cliente, cotizacion=cls.cot, materiales_sugeridos="2 PZA Switch",
            estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA)
        cls.consulta = reverse("ventas:site_survey_sugerencias_cotizacion", args=[cls.survey.pk])
        cls.individual = reverse("ventas:site_survey_agregar_sugerencia_cotizacion", args=[cls.survey.pk])
        cls.masivo = reverse("ventas:site_survey_agregar_sugerencias_masivas", args=[cls.survey.pk])
        cls.completar = reverse("ventas:site_survey_completar_revision_propuestas", args=[cls.survey.pk])
        cls.recuperar = reverse("ventas:site_survey_recuperar_propuesta", args=[cls.survey.pk, 999999])

    def sin_cambios(self):
        self.assertFalse(self.cot.detalles.exists())
        self.assertFalse(RevisionPropuestaSiteSurvey.objects.filter(cotizacion=self.cot).exists())
        self.survey.refresh_from_db()
        self.assertEqual(self.survey.cotizacion_id, self.cot.pk)

    def post_masivo(self, datos=None):
        return self.client.post(self.masivo, datos or {"accion":"seleccionadas", "cotizacion_id":self.cot.pk})

    def test_historico_no_hereda_todas_las_series_del_expediente(self):
        self.assertTrue(puede_ver_expediente_cotizador(self.historico, self.exp))
        self.assertFalse(cotizaciones_alcance(self.historico).filter(pk=self.cot.pk).exists())
        self.client.force_login(self.historico)
        self.assertEqual(self.client.get(self.consulta).status_code, 403)
        self.sin_cambios()

    def test_historico_no_modifica_propuestas_con_id_explicito_o_implicito(self):
        self.client.force_login(self.historico)
        for url in (self.individual, self.masivo, self.completar, self.recuperar):
            for datos in ({}, {"cotizacion_id":self.cot.pk}):
                with self.subTest(url=url, datos=datos):
                    self.assertEqual(self.client.post(url, datos).status_code, 403)
                    self.sin_cambios()

    def test_responsable_conserva_incorporacion(self):
        self.client.force_login(self.actual)
        propuesta = presentar_propuestas(site_survey=self.survey, cotizacion=self.cot,
            sugerencias=construir_sugerencias_desde_site_survey(self.survey))[0]
        respuesta = self.client.post(self.individual, {"clave":propuesta["clave"], "cotizacion_id":self.cot.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.cot.detalles.count(), 1)

    def test_jefatura_conserva_acceso(self):
        self.client.force_login(self.jefa)
        self.assertEqual(self.post_masivo().status_code, 302)

    def test_historico_conserva_su_propia_serie(self):
        self.survey.cotizacion = self.cot_historica
        self.survey.save(update_fields=["cotizacion"])
        self.client.force_login(self.historico)
        self.assertEqual(self.post_masivo({"accion":"seleccionadas", "cotizacion_id":self.cot_historica.pk}).status_code, 302)

    def test_otra_serie_no_corresponde_al_survey(self):
        self.client.force_login(self.actual)
        self.assertEqual(self.post_masivo({"cotizacion_id":self.cot_historica.pk}).status_code, 404)
        self.sin_cambios()

    def test_ajeno_no_accede_al_levantamiento(self):
        self.client.force_login(self.ajeno)
        self.assertEqual(self.post_masivo().status_code, 403)
        self.sin_cambios()

    def test_lector_no_modifica(self):
        self.exp.cotizador_responsable = self.lector
        self.exp.save(update_fields=["cotizador_responsable"])
        self.client.force_login(self.lector)
        self.assertEqual(self.post_masivo().status_code, 403)
        self.sin_cambios()

    def test_vinculo_pendiente_ambiguo_no_se_persiste(self):
        self.survey.cotizacion = None
        self.survey.save(update_fields=["cotizacion"])
        self.client.force_login(self.actual)
        self.assertEqual(self.post_masivo().status_code, 404)
        self.survey.refresh_from_db()
        self.assertIsNone(self.survey.cotizacion_id)

    def test_vinculo_pendiente_unico_y_autorizado_se_conserva(self):
        self.cot_historica.activo = False
        self.cot_historica.save(update_fields=["activo"])
        self.survey.cotizacion = None
        self.survey.save(update_fields=["cotizacion"])
        self.client.force_login(self.actual)
        self.assertEqual(self.post_masivo().status_code, 302)
        self.survey.refresh_from_db()
        self.assertEqual(self.survey.cotizacion_id, self.cot.pk)
