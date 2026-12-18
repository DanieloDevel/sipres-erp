from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
import shutil
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client as TestClient, TestCase, override_settings
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    ProductoCotizable,
)


PNG_MINIMO = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDAT\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff"
    b"\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


class CotizacionAjaxSeguridadTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp(prefix="sipres-cotizacion-ajax-")
        self.media_override = override_settings(MEDIA_ROOT=self.media_root)
        self.media_override.enable()

        usuario_model = get_user_model()
        self.admin = usuario_model.objects.create_superuser(
            username="ajax-admin", password="prueba"
        )
        self.consulta = usuario_model.objects.create_user(
            username="ajax-consulta", password="prueba"
        )
        modulo = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        rol = RolSistema.objects.create(
            clave="VENTAS_CONSULTA_TEST",
            nombre="Ventas consulta",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        PermisoRolModulo.objects.create(rol=rol, modulo=modulo, puede_ver=True)
        PerfilUsuarioSistema.objects.create(usuario=self.consulta, rol=rol, activo=True)

        cliente = Cliente.objects.create(nombre_comercial="Cliente AJAX")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba AJAX",
            cotizador_responsable=self.consulta,
            creado_por=self.admin,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cliente,
            expediente=expediente,
            asunto="Prueba AJAX",
            creada_por=self.admin,
        )
        self.detalle = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            nombre_concepto="Concepto manual",
            descripcion="Concepto manual",
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def cabeceras_ajax(self):
        return {
            "HTTP_X_REQUESTED_WITH": "XMLHttpRequest",
            "HTTP_ACCEPT": "application/json",
        }

    def test_permiso_denegado_ajax_devuelve_json_util(self):
        self.client.force_login(self.consulta)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_validar_ajax", args=[self.cotizacion.pk]),
            **self.cabeceras_ajax(),
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta["Content-Type"], "application/json")
        self.assertEqual(respuesta.json()["codigo"], "PERMISO_DENEGADO")
        self.assertIn("VENTAS/editar", respuesta.json()["error"])

    def test_controles_de_edicion_no_aparecen_solo_por_estado_editable(self):
        self.client.force_login(self.consulta)
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.context["puede_editar_cotizacion"])
        self.assertNotContains(respuesta, "js-cotizacion-validar")
        self.assertNotContains(respuesta, "js-product-image-editor-open")

    def test_superusuario_puede_validar_y_recibe_json(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_validar_ajax", args=[self.cotizacion.pk]),
            **self.cabeceras_ajax(),
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/json")
        self.assertTrue(respuesta.json()["ok"])

    def test_concepto_manual_admite_imagen_multipart(self):
        self.client.force_login(self.admin)
        imagen = SimpleUploadedFile("concepto.png", PNG_MINIMO, content_type="image/png")
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_producto_imagen_guardar_ajax",
                args=[self.detalle.pk],
            ),
            {"imagen": imagen},
            **self.cabeceras_ajax(),
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()["ok"])
        self.detalle.refresh_from_db()
        self.assertTrue(self.detalle.imagen_manual.name)

    def test_interfaz_distingue_imagen_de_partida_y_catalogo(self):
        producto = ProductoCotizable.objects.create(
            codigo_interno="IMG-CATALOGO",
            nombre="Producto compartido",
            descripcion_cotizacion="Producto compartido",
        )
        CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            producto_cotizable=producto,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            nombre_concepto=producto.nombre,
            descripcion=producto.descripcion_cotizacion,
        )
        self.client.force_login(self.admin)
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )

        self.assertContains(respuesta, 'data-image-scope="partida"')
        self.assertContains(respuesta, 'data-image-scope="catalogo"')

    def test_servicio_rechaza_imagen_con_json(self):
        self.detalle.tipo = CotizacionDetalle.TipoConcepto.SERVICIO
        self.detalle.precio_unitario = Decimal("100.00")
        self.detalle.save()
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_producto_imagen_guardar_ajax",
                args=[self.detalle.pk],
            ),
            {"imagen": SimpleUploadedFile("servicio.png", PNG_MINIMO, content_type="image/png")},
            **self.cabeceras_ajax(),
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["codigo"], "IMAGEN_NO_PERMITIDA")

    def test_fallo_de_volumen_devuelve_error_json_especifico(self):
        self.client.force_login(self.admin)
        with patch(
            "django.db.models.fields.files.FieldFile.save",
            side_effect=PermissionError("volumen sin escritura"),
        ):
            respuesta = self.client.post(
                reverse(
                    "ventas:cotizacion_producto_imagen_guardar_ajax",
                    args=[self.detalle.pk],
                ),
                {"imagen": SimpleUploadedFile("concepto.png", PNG_MINIMO, content_type="image/png")},
                **self.cabeceras_ajax(),
            )

        self.assertEqual(respuesta.status_code, 503)
        self.assertEqual(
            respuesta.json()["codigo"], "ALMACENAMIENTO_NO_DISPONIBLE"
        )

    def test_csrf_real_sigue_activo(self):
        cliente_csrf = TestClient(enforce_csrf_checks=True)
        cliente_csrf.force_login(self.admin)
        respuesta = cliente_csrf.post(
            reverse("ventas:cotizacion_validar_ajax", args=[self.cotizacion.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(respuesta.status_code, 403)

    @override_settings(CSRF_COOKIE_NAME="sipres_curado_csrftoken")
    def test_token_csrf_curado_permite_ajax(self):
        cliente_csrf = TestClient(enforce_csrf_checks=True)
        cliente_csrf.force_login(self.admin)
        detalle = cliente_csrf.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        self.assertEqual(detalle.status_code, 200)
        token = cliente_csrf.cookies["sipres_curado_csrftoken"].value

        respuesta = cliente_csrf.post(
            reverse("ventas:cotizacion_validar_ajax", args=[self.cotizacion.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()["ok"])

