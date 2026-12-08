from decimal import Decimal
import uuid
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from .models import (AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen, UbicacionAlmacen, UnidadLongitudinalAlmacen, MovimientoLongitudinalAlmacen, RegularizacionLongitudinalAlmacen)
from .services.captura_longitudinal import guardar_medicion


class CapturaLongitudinalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(username="rc2c-admin", password="test-only-rc2c")
        cls.ajeno = get_user_model().objects.create_user(username="rc2c-ajeno")
        unidad = UnidadMedidaAlmacen.objects.create(clave="BOB-RC2C", nombre="Bobina RC2C")
        cat = CategoriaAlmacen.objects.create(nombre="RC2C sintético")
        almacen = AlmacenFisico.objects.create(empresa=AlmacenFisico.Empresa.GDS, nombre="RC2C sintético")
        cls.ubicacion = UbicacionAlmacen.objects.create(almacen=almacen, nombre="RC2C prueba")
        cls.producto = ProductoAlmacen.objects.create(modalidad_inventario="LONGITUDINAL", codigo="RC2C-001", nombre="Cable sintético", categoria=cat, unidad=unidad)
        cls.existencia = ExistenciaAlmacen.objects.create(producto=cls.producto, ubicacion=cls.ubicacion, cantidad_total=Decimal("2"))

    def datos(self):
        return dict(producto_id=self.producto.pk, usuario=self.user, clave=uuid.uuid4(), justificacion="Medición de prueba", filas=[dict(estado="NUEVO", metraje="305", ubicacion_id=self.ubicacion.pk), dict(estado="PEDACERIA", metraje="1.35", ubicacion_id=self.ubicacion.pk), dict(estado="PEDACERIA", metraje="0.17", ubicacion_id=self.ubicacion.pk)])

    def test_captura_individual_y_stock_intacto(self):
        r, nuevo = guardar_medicion(**self.datos())
        self.assertTrue(nuevo)
        self.assertEqual(r.metraje_verificado, Decimal("306.520"))
        self.assertEqual(r.cantidad_anterior, Decimal("2"))
        self.assertEqual(len(r.detalle_medicion), 3)
        self.assertEqual(r.detalle_medicion[-1]["metraje"], "0.170")
        self.existencia.refresh_from_db(); self.producto.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("2"))
        self.assertFalse(self.producto.control_longitudinal)
        self.assertFalse(UnidadLongitudinalAlmacen.objects.exists())
        self.assertFalse(MovimientoLongitudinalAlmacen.objects.exists())

    def test_reintento_y_conflicto(self):
        datos = self.datos()
        r, _ = guardar_medicion(**datos)
        repetido, nuevo = guardar_medicion(**datos)
        self.assertFalse(nuevo); self.assertEqual(r.pk, repetido.pk)
        datos["filas"][0]["metraje"] = "300"
        with self.assertRaises(ValidationError): guardar_medicion(**datos)
        self.assertEqual(RegularizacionLongitudinalAlmacen.objects.count(), 1)

    def test_rechazos_sin_persistencia(self):
        for valor in ("0", "-1", "0.1701", "17cm"):
            datos = self.datos(); datos["filas"][-1]["metraje"] = valor
            with self.subTest(valor=valor), self.assertRaises(ValidationError): guardar_medicion(**datos)
        self.assertFalse(RegularizacionLongitudinalAlmacen.objects.exists())

    def test_permiso_servicio(self):
        datos = self.datos(); datos["usuario"] = self.ajeno
        with self.assertRaises(PermissionDenied): guardar_medicion(**datos)

    def test_ubicacion_inactiva(self):
        UbicacionAlmacen.objects.filter(pk=self.ubicacion.pk).update(activo=False)
        with self.assertRaises(ValidationError): guardar_medicion(**self.datos())

    def test_get_sin_escrituras_y_post_valido(self):
        self.client.force_login(self.user)
        url = reverse("almacen:medicion_longitudinal", args=[self.producto.pk])
        response = self.client.get(url)
        self.assertContains(response, "Medición longitudinal preparatoria")
        self.assertFalse(RegularizacionLongitudinalAlmacen.objects.exists())
        datos = {"clave":str(uuid.uuid4()), "justificacion":"Prueba web", "medicion-TOTAL_FORMS":"1", "medicion-INITIAL_FORMS":"0", "medicion-0-estado":"PEDACERIA", "medicion-0-metraje":"0.17", "medicion-0-ubicacion":str(self.ubicacion.pk)}
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(RegularizacionLongitudinalAlmacen.objects.get().metraje_verificado, Decimal("0.17"))

    def test_usuario_ajeno_no_accede(self):
        self.client.force_login(self.ajeno)
        url = reverse("almacen:medicion_longitudinal", args=[self.producto.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_ui2_catalogo_y_modal_unico(self):
        otro = AlmacenFisico.objects.create(empresa="OSFRA", nombre="Bodega 1 Planta Baja")
        rack = UbicacionAlmacen.objects.create(almacen=otro, nombre="Rack A - Espacio 1", rack="Rack A", espacio=1, codigo="UI2-A1")
        inactiva = UbicacionAlmacen.objects.create(almacen=otro, nombre="No disponible", activo=False)
        almacen_inactivo = AlmacenFisico.objects.create(empresa="GDS", nombre="Inactivo UI2", activo=False)
        oculta = UbicacionAlmacen.objects.create(almacen=almacen_inactivo, nombre="Oculta UI2")
        self.client.force_login(self.user)
        response = self.client.get(reverse("almacen:medicion_longitudinal", args=[self.producto.pk]))
        self.assertContains(response, 'id="mapaRackModal"', count=1)
        self.assertContains(response, 'class="btn btn-outline-primary long-map-open"', count=3)
        datos = {u["id"]: u for u in response.context["ubicaciones_mapa"]}
        self.assertEqual(datos[rack.pk]["mapa"], "OSFRA_BODEGA_1")
        self.assertEqual(datos[rack.pk]["zona"], "RACK-A")
        self.assertEqual(datos[rack.pk]["codigo"], "UI2-A1")
        self.assertIn(self.ubicacion.pk, datos)
        self.assertNotIn(inactiva.pk, datos)
        self.assertNotIn(oculta.pk, datos)
        self.assertFalse(RegularizacionLongitudinalAlmacen.objects.exists())

    def test_ui2_post_cinco_mediciones_ubicacion_compartida(self):
        self.client.force_login(self.user)
        url = reverse("almacen:medicion_longitudinal", args=[self.producto.pk])
        datos = {"clave": str(uuid.uuid4()), "justificacion": "UI2 prueba", "medicion-TOTAL_FORMS": "5", "medicion-INITIAL_FORMS": "0"}
        for i, (estado, metros) in enumerate((("NUEVO", "305"), ("USADO", "130.25"), ("PEDACERIA", "1.35"), ("PEDACERIA", "0.17"), ("PEDACERIA", "0.005"))):
            datos.update({f"medicion-{i}-estado": estado, f"medicion-{i}-metraje": metros, f"medicion-{i}-ubicacion": str(self.ubicacion.pk)})
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        registro = RegularizacionLongitudinalAlmacen.objects.get()
        self.assertEqual(registro.metraje_verificado, Decimal("436.775"))
        self.assertEqual(len(registro.detalle_medicion), 5)
        self.existencia.refresh_from_db(); self.producto.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("2"))
        self.assertFalse(self.producto.control_longitudinal)
        self.assertFalse(UnidadLongitudinalAlmacen.objects.exists())
        self.assertFalse(MovimientoLongitudinalAlmacen.objects.exists())

    def test_ui2_post_inactivo_conserva_datos_y_rechaza(self):
        self.client.force_login(self.user)
        UbicacionAlmacen.objects.filter(pk=self.ubicacion.pk).update(activo=False)
        datos = {"clave": str(uuid.uuid4()), "justificacion": "UI2 invalida", "medicion-TOTAL_FORMS": "1", "medicion-INITIAL_FORMS": "0", "medicion-0-estado": "PEDACERIA", "medicion-0-metraje": "0.005", "medicion-0-ubicacion": str(self.ubicacion.pk), "medicion-0-observaciones": "No perder datos"}
        response = self.client.post(reverse("almacen:medicion_longitudinal", args=[self.producto.pk]), datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["filas"][0].errors["ubicacion"])
        self.assertContains(response, "No perder datos")
        self.assertContains(response, "0.005")
        self.assertFalse(RegularizacionLongitudinalAlmacen.objects.exists())
