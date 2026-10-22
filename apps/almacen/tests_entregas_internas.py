from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador

from .models import (
    AlmacenFisico, CategoriaAlmacen, EntregaInternaAlmacen,
    EvidenciaEntregaInternaAlmacen, ExistenciaAlmacen,
    HistorialEntregaInternaAlmacen, ProductoAlmacen,
    UbicacionAlmacen, UnidadMedidaAlmacen,
)
from .services.entregas_internas import ErrorEntregaInterna, registrar_entrega_interna
from .services.historial import construir_historial_almacen


class EntregasInternasAlmacenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser("internas", "internas@test.local", "test")
        empresa = Empresa.objects.create(nombre_comercial="GDS", razon_social="GDS pruebas")
        area = Area.objects.create(nombre="Administración entregas internas")
        puesto = Puesto.objects.create(nombre="Auxiliar entregas internas")
        cls.trabajador = Trabajador.objects.create(
            nombre="María", apellido_paterno="Oficina", sexo="FEMENINO",
            curp="OIMR900101MVZFRC01", rfc="OIMR900101AA1", empresa=empresa,
            area=area, puesto=puesto, salario_real_diario=Decimal("500"),
        )
        almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Principal")
        cls.ubicacion = UbicacionAlmacen.objects.create(
            almacen=almacen, nombre="Rack A · Espacio 1", rack="Rack A", espacio=1,
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Papelería interna")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZ-INT")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="INT-LAP-1", nombre="Lapicero", categoria=categoria, unidad=unidad,
        )

    def setUp(self):
        self.media = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=self.ubicacion,
            cantidad_total=Decimal("10"), cantidad_reservada=Decimal("2"),
        )

    def tearDown(self):
        self.override.disable()
        self.media.cleanup()

    def evidencia(self):
        salida = BytesIO()
        Image.new("RGB", (2, 2), color="white").save(salida, format="JPEG")
        return SimpleUploadedFile(
            "vale-material.jpg", salida.getvalue(), content_type="image/jpeg"
        )

    def partida(self, **cambios):
        datos = {
            "existencia": self.existencia, "cantidad": Decimal("2"),
            "requiere_devolucion": False, "material_devuelto": "",
            "cantidad_devuelta": Decimal("0"), "DELETE": False,
        }
        datos.update(cambios)
        return datos

    def registrar(self, partidas=None, autorizado=True):
        return registrar_entrega_interna(
            trabajador=self.trabajador, vale_autorizado=autorizado,
            evidencia=self.evidencia(), observaciones="Entrega de oficina",
            partidas=partidas or [self.partida()], usuario=self.usuario,
        )

    def test_entrega_autorizada_descuenta_disponible_y_conserva_reservas(self):
        entrega = self.registrar()
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("8"))
        self.assertEqual(self.existencia.cantidad_reservada, Decimal("2"))
        self.assertEqual(self.existencia.cantidad_disponible, Decimal("6"))
        self.assertEqual(entrega.detalles.count(), 1)
        self.assertEqual(EvidenciaEntregaInternaAlmacen.objects.filter(entrega=entrega).count(), 1)
        self.assertTrue(HistorialEntregaInternaAlmacen.objects.filter(entrega=entrega).exists())

    def test_sin_vale_autorizado_no_entrega(self):
        with self.assertRaises(ErrorEntregaInterna):
            self.registrar(autorizado=False)
        self.assertFalse(EntregaInternaAlmacen.objects.exists())

    def test_no_permite_superar_cantidad_disponible_y_revierte(self):
        with self.assertRaises(ErrorEntregaInterna):
            self.registrar([self.partida(cantidad=Decimal("9"))])
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("10"))
        self.assertFalse(EntregaInternaAlmacen.objects.exists())

    def test_consumible_no_inventa_devolucion(self):
        entrega = self.registrar()
        detalle = entrega.detalles.get()
        self.assertFalse(detalle.requiere_devolucion)
        self.assertEqual(detalle.material_devuelto, "")
        self.assertEqual(detalle.cantidad_devuelta, Decimal("0"))

    def test_cambio_registra_material_anterior_sin_reingresarlo(self):
        entrega = self.registrar([self.partida(
            cantidad=Decimal("1"), requiere_devolucion=True,
            material_devuelto="Lapicero vacío", cantidad_devuelta=Decimal("1"),
        )])
        detalle = entrega.detalles.get()
        self.assertEqual(detalle.material_devuelto, "Lapicero vacío")
        self.assertEqual(detalle.cantidad_devuelta, Decimal("1"))
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("9"))

    def test_partidas_repetidas_validan_acumulado_disponible(self):
        with self.assertRaises(ErrorEntregaInterna):
            self.registrar([self.partida(cantidad=Decimal("5")), self.partida(cantidad=Decimal("4"))])
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("10"))

    def test_salida_aparece_en_historial_general_de_almacen(self):
        entrega = self.registrar()
        eventos = [evento for evento in construir_historial_almacen() if evento.tipo == "ENTREGA_INTERNA"]
        self.assertEqual(len(eventos), 1)
        self.assertEqual(eventos[0].vale, entrega.folio)
        self.assertEqual(eventos[0].direccion, "SALIDA")

    def test_listado_y_detalle_respetan_embed(self):
        entrega = self.registrar()
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("almacen:entregas_internas"), {"embed": 1}).status_code, 200)
        respuesta = self.client.get(reverse("almacen:entrega_interna_detalle", args=[entrega.pk]), {"embed": 1})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, entrega.folio)

    def test_vistas_exigen_permiso_almacen(self):
        usuario = get_user_model().objects.create_user("sin-almacen", password="test")
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse("almacen:entregas_internas")).status_code, 403)
