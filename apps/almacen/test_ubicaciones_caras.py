import importlib
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .forms import UbicacionAlmacenForm
from .models import AlmacenFisico, UbicacionAlmacen


class UbicacionesCaraUITests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="admin-caras", email="caras@example.com", password="x"
        )
        self.client.force_login(self.user)
        self.almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS, nombre="Almacén Principal", activo=True
        )
        self.ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.almacen, nombre="Rack E · Frente · Espacio 1",
            codigo="GDS-PRINCIPAL-RACK-E-FRENTE-E01", tipo_ubicacion="RACK",
            rack="Rack E", cara="FRENTE", espacio=1, activo=True,
        )

    def test_endpoint_y_detalle_exponen_cara(self):
        respuesta = self.client.get(reverse("almacen:ubicaciones_almacen_ajax", args=[self.almacen.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["ubicaciones"][0]["cara"], "FRENTE")
        detalle = self.client.get(reverse("almacen:ubicacion_detail", args=[self.ubicacion.pk]), {"embed": 1})
        self.assertContains(detalle, "Frente")

    def test_formulario_rechaza_posicion_fisica_duplicada(self):
        form = UbicacionAlmacenForm(data={
            "almacen": self.almacen.pk, "nombre": "Nombre distinto", "codigo": "OTRO",
            "tipo_ubicacion": "RACK", "rack": "Rack E", "cara": "FRENTE",
            "espacio": 1, "nivel": "", "activo": True,
        })
        self.assertFalse(form.is_valid())
        self.assertIn("Ya existe una ubicación", str(form.non_field_errors()))

    def test_listado_conserva_inactivas_y_filtra_sin_busqueda_automatica(self):
        UbicacionAlmacen.objects.create(
            almacen=self.almacen, nombre="Rack E · Trasero · Espacio 1",
            tipo_ubicacion="RACK", rack="Rack E", cara="TRASERO", espacio=1, activo=False,
        )
        respuesta = self.client.get(reverse("almacen:ubicaciones"), {"estado": "INACTIVA", "embed": 1})
        self.assertContains(respuesta, "Rack E · Trasero · Espacio 1")
        self.assertContains(respuesta, 'data-busqueda-manual="true"')


class CargarUbicacionesCaraTests(TestCase):
    def setUp(self):
        AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Principal", activo=True)
        AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Trasero", activo=True)

    def test_comando_es_idempotente_y_crea_37_posiciones_efg(self):
        call_command("cargar_ubicaciones_gds", stdout=StringIO())
        principal = AlmacenFisico.objects.get(empresa="GDS", nombre="Almacén Principal")
        filtro = principal.ubicaciones.filter(rack__in=["Rack E", "Rack F", "Rack G"])
        self.assertEqual(filtro.count(), 37)
        self.assertEqual(filtro.filter(cara="FRENTE").count(), 16)
        self.assertEqual(filtro.filter(cara="TRASERO").count(), 16)
        self.assertEqual(filtro.filter(cara="LATERAL").count(), 5)
        ids = set(filtro.values_list("pk", flat=True))
        call_command("cargar_ubicaciones_gds", stdout=StringIO())
        self.assertEqual(ids, set(filtro.values_list("pk", flat=True)))

    def test_dry_run_no_persiste(self):
        call_command("cargar_ubicaciones_gds", dry_run=True, stdout=StringIO())
        self.assertFalse(UbicacionAlmacen.objects.exists())


class MigracionCarasPrecondicionesTests(TestCase):
    def test_normalizacion_aborta_si_el_catalogo_difiere_de_la_auditoria(self):
        principal = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Principal", activo=True)
        UbicacionAlmacen.objects.create(
            almacen=principal, nombre="Rack E desconocido", rack="Rack E",
            tipo_ubicacion="RACK", activo=True,
        )
        migracion = importlib.import_module("apps.almacen.migrations.0035_normalizar_caras_racks_efg")
        from django.apps import apps
        with self.assertRaisesRegex(RuntimeError, "IDs distintos"):
            migracion.normalizar(apps, None)

    def test_normalizacion_preserva_los_37_ids(self):
        principal = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Principal", activo=True)
        especificaciones = {}
        for pk, letra, cara, espacio in (
            [(pk, "E", "FRENTE", pk - 25) for pk in range(26, 31)]
            + [(pk, "E", "TRASERO", pk - 30) for pk in range(31, 36)]
            + [(pk, "F", "FRENTE", pk - 35) for pk in range(36, 42)]
            + [(pk, "F", "TRASERO", pk - 41) for pk in range(42, 48)]
            + [(pk, "G", "FRENTE", pk - 47) for pk in range(48, 53)]
            + [(pk, "G", "TRASERO", pk - 52) for pk in range(53, 58)]
            + [(pk, "G", "LATERAL", pk - 57) for pk in range(58, 63)]
        ):
            frente = cara == "FRENTE"
            UbicacionAlmacen.objects.create(
                pk=pk, almacen=principal, rack=f"Rack {letra}",
                nombre=f"Rack {letra} · Espacio {espacio}" if frente else f"Rack {letra} - {cara.title()} {espacio}",
                codigo=f"GDS-PRINCIPAL-RACK-{letra}-E{espacio:02d}" if frente else f"Rack {letra} - {cara.title()} {espacio}",
                tipo_ubicacion="RACK", espacio=espacio if frente else None, activo=frente,
            )
            especificaciones[pk] = cara
        migracion = importlib.import_module("apps.almacen.migrations.0035_normalizar_caras_racks_efg")
        from django.apps import apps
        migracion.normalizar(apps, None)
        self.assertEqual(set(UbicacionAlmacen.objects.filter(pk__in=especificaciones).values_list("pk", flat=True)), set(especificaciones))
        for pk, cara in especificaciones.items():
            ubicacion = UbicacionAlmacen.objects.get(pk=pk)
            self.assertEqual(ubicacion.cara, cara)
            self.assertTrue(ubicacion.activo)
