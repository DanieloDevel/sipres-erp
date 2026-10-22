import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse

from apps.almacen.forms import (
    CategoriaAlmacenForm,
    ProductoAlmacenForm,
    UnidadMedidaAlmacenForm,
)
from apps.almacen.models import (
    CategoriaAlmacen,
    ProductoAlmacen,
    UnidadMedidaAlmacen,
)


class TransferenciaCatalogosAlmacenTests(TestCase):
    def setUp(self):
        CategoriaAlmacen.objects.create(nombre="Cableado", descripcion="Material")
        UnidadMedidaAlmacen.objects.create(nombre="Metro", clave="M")
        self.temporal = tempfile.TemporaryDirectory(prefix="sipres-catalogos-")
        self.archivo = Path(self.temporal.name) / "catalogos.json"

    def tearDown(self):
        self.temporal.cleanup()

    def test_exportacion_e_importacion_son_acotadas_e_idempotentes(self):
        ruta_modulo = "apps.almacen.management.commands.transferir_catalogos_almacen._nombre_base"
        with patch(ruta_modulo, return_value="db_sipres"):
            call_command("transferir_catalogos_almacen", exportar=str(self.archivo))
        CategoriaAlmacen.objects.all().delete()
        UnidadMedidaAlmacen.objects.all().delete()
        with patch(ruta_modulo, return_value="sipres_piloto"):
            call_command("transferir_catalogos_almacen", importar=str(self.archivo))
            call_command("transferir_catalogos_almacen", importar=str(self.archivo))
        self.assertEqual(CategoriaAlmacen.objects.count(), 1)
        self.assertEqual(UnidadMedidaAlmacen.objects.count(), 1)
        self.assertFalse(hasattr(ProductoAlmacen.objects, "importado"))
        self.assertEqual(ProductoAlmacen.objects.count(), 0)


class CatalogosAlmacenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(
            username="admin-catalogos", email="admin@example.test", password="prueba"
        )
        cls.usuario = get_user_model().objects.create_user(
            username="sin-permiso-catalogos", password="prueba"
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_crud_permite_crear_editar_y_desactivar(self):
        respuesta = self.client.post(reverse("almacen:categoria_create"), {
            "nombre": " Redes ", "descripcion": "Datos", "activo": "on",
        })
        self.assertRedirects(respuesta, reverse("almacen:categorias") + "?embed=1")
        categoria = CategoriaAlmacen.objects.get(nombre="Redes")
        respuesta = self.client.post(reverse("almacen:categoria_update", args=[categoria.pk]), {
            "nombre": "Redes y cableado", "descripcion": "Actualizada",
        })
        self.assertRedirects(respuesta, reverse("almacen:categorias") + "?embed=1")
        categoria.refresh_from_db()
        self.assertFalse(categoria.activo)

        respuesta = self.client.post(reverse("almacen:unidad_create"), {
            "nombre": "Pieza", "clave": " pza ", "activo": "on",
        })
        self.assertRedirects(respuesta, reverse("almacen:unidades") + "?embed=1")
        unidad = UnidadMedidaAlmacen.objects.get(clave="PZA")
        respuesta = self.client.post(reverse("almacen:unidad_update", args=[unidad.pk]), {
            "nombre": "Pieza individual", "clave": "PZA",
        })
        self.assertRedirects(respuesta, reverse("almacen:unidades") + "?embed=1")
        unidad.refresh_from_db()
        self.assertFalse(unidad.activo)

    def test_duplicados_se_validan_sin_depender_del_case_de_mysql(self):
        CategoriaAlmacen.objects.create(nombre="Herramientas")
        UnidadMedidaAlmacen.objects.create(nombre="Caja", clave="CAJ")
        self.assertFalse(CategoriaAlmacenForm({"nombre": "herramientas", "activo": True}).is_valid())
        self.assertFalse(UnidadMedidaAlmacenForm({"nombre": "Otra caja", "clave": "caj", "activo": True}).is_valid())

    def test_usuario_sin_permisos_no_consulta_ni_modifica(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("almacen:categorias")).status_code, 403)
        self.assertEqual(self.client.post(reverse("almacen:unidad_create"), {
            "nombre": "Pieza", "clave": "PZA", "activo": "on",
        }).status_code, 403)
        self.assertFalse(UnidadMedidaAlmacen.objects.filter(clave="PZA").exists())

    def test_elementos_en_uso_estan_protegidos_y_historicos_se_visualizan(self):
        categoria = CategoriaAlmacen.objects.create(nombre="Histórica", activo=False)
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Unidad histórica", clave="UH", activo=False)
        producto = ProductoAlmacen.objects.create(
            codigo="HIST-001", nombre="Producto histórico",
            categoria=categoria, unidad=unidad,
        )
        formulario_edicion = ProductoAlmacenForm(instance=producto)
        self.assertIn(categoria, formulario_edicion.fields["categoria"].queryset)
        self.assertIn(unidad, formulario_edicion.fields["unidad"].queryset)
        with self.assertRaises(ProtectedError):
            categoria.delete()
        with self.assertRaises(ProtectedError):
            unidad.delete()

    def test_producto_nuevo_solo_ofrece_catalogos_activos(self):
        categoria_activa = CategoriaAlmacen.objects.create(nombre="Activa")
        categoria_inactiva = CategoriaAlmacen.objects.create(nombre="Inactiva", activo=False)
        unidad_activa = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA")
        unidad_inactiva = UnidadMedidaAlmacen.objects.create(nombre="Caja", clave="CAJ", activo=False)
        form = ProductoAlmacenForm()
        self.assertIn(categoria_activa, form.fields["categoria"].queryset)
        self.assertNotIn(categoria_inactiva, form.fields["categoria"].queryset)
        self.assertIn(unidad_activa, form.fields["unidad"].queryset)
        self.assertNotIn(unidad_inactiva, form.fields["unidad"].queryset)

    def test_listados_funcionan_con_embed(self):
        CategoriaAlmacen.objects.create(nombre="Cableado")
        UnidadMedidaAlmacen.objects.create(nombre="Metro", clave="M")
        self.assertContains(self.client.get(reverse("almacen:categorias"), {"embed": 1}), "Cableado")
        self.assertContains(self.client.get(reverse("almacen:unidades"), {"embed": 1}), "Metro")
