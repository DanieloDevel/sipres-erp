from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model
from .models import (AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen, UbicacionAlmacen, UnidadLongitudinalAlmacen)
from .services.precision_cantidades import metraje_decimal


class PrecisionLongitudinalTests(SimpleTestCase):
    def test_metrajes_exactos(self):
        for valor in ("0.17", "1.35", "1.5", "0.001", "305", "500", "130.250"):
            with self.subTest(valor=valor):
                self.assertEqual(metraje_decimal(valor), Decimal(valor))

    def test_rechazos(self):
        for valor in ("0", "-1", "1.3528", "17cm", "NaN", "Infinity", "10000000000", 0.17, True, None):
            with self.subTest(valor=valor), self.assertRaises(ValidationError):
                metraje_decimal(valor)

    def test_cero_solo_si_explicito(self):
        self.assertEqual(metraje_decimal("0", permite_cero=True), Decimal("0.000"))


class InfraestructuraLongitudinalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="rc2b-longitudinal")
        unidad = UnidadMedidaAlmacen.objects.get_or_create(clave="M", defaults={"nombre":"Metro"})[0]
        cat = CategoriaAlmacen.objects.create(nombre="RC2B sintético")
        almacen = AlmacenFisico.objects.create(empresa=AlmacenFisico.Empresa.GDS, nombre="RC2B sintético")
        ubicacion = UbicacionAlmacen.objects.create(almacen=almacen, nombre="RC2B prueba")
        cls.producto = ProductoAlmacen.objects.create(modalidad_inventario="LONGITUDINAL", codigo="RC2B-001", nombre="Cable sintético", categoria=cat, unidad=unidad)
        cls.existencia = ExistenciaAlmacen.objects.create(producto=cls.producto, ubicacion=ubicacion)

    def unidad(self, **kw):
        datos = dict(existencia=self.existencia, presentacion="TRAMO", estado_uso="PEDACERIA", metraje_inicial=Decimal("1.35"), metraje_actual=Decimal("1.35"), creado_por=self.usuario)
        datos.update(kw)
        return UnidadLongitudinalAlmacen.objects.create(**datos)

    def test_control_deshabilitado_incluso_por_update(self):
        self.assertFalse(self.producto.control_longitudinal)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductoAlmacen.objects.filter(pk=self.producto.pk).update(control_longitudinal=True)

    def test_control_no_se_activa_por_save_con_constancia(self):
        from django.utils import timezone
        self.producto.control_longitudinal = True
        self.producto.activacion_longitudinal_en = timezone.now()
        with self.assertRaises(ValidationError):
            self.producto.save(update_fields=["control_longitudinal", "activacion_longitudinal_en"])
        self.producto.refresh_from_db()
        self.assertFalse(self.producto.control_longitudinal)
        self.assertIsNone(self.producto.activacion_longitudinal_en)

    def test_tramos_independientes_sin_tocar_stock(self):
        a = self.unidad(metraje_inicial=Decimal("0.17"), metraje_actual=Decimal("0.17"))
        b = self.unidad(metraje_inicial=Decimal("0.17"), metraje_actual=Decimal("0.17"))
        self.assertNotEqual(a.codigo, b.codigo)
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("0"))

    def test_pedaceria_sin_umbral(self):
        for valor in ("0.001", "305", "500"):
            self.unidad(metraje_inicial=Decimal(valor), metraje_actual=Decimal(valor))

    def test_bobina_nueva_completa(self):
        self.unidad(presentacion="BOBINA", estado_uso="NUEVO", metraje_inicial=Decimal("305"), metraje_actual=Decimal("305"))
        with self.assertRaises(ValidationError):
            self.unidad(presentacion="BOBINA", estado_uso="NUEVO", metraje_inicial=Decimal("305"), metraje_actual=Decimal("250"))

    def test_rechaza_estado_y_presentacion_incompatibles(self):
        with self.assertRaises(ValidationError):
            self.unidad(presentacion="BOBINA")

    def test_rechaza_precision_y_saldo_invalido(self):
        for valor in ("1.3501", "1.351", "-0.17", "0"):
            with self.subTest(valor=valor), self.assertRaises(ValidationError):
                self.unidad(metraje_actual=Decimal(valor))

    def test_agotada_sin_metraje(self):
        self.unidad(estado_operativo="AGOTADO", metraje_actual=Decimal("0"))
        with self.assertRaises(ValidationError):
            self.unidad(estado_operativo="AGOTADO")

    def test_restriccion_bd_saldo(self):
        a = self.unidad()
        with self.assertRaises(IntegrityError), transaction.atomic():
            UnidadLongitudinalAlmacen.objects.filter(pk=a.pk).update(metraje_actual=Decimal("-1"))
