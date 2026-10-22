from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from apps.almacen.forms import ProductoAlmacenForm
from apps.almacen.models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ExistenciaAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
)


class CargarUbicacionesOSFRATests(TestCase):
    nombres = (
        "Bodega 1 Planta Baja",
        "Almacén Piso 1",
        "Bodega 2 Terraza",
        "Almacén Trasero",
    )

    def setUp(self):
        self.gds = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS, nombre="Almacén Principal"
        )
        self.gds_ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.gds, nombre="Rack GDS", rack="Rack A", espacio=1
        )
        for nombre in self.nombres:
            AlmacenFisico.objects.create(
                empresa=AlmacenFisico.Empresa.OSFRA, nombre=nombre
            )
    def ejecutar(self, **opciones):
        with patch(
            "apps.almacen.management.commands.cargar_ubicaciones_osfra._nombre_base",
            return_value="sipres_piloto",
        ):
            call_command("cargar_ubicaciones_osfra", stdout=StringIO(), **opciones)

    def test_crea_conteos_confirmados_y_separa_racks_por_almacen(self):
        trasero = AlmacenFisico.objects.get(empresa="OSFRA", nombre="Almacén Trasero")
        perchero_existente = UbicacionAlmacen.objects.create(
            almacen=trasero,
            nombre="Perchero de andamios - Espacio 1",
            tipo_ubicacion="PERCHERO",
            rack="Perchero de andamios",
            espacio=1,
        )
        self.ejecutar()
        esperados = {
            "Bodega 1 Planta Baja": 27,
            "Almacén Piso 1": 42,
            "Bodega 2 Terraza": 85,
            "Almacén Trasero": 8,
        }
        for nombre, total in esperados.items():
            almacen = AlmacenFisico.objects.get(empresa="OSFRA", nombre=nombre)
            self.assertEqual(almacen.ubicaciones.filter(activo=True).count(), total)
        self.assertEqual(
            UbicacionAlmacen.objects.filter(
                almacen__empresa="OSFRA", rack="Rack A", espacio=1, activo=True
            ).count(),
            4,
        )
        self.gds_ubicacion.refresh_from_db()
        self.assertTrue(self.gds_ubicacion.activo)
        self.assertTrue(UbicacionAlmacen.objects.filter(pk=perchero_existente.pk).exists())
        self.assertEqual(
            trasero.ubicaciones.filter(nombre__icontains="Perchero de andamios").count(),
            1,
        )

    def test_es_idempotente_y_dry_run_no_persiste(self):
        self.ejecutar(dry_run=True)
        self.assertFalse(UbicacionAlmacen.objects.filter(almacen__empresa="OSFRA").exists())
        self.ejecutar()
        ids = set(
            UbicacionAlmacen.objects.filter(almacen__empresa="OSFRA").values_list("pk", flat=True)
        )
        self.ejecutar()
        self.assertEqual(
            ids,
            set(UbicacionAlmacen.objects.filter(almacen__empresa="OSFRA").values_list("pk", flat=True)),
        )

    def test_referencias_negras_se_retiran_solo_si_no_tienen_uso(self):
        bodega = AlmacenFisico.objects.get(empresa="OSFRA", nombre="Bodega 1 Planta Baja")
        referencia = UbicacionAlmacen.objects.create(
            almacen=bodega, nombre="Área libre", tipo_ubicacion="AREA", activo=True
        )
        self.ejecutar()
        referencia.refresh_from_db()
        self.assertFalse(referencia.activo)

    def test_aborta_si_una_referencia_visual_tiene_inventario(self):
        bodega = AlmacenFisico.objects.get(empresa="OSFRA", nombre="Bodega 1 Planta Baja")
        referencia = UbicacionAlmacen.objects.create(
            almacen=bodega, nombre="Área libre", tipo_ubicacion="AREA", activo=True
        )
        categoria = CategoriaAlmacen.objects.create(nombre="OSFRA")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza OSFRA", clave="POSF")
        producto = ProductoAlmacen.objects.create(
            codigo="OSF-REF", nombre="Producto protegido", categoria=categoria, unidad=unidad
        )
        ExistenciaAlmacen.objects.create(
            producto=producto, ubicacion=referencia, cantidad_total=1
        )
        with self.assertRaisesRegex(CommandError, "referencias operativas"):
            self.ejecutar()
        referencia.refresh_from_db()
        self.assertTrue(referencia.activo)

    def test_endpoint_devuelve_solo_ubicaciones_activas_del_almacen(self):
        self.ejecutar()
        usuario = get_user_model().objects.create_superuser(
            username="osfra-selector", email="osfra@example.test", password="x"
        )
        self.client.force_login(usuario)
        piso = AlmacenFisico.objects.get(empresa="OSFRA", nombre="Almacén Piso 1")
        respuesta = self.client.get(
            reverse("almacen:ubicaciones_almacen_ajax", args=[piso.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        payload = respuesta.json()
        ubicaciones = payload["ubicaciones"]
        self.assertEqual(len(ubicaciones), 42)
        self.assertEqual(payload["almacen"]["empresa"], "OSFRA")
        self.assertTrue(all(item["mapa"] == "OSFRA_PISO_1" for item in ubicaciones))
        self.assertTrue(all(item["tiene_mapa"] for item in ubicaciones))
        self.assertIn("Lavabo", {item["nombre"] for item in ubicaciones})

        formulario = ProductoAlmacenForm()
        queryset = formulario.fields["ubicacion_predeterminada"].queryset
        self.assertEqual(queryset.filter(almacen=piso).count(), 42)

    def test_los_162_registros_existentes_se_asocian_a_zonas_reales(self):
        self.ejecutar()
        mapas_esperados = {
            "Bodega 1 Planta Baja": ("OSFRA_BODEGA_1", 27),
            "Almacén Piso 1": ("OSFRA_PISO_1", 42),
            "Bodega 2 Terraza": ("OSFRA_BODEGA_2", 85),
            "Almacén Trasero": ("OSFRA_TRASERO", 8),
        }
        for nombre, (mapa, total) in mapas_esperados.items():
            ubicaciones = list(
                UbicacionAlmacen.objects.filter(
                    almacen__empresa="OSFRA", almacen__nombre=nombre, activo=True
                ).select_related("almacen")
            )
            self.assertEqual(len(ubicaciones), total)
            self.assertEqual({item.clave_mapa_almacen for item in ubicaciones}, {mapa})
            self.assertTrue(all(item.tiene_mapa_rack for item in ubicaciones))

    def test_rack_a_de_cada_almacen_conserva_mapa_e_ids_independientes(self):
        self.ejecutar()
        ubicaciones = list(
            UbicacionAlmacen.objects.filter(
                almacen__empresa="OSFRA", rack="Rack A", espacio=1, activo=True
            ).select_related("almacen")
        )
        self.assertEqual(len(ubicaciones), 4)
        self.assertEqual(len({item.pk for item in ubicaciones}), 4)
        self.assertEqual(
            {item.clave_mapa_almacen for item in ubicaciones},
            {"OSFRA_BODEGA_1", "OSFRA_PISO_1", "OSFRA_BODEGA_2", "OSFRA_TRASERO"},
        )
        self.assertEqual({item.clave_zona_mapa for item in ubicaciones}, {"RACK-A"})

    def test_modal_incluye_los_cuatro_planos_osfra_y_script_compartido(self):
        self.ejecutar()
        usuario = get_user_model().objects.create_superuser(
            username="osfra-form", email="form@example.test", password="x"
        )
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse("almacen:producto_create"))
        self.assertEqual(respuesta.status_code, 200)
        for mapa in (
            "OSFRA_BODEGA_1", "OSFRA_PISO_1", "OSFRA_BODEGA_2", "OSFRA_TRASERO"
        ):
            self.assertContains(respuesta, f'data-mapa-lienzo="{mapa}"')
        self.assertContains(respuesta, "js/modules/almacen/mapas_osfra.js")

    def test_endpoint_rechaza_usuario_sin_permiso_de_almacen(self):
        self.ejecutar()
        usuario = get_user_model().objects.create_user(
            username="sin-almacen", password="x", is_active=True
        )
        self.client.force_login(usuario)
        piso = AlmacenFisico.objects.get(empresa="OSFRA", nombre="Almacén Piso 1")
        respuesta = self.client.get(
            reverse("almacen:ubicaciones_almacen_ajax", args=[piso.pk])
        )
        self.assertEqual(respuesta.status_code, 403)
