from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.almacen.models import CategoriaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen


class CatalogoProductosRendimientoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="auditor.catalogo",
            email="auditor@example.invalid",
            password="solo-pruebas",
        )
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Pruebas catálogo")
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-CAT")
        ProductoAlmacen.objects.bulk_create([
            ProductoAlmacen(
                codigo=f"CAT-{numero:03d}",
                nombre=f"Producto de prueba {numero:03d}",
                categoria=cls.categoria,
                unidad=cls.unidad,
            )
            for numero in range(55)
        ])

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_catalogo_es_paginado_y_activa_loader_institucional(self):
        response = self.client.get(reverse("almacen:productos"), {"embed": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["productos"]), 50)
        self.assertEqual(response.context["pagina"].paginator.num_pages, 2)
        self.assertContains(response, 'data-loader="true"')
        self.assertContains(response, 'data-loader-link="true"')

    def test_consulta_no_agrega_queries_por_producto(self):
        with CaptureQueriesContext(connection) as consultas:
            response = self.client.get(reverse("almacen:productos"), {"embed": "1"})
            self.assertEqual(response.status_code, 200)
            list(response.context["productos"])

        consultas_existencias = [
            consulta["sql"] for consulta in consultas.captured_queries
            if "almacen_existenciaalmacen" in consulta["sql"].lower()
        ]
        self.assertLessEqual(
            len(consultas_existencias),
            2,
            "El catálogo volvió a consultar existencias individualmente por producto.",
        )

    def test_filtro_conserva_semantica_y_paginacion(self):
        response = self.client.get(
            reverse("almacen:productos"), {"embed": "1", "q": "CAT-054"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([producto.codigo for producto in response.context["productos"]], ["CAT-054"])

    def test_busqueda_por_barras_sku_modelo_descripcion(self):
        ProductoAlmacen.objects.filter(codigo="CAT-054").update(
            codigo_barras="000123456789", sku="SKU-UNICOCAT", modelo="MOD-UNICOCAT", descripcion="Texto distintivo catálogo")
        for q in ("000123456789", "SKU-UNICOCAT", "MOD-UNICOCAT", "Texto distintivo"):
            with self.subTest(q=q):
                response = self.client.get(reverse("almacen:productos"), {"q": q})
                self.assertEqual([p.codigo for p in response.context["productos"]], ["CAT-054"])
