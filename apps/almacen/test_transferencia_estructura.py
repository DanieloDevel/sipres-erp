import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.almacen.models import AlmacenFisico, UbicacionAlmacen

class TransferenciaEstructuraAlmacenTests(TestCase):
    def setUp(self):
        self.almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Principal",
            descripcion="Estructura física",
        )
        UbicacionAlmacen.objects.create(
            almacen=self.almacen,
            nombre="Rack A · Espacio 1",
            codigo="GDS-PRINCIPAL-RACK-A-E01",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.RACK,
            rack="Rack A",
            espacio=1,
        )
        self.temporal = tempfile.TemporaryDirectory(prefix="sipres-estructura-")
        self.archivo = Path(self.temporal.name) / "estructura.json"

    def tearDown(self):
        self.temporal.cleanup()

    def test_exporta_solo_estructura_e_importa_idempotente(self):
        with patch(
            "apps.almacen.management.commands.transferir_estructura_almacen._nombre_base",
            return_value="db_sipres",
        ):
            call_command("transferir_estructura_almacen", exportar=str(self.archivo))

        UbicacionAlmacen.objects.all().delete()
        AlmacenFisico.objects.all().delete()

        with patch(
            "apps.almacen.management.commands.transferir_estructura_almacen._nombre_base",
            return_value="sipres_piloto",
        ):
            call_command("transferir_estructura_almacen", importar=str(self.archivo))
            call_command("transferir_estructura_almacen", importar=str(self.archivo))

        self.assertEqual(AlmacenFisico.objects.count(), 1)
        self.assertEqual(UbicacionAlmacen.objects.count(), 1)
        ubicacion = UbicacionAlmacen.objects.get()
        self.assertEqual(ubicacion.almacen.nombre, "Almacén Principal")
        self.assertEqual(ubicacion.rack, "Rack A")

    def test_importacion_rechaza_base_operativa(self):
        with patch(
            "apps.almacen.management.commands.transferir_estructura_almacen._nombre_base",
            return_value="db_sipres",
        ):
            with self.assertRaises(CommandError):
                call_command(
                    "transferir_estructura_almacen",
                    importar=str(self.archivo),
                )

