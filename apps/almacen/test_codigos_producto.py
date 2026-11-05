import threading
import time
from contextlib import nullcontext
from unittest.mock import patch

from django.db import IntegrityError, connections
from django.test import TestCase, TransactionTestCase

from .forms import ProductoAlmacenForm
from .models import CategoriaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen
from .services.codigos_producto import (
    crear_producto_con_codigo_automatico,
    siguiente_codigo_producto,
)


class CodigosProductoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Código automático")
        cls.unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza código automático", clave="PZA-COD"
        )

    def producto_nuevo(self, nombre="Producto nuevo"):
        return ProductoAlmacen(
            codigo="CODIGO-MANIPULADO",
            nombre=nombre,
            categoria=self.categoria,
            unidad=self.unidad,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )

    def datos_formulario(self, **extra):
        datos = {
            "codigo": "CODIGO-DESDE-EL-NAVEGADOR",
            "codigo_estimado": "PRD-99999",
            "nombre": "Producto desde formulario",
            "categoria": self.categoria.pk,
            "unidad": self.unidad.pk,
            "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE,
            "stock_minimo": "0",
            "dias_alerta_caducidad": "30",
            "meses_alerta_obsolescencia": "12",
            "estado_uso": ProductoAlmacen.EstadoUso.NUEVO,
            "activo": "on",
        }
        datos.update(extra)
        return datos

    def test_consecutivo_considera_inactivos_saltos_y_omite_codigos_historicos(self):
        ProductoAlmacen.objects.create(
            codigo="PRD-00003", nombre="Inactivo", categoria=self.categoria,
            unidad=self.unidad, activo=False,
        )
        ProductoAlmacen.objects.create(
            codigo="HISTORICO-900", nombre="Código manual", categoria=self.categoria,
            unidad=self.unidad,
        )
        self.assertEqual(siguiente_codigo_producto(), "PRD-00004")

        producto = self.producto_nuevo()
        with crear_producto_con_codigo_automatico(producto):
            pass
        self.assertEqual(producto.codigo, "PRD-00004")

    def test_formulario_ignora_codigo_manipulado_y_muestra_estimado_solo_lectura(self):
        form = ProductoAlmacenForm(self.datos_formulario())
        self.assertTrue(form.is_valid(), form.errors)
        producto = form.save()
        self.assertEqual(producto.codigo, "PRD-00001")
        self.assertTrue(form.fields["codigo_estimado"].disabled)
        self.assertNotIn("codigo", form.fields)

    def test_edicion_conserva_codigo_existente(self):
        producto = ProductoAlmacen.objects.create(
            codigo="LEGACY-001", nombre="Producto histórico",
            categoria=self.categoria, unidad=self.unidad,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        form = ProductoAlmacenForm(
            self.datos_formulario(nombre="Nombre actualizado"), instance=producto
        )
        self.assertTrue(form.is_valid(), form.errors)
        actualizado = form.save()
        self.assertEqual(actualizado.codigo, "LEGACY-001")
        self.assertEqual(actualizado.nombre, "Nombre actualizado")

    def test_importacion_explicita_y_restriccion_unica_se_conservan(self):
        ProductoAlmacen.objects.create(
            codigo="IMPORT-716", nombre="Importado", categoria=self.categoria,
            unidad=self.unidad,
        )
        self.assertTrue(ProductoAlmacen.objects.filter(codigo="IMPORT-716").exists())
        with self.assertRaises(IntegrityError):
            ProductoAlmacen.objects.create(
                codigo="IMPORT-716", nombre="Duplicado", categoria=self.categoria,
                unidad=self.unidad,
            )


class ConcurrenciaCodigoProductoTests(TransactionTestCase):
    def test_dos_altas_simultaneas_reciben_codigos_distintos(self):
        guardados = []
        errores_hilos = []
        inicio = threading.Event()

        class Estado:
            adding = True

        class ProductoFalso:
            pk = None
            codigo = ""
            _state = Estado()

            def save(self, using=None):
                time.sleep(0.01)
                guardados.append(self.codigo)
                self.pk = len(guardados)

        def siguiente(**kwargs):
            return f"PRD-{len(guardados) + 1:05d}"

        def crear():
            try:
                if not inicio.wait(timeout=5):
                    raise TimeoutError("No se inició la prueba de concurrencia.")
                producto = ProductoFalso()
                with crear_producto_con_codigo_automatico(producto):
                    pass
            except Exception as exc:
                errores_hilos.append(exc)
            finally:
                connections.close_all()

        with (
            patch(
                "apps.almacen.services.codigos_producto.siguiente_codigo_producto",
                side_effect=siguiente,
            ),
            patch(
                "apps.almacen.services.codigos_producto.transaction.atomic",
                side_effect=lambda **kwargs: nullcontext(),
            ),
        ):
            hilos = [threading.Thread(target=crear) for _ in range(2)]
            for hilo in hilos:
                hilo.start()
            inicio.set()
            for hilo in hilos:
                hilo.join(timeout=10)

        self.assertFalse(any(hilo.is_alive() for hilo in hilos), "Hilos de alta sin terminar")
        self.assertEqual(errores_hilos, [], f"Errores en los hilos: {errores_hilos!r}")
        self.assertEqual(sorted(guardados), ["PRD-00001", "PRD-00002"])
