from django.test import TestCase
from django.urls import reverse
from apps.finanzas.models import ExpedienteFacturacion, Prefactura, PreparacionPrefacturaVinculada
from apps.finanzas.tests import test_prefacturacion_vinculada as fixture


class RutasRC1B5Tests(TestCase):
    setUp = fixture.PrefacturacionVinculadaTests.setUp
    autorizar = fixture.PrefacturacionVinculadaTests.autorizar

    def datos(self):
        return {"cotizacion": self.cotizacion.pk, "configuracion_emisor": self.configuracion.pk,
                "accion": "finalizar", "clave_idempotencia": "ignorar", "observaciones": "ignorar"}

    def sin_documentos(self):
        self.assertFalse(Prefactura.objects.exists())
        self.assertFalse(ExpedienteFacturacion.objects.exists())
        self.assertFalse(PreparacionPrefacturaVinculada.objects.exists())

    def test_post_legado_abre_editor_sin_crear(self):
        self.autorizar()
        self.client.force_login(self.facturador)
        respuesta = self.client.post(reverse("finanzas:prefactura_vinculada_crear"), self.datos())
        destino = reverse("finanzas:prefactura_vinculada_preparar") + f"?cotizacion={self.cotizacion.pk}&configuracion_emisor={self.configuracion.pk}&embed=1"
        self.assertRedirects(respuesta, destino)
        self.sin_documentos()

    def test_legado_no_elude_autorizacion(self):
        self.client.force_login(self.facturador)
        respuesta = self.client.post(reverse("finanzas:prefactura_vinculada_crear"), self.datos(), follow=True)
        self.assertEqual(respuesta.redirect_chain[-1][0], reverse("finanzas:index"))
        self.sin_documentos()

    def test_legado_rechaza_sin_permiso(self):
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(reverse("finanzas:prefactura_vinculada_crear"), self.datos()).status_code, 403)
        self.sin_documentos()

    def test_legado_rechaza_identificadores_invalidos(self):
        self.client.force_login(self.facturador)
        datos = dict(self.datos(), cotizacion="1&accion=finalizar")
        self.assertRedirects(self.client.post(reverse("finanzas:prefactura_vinculada_crear"), datos), reverse("finanzas:index"))
        self.sin_documentos()

    def test_legado_get_no_crea(self):
        self.client.force_login(self.facturador)
        self.assertEqual(self.client.get(reverse("finanzas:prefactura_vinculada_crear"), self.datos()).status_code, 405)
        self.sin_documentos()
