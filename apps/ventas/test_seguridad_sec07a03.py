"""SEC07A-003: preparar el envío exige POST, CSRF y VENTAS/enviar."""
import re
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.conf import settings
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.test import Client, TestCase
from django.urls import reverse
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import Cliente, ContactoCliente, Cotizacion, ExpedienteServicio, ConfiguracionEnvioCotizaciones
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


class SeguridadEnvioSEC07A03Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        for nombre, enviar in (("emisor", True), ("lector", False)):
            rol = RolSistema.objects.create(clave="SEC07A03_" + nombre.upper(), nombre=nombre,
                                           area="VENTAS", jerarquia="OPERATIVO_AREA")
            PermisoRolModulo.objects.create(rol=rol, modulo=cls.modulo, puede_ver=True, puede_enviar=enviar)
            usuario = get_user_model().objects.create_user("sec07a03-" + nombre, password="prueba")
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            setattr(cls, nombre, usuario)
        cliente = Cliente.objects.create(nombre_comercial="Cliente de prueba")
        ContactoCliente.objects.create(cliente=cliente, nombre="Contacto", principal=True,
                                       telefono="2281234567", correo="cliente@example.invalid")
        expediente = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Prueba",
            requiere_site_survey=False, estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR)
        cls.cot = crear_cotizacion_con_folio_prueba(version=1,
            expediente=expediente, cliente=cliente, asunto="Prueba SEC07A03", total=Decimal("100.00"),
            estado=Cotizacion.EstadoCotizacion.APROBADA)

    def setUp(self):
        self.csrf = Client(enforce_csrf_checks=True)
        self.urls = {medio: reverse("ventas:cotizacion_envio_" + medio, args=[self.cot.pk])
                     for medio in ("whatsapp", "correo")}
        self.original = self.snapshot()
        self.config_count = ConfiguracionEnvioCotizaciones.objects.count()

    def snapshot(self):
        return Cotizacion.objects.filter(pk=self.cot.pk).values_list(
            "estado", "estado_envio", "medio_envio", "enviada_por_id", "fecha_envio", "actualizado_en").get()

    def sin_cambios(self):
        self.assertEqual(self.snapshot(), self.original)
        self.assertEqual(ConfiguracionEnvioCotizaciones.objects.count(), self.config_count)

    def token(self, usuario):
        self.csrf.force_login(usuario)
        request = HttpRequest()
        token = get_token(request)
        self.csrf.cookies[settings.CSRF_COOKIE_NAME] = request.META["CSRF_COOKIE"]
        return token

    def test_formularios_post_con_csrf_y_destino(self):
        self.csrf.force_login(self.emisor)
        respuesta = self.csrf.get(reverse("ventas:cotizaciones_envio") + "?embed=1")
        self.assertEqual(respuesta.status_code, 200)
        html = respuesta.content.decode()
        for medio, url in self.urls.items():
            with self.subTest(medio=medio):
                form = re.search(r'<form method="post" action="' + re.escape(url) + r'"([^>]*)>(.*?)</form>', html, re.S)
                self.assertIsNotNone(form)
                self.assertIn('name="csrfmiddlewaretoken"', form.group(2))
                self.assertIn('type="submit"', form.group(2))
                self.assertNotIn('href="' + url, html)
                self.assertEqual('target="_blank"' in form.group(1), medio == "whatsapp")
        self.sin_cambios()

    def test_get_head_options_no_modifican(self):
        self.token(self.emisor)
        for url in self.urls.values():
            for metodo in (self.csrf.get, self.csrf.head, self.csrf.options):
                with self.subTest(url=url, metodo=metodo.__name__):
                    respuesta = metodo(url)
                    self.assertEqual(respuesta.status_code, 405)
                    self.assertEqual(respuesta["Allow"], "POST")
                    self.sin_cambios()

    def test_post_csrf_ausente_invalido_y_origen_ajeno(self):
        token = self.token(self.emisor)
        for url in self.urls.values():
            for datos, extras in (({}, {}), ({"csrfmiddlewaretoken": "invalido"}, {}),
                    ({"csrfmiddlewaretoken": token}, {"HTTP_ORIGIN": "https://otro-origen.invalid"})):
                with self.subTest(url=url, datos=bool(datos), extras=extras):
                    self.assertEqual(self.csrf.post(url, datos, **extras).status_code, 403)
                    self.sin_cambios()

    def test_lector_no_puede_preparar(self):
        token = self.token(self.lector)
        for url in self.urls.values():
            self.assertEqual(self.csrf.post(url, {"csrfmiddlewaretoken": token}).status_code, 403)
            self.sin_cambios()

    def test_anonimo_no_puede_preparar(self):
        for url in self.urls.values():
            self.assertEqual(self.client.post(url).status_code, 302)
            self.sin_cambios()

    def test_modulo_inactivo_no_puede_preparar(self):
        token = self.token(self.emisor)
        ModuloSistema.objects.filter(pk=self.modulo.pk).update(activo=False)
        for url in self.urls.values():
            self.assertEqual(self.csrf.post(url, {"csrfmiddlewaretoken": token}).status_code, 403)
            self.sin_cambios()

    def test_whatsapp_prepara_sin_confirmar_envio(self):
        token = self.token(self.emisor)
        respuesta = self.csrf.post(self.urls["whatsapp"], {"csrfmiddlewaretoken": token})
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(respuesta["Location"].startswith("https://web.whatsapp.com/send?phone=522281234567&text="))
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, Cotizacion.EstadoCotizacion.APROBADA)
        self.assertEqual(self.cot.estado_envio, Cotizacion.EstadoEnvio.PREPARADO_WHATSAPP)
        self.assertEqual(self.cot.medio_envio, Cotizacion.MedioEnvio.WHATSAPP)
        self.assertEqual(self.cot.enviada_por_id, self.emisor.pk)
        self.assertIsNotNone(self.cot.fecha_envio)

    def test_correo_prepara_sin_confirmar_envio(self):
        token = self.token(self.emisor)
        respuesta = self.csrf.post(self.urls["correo"], {"csrfmiddlewaretoken": token})
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "ventas/cotizaciones/envio/abrir_correo.html")
        self.assertTrue(respuesta.context["mailto_url"].startswith("mailto:cliente@example.invalid?subject="))
        self.cot.refresh_from_db()
        self.assertEqual(self.cot.estado, Cotizacion.EstadoCotizacion.APROBADA)
        self.assertEqual(self.cot.estado_envio, Cotizacion.EstadoEnvio.PREPARADO_CORREO)
        self.assertEqual(self.cot.medio_envio, Cotizacion.MedioEnvio.CORREO)
        self.assertEqual(self.cot.enviada_por_id, self.emisor.pk)
        self.assertIsNotNone(self.cot.fecha_envio)

    def test_cotizacion_inexistente_no_modifica(self):
        token = self.token(self.emisor)
        for medio in self.urls:
            url = reverse("ventas:cotizacion_envio_" + medio, args=[self.cot.pk + 99999])
            self.assertEqual(self.csrf.post(url, {"csrfmiddlewaretoken": token}).status_code, 404)
            self.sin_cambios()

    def test_cotizacion_no_aprobada_o_inactiva_no_modifica(self):
        token = self.token(self.emisor)
        for estado, activo in ((Cotizacion.EstadoCotizacion.BORRADOR, True),
                               (Cotizacion.EstadoCotizacion.APROBADA, False)):
            Cotizacion.objects.filter(pk=self.cot.pk).update(estado=estado, activo=activo)
            self.original = self.snapshot()
            for url in self.urls.values():
                self.assertEqual(self.csrf.post(url, {"csrfmiddlewaretoken": token}).status_code, 404)
                self.sin_cambios()
