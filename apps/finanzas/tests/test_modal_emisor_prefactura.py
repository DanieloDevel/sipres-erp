"""Modal de selección de emisor: lectura, precarga y validación fiscal segura."""
from django.test import TestCase
from django.urls import reverse

from apps.finanzas.models import ConfiguracionFiscalEmisor, EmisorFiscal, Prefactura
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente


class ModalSeleccionEmisorTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()
        self.url_dashboard = reverse("finanzas:index")
        self.url_lista = reverse("finanzas:prefacturas")
        self.url_nueva = reverse("finanzas:prefactura_nueva")

    def test_dashboard_y_bandeja_muestran_modal_para_usuario_autorizado(self):
        self.client.force_login(self.actor)
        for url in (self.url_dashboard, self.url_lista):
            with self.subTest(url=url):
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="finanzasModalNuevoEmisor"')
                self.assertContains(response, 'name="configuracion_emisor"')
                self.assertContains(response, "Documento no fiscal")
                self.assertContains(response, "No constituye un CFDI")
                self.assertContains(response, self.emisor.rfc)
                self.assertContains(response, self.configuracion.razon_social)
                self.assertContains(response, 'name="embed" value="1"')
        self.assertFalse(Prefactura.objects.exists())

    def test_no_exhibe_selector_a_quien_no_puede_crear(self):
        self.client.force_login(self.sin_permiso)
        for url in (self.url_dashboard, self.url_lista):
            with self.subTest(url=url):
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'id="finanzasModalNuevoEmisor"')
                self.assertNotContains(response, "Nueva prefactura</button>")
        self.assertEqual(self.client.get(self.url_nueva).status_code, 403)

    def test_dos_emisores_vigentes_disponibles_sin_permisos_por_rfc(self):
        alterno = EmisorFiscal.objects.create(
            rfc="OSF880101AA1", alias="OSFRA de prueba",
            tipo_persona=EmisorFiscal.TipoPersona.MORAL,
            creado_por=self.actor, actualizado_por=self.actor,
        )
        otra_configuracion = ConfiguracionFiscalEmisor.objects.create(
            emisor=alterno, version=1,
            estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
            razon_social="OTRO EMISOR SA DE CV",
            regimen_fiscal="601", codigo_postal_expedicion="91000",
            creada_por=self.actor, actualizada_por=self.actor,
        )
        self.client.force_login(self.actor)
        response = self.client.get(self.url_dashboard)
        self.assertContains(response, self.emisor.rfc)
        self.assertContains(response, alterno.rfc)
        self.assertContains(response, f'value="{self.configuracion.pk}"')
        self.assertContains(response, f'value="{otra_configuracion.pk}"')
        response = self.client.get(self.url_nueva, {
            "configuracion_emisor": otra_configuracion.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["form"]["configuracion_emisor"].value(),
            otra_configuracion.pk,
        )
        self.assertFalse(Prefactura.objects.exists())

    def test_emisor_sin_configuracion_o_inactivo_no_es_elegible(self):
        sin_configuracion = EmisorFiscal.objects.create(
            rfc="ALT880101ZZ1", alias="Sin configuración",
            tipo_persona=EmisorFiscal.TipoPersona.MORAL,
            creado_por=self.actor, actualizado_por=self.actor,
        )
        self.client.force_login(self.actor)
        for url in (self.url_dashboard, self.url_lista):
            response = self.client.get(url, follow=True)
            self.assertNotContains(response, sin_configuracion.rfc)
            self.assertContains(response, self.emisor.rfc)
        sin_configuracion.activo = False
        sin_configuracion.save()
        self.assertEqual(
            self.client.get(self.url_nueva, {"configuracion_emisor": 999999}).status_code, 404
        )

    def test_no_hay_emisores_activos_estado_vacio_y_continuar_deshabilitado(self):
        self.emisor.activo = False
        self.emisor.save()
        self.client.force_login(self.actor)
        for url in (self.url_dashboard, self.url_lista):
            response = self.client.get(url, follow=True)
            self.assertContains(response, "No hay emisores disponibles")
            self.assertContains(response, 'data-finanzas-continuar-emisor disabled')
            self.assertFalse(
                list(response.context["emisores_para_prefactura"])
            )
            self.assertContains(
                response,
                "data-finanzas-continuar-independiente disabled",
            )

    def test_carga_preseleccionada_valida_no_crea_documento(self):
        self.client.force_login(self.actor)
        response = self.client.get(self.url_nueva, {
            "configuracion_emisor": self.configuracion.pk, "embed": "1"
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["form"]["configuracion_emisor"].value(),
            self.configuracion.pk,
        )
        self.assertFalse(Prefactura.objects.exists())

    def test_parametro_invalido_o_no_vigente_se_rechaza(self):
        self.client.force_login(self.actor)
        for valor in ("", "abc", "-1", "1 OR 1=1", "99999999"):
            with self.subTest(valor=valor):
                self.assertEqual(
                    self.client.get(self.url_nueva, {"configuracion_emisor": valor}).status_code,
                    404,
                )
        self.emisor.activo = False
        self.emisor.save()
        self.assertEqual(
            self.client.get(self.url_nueva, {
                "configuracion_emisor": self.configuracion.pk,
            }).status_code,
            404,
        )
        self.assertFalse(Prefactura.objects.exists())

    def test_directo_sin_parametro_conserva_formulario_anterior(self):
        self.client.force_login(self.actor)
        response = self.client.get(self.url_nueva)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["form"]["configuracion_emisor"].value())

    def test_usuario_no_autorizado_no_puede_forzar_seleccion_por_url(self):
        self.client.force_login(self.sin_permiso)
        response = self.client.get(self.url_nueva, {
            "configuracion_emisor": self.configuracion.pk,
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Prefactura.objects.exists())

    def test_post_no_acepta_emisor_inactivo_aunque_se_preseleccionara_antes(self):
        self.client.force_login(self.actor)
        self.emisor.activo = False
        self.emisor.save()
        response = self.client.post(self.url_nueva, {
            "configuracion_emisor": self.configuracion.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("configuracion_emisor", response.context["form"].errors)
        self.assertFalse(Prefactura.objects.exists())

    def test_edicion_no_muestra_modal_y_mantiene_configuracion_existente(self):
        borrador = self.crear()
        self.client.force_login(self.actor)
        response = self.client.get(reverse("finanzas:prefactura_editar", args=(borrador.pk,)))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="finanzasModalNuevoEmisor"')
        self.assertEqual(
            response.context["form"]["configuracion_emisor"].value(),
            self.configuracion.pk,
        )

    def test_registro_configuracion_borrador_no_aparece(self):
        borrador = ConfiguracionFiscalEmisor.objects.create(
            emisor=self.emisor, version=2,
            estado=ConfiguracionFiscalEmisor.Estado.BORRADOR,
            razon_social="CONFIGURACION NO VIGENTE",
            regimen_fiscal="601", codigo_postal_expedicion="91000",
            creada_por=self.actor, actualizada_por=self.actor,
        )
        self.client.force_login(self.actor)
        response = self.client.get(self.url_dashboard)
        self.assertNotContains(response, "CONFIGURACION NO VIGENTE")
        self.assertEqual(
            self.client.get(self.url_nueva, {"configuracion_emisor": borrador.pk}).status_code,
            404,
        )
