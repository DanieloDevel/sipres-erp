import io
import os
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, models
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from apps.almacen.management.commands.auditar_limpieza_cctv_docker import (
    AuditorCCTV,
    _clasificar_producto,
    _comparar_baseline,
    _entorno_seguro,
    _regla,
)
from apps.almacen.models import (
    MovimientoInventarioAlmacen,
    PreparacionServicioDetalle,
    ReservaMaterialAlmacen,
    ValeSalidaAlmacenDetalle,
)
from apps.ventas.models import ConceptoAdicionalServicio, PagoCotizacion
from apps.ventas.models import Cliente
from apps.sistema.models import EventoOperativo


class AuditoriaLimpiezaCCTVSeguridadTests(SimpleTestCase):
    def test_rechaza_settings_distinto_de_docker(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_test"}, clear=False):
            with self.assertRaisesMessage(CommandError, "exclusivamente"):
                _entorno_seguro()

    def test_rechaza_expresamente_el_laboratorio_original(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_docker"}, clear=False), patch.dict(
            connection.settings_dict, {"NAME": "sipres_docker", "HOST": "db"}
        ):
            with self.assertRaisesMessage(CommandError, "exclusivamente"):
                _entorno_seguro()

    def test_rechaza_nombre_correcto_con_host_del_origen(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_docker_limpio"}, clear=False), patch.dict(
            connection.settings_dict, {"NAME": "sipres_docker_limpio", "HOST": "db"}
        ):
            with self.assertRaisesMessage(CommandError, "db_limpio"):
                _entorno_seguro()

    def test_acepta_unicamente_identidad_completa_del_clon(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_docker_limpio"}, clear=False), patch.dict(
            connection.settings_dict, {"NAME": "sipres_docker_limpio", "HOST": "db_limpio"}
        ), patch.object(connection, "vendor", "mysql"):
            self.assertIsNone(_entorno_seguro())

    def test_no_existe_modo_aplicar(self):
        with self.assertRaises(CommandError):
            call_command("auditar_limpieza_cctv_docker", "--aplicar")

    def test_clasifica_catalogo_real_como_compartido(self):
        self.assertEqual(
            _clasificar_producto(True, True, True),
            "COMPARTIDO_CATALOGO_REAL",
        )
        self.assertEqual(_clasificar_producto(False, False, True), "AMBIGUO_BLOQUEA")
        self.assertEqual(
            _clasificar_producto(False, True, True, referencias_ajenas=True),
            "COMPARTIDO_CATALOGO_REAL",
        )

    def test_compara_las_secciones_sin_modificar_el_baseline(self):
        baseline = {"base": "sipres_docker", "secciones": {"roles": {"cantidad": 36, "sha256": "a"}}}
        inventario = {"secciones": {"roles": {"cantidad": 36, "sha256": "a"}}}
        copia = dict(baseline)
        resultado = _comparar_baseline(inventario, baseline)
        self.assertTrue(resultado["coincide"])
        self.assertEqual(resultado["secciones_comparadas"], 1)
        self.assertEqual(baseline, copia)

    def test_metadatos_identifican_relaciones_protegidas_y_cascada(self):
        protegidas = (
            PagoCotizacion._meta.get_field("cotizacion"),
            MovimientoInventarioAlmacen._meta.get_field("existencia"),
            ValeSalidaAlmacenDetalle._meta.get_field("reserva"),
            ConceptoAdicionalServicio._meta.get_field("preparacion"),
        )
        for campo in protegidas:
            self.assertIs(campo.remote_field.on_delete, models.PROTECT)
            self.assertEqual(_regla(campo.remote_field), "PROTECT")
        self.assertIs(
            ReservaMaterialAlmacen._meta.get_field("detalle_preparacion").remote_field.on_delete,
            models.CASCADE,
        )
        self.assertIs(
            PreparacionServicioDetalle._meta.get_field("detalle_requisicion").remote_field.on_delete,
            models.PROTECT,
        )


class AuditoriaLimpiezaCCTVNoEscrituraTests(TestCase):
    def test_eventos_no_coinciden_por_id_numerico_aislado(self):
        cliente = Cliente(pk=77)
        EventoOperativo.objects.create(
            modulo="SISTEMA", accion="PRUEBA", resultado="EXITOSO",
            descripcion="Evento institucional no relacionado.", actor_tipo="SISTEMA",
            actor_username_snapshot="sistema", entidad_tipo="auth.User", entidad_id="77",
            antes={}, despues={}, referencias={}, metadatos={"id": 77}, origen="PROCESO",
        )
        relacionado = EventoOperativo.objects.create(
            modulo="VENTAS", accion="PRUEBA", resultado="EXITOSO",
            descripcion="Evento por identidad tipada.", actor_tipo="SISTEMA",
            actor_username_snapshot="sistema", entidad_tipo="ventas.Cliente", entidad_id="77",
            antes={}, despues={}, referencias={}, metadatos={}, origen="PROCESO",
        )
        eventos = AuditorCCTV().eventos({"cliente": cliente, "expediente": None}, [cliente])
        self.assertEqual([evento["id"] for evento in eventos], [relacionado.pk])
        self.assertEqual(eventos[0]["regla"], "HISTORICO_CONSERVAR; nunca es candidato de limpieza")

    def test_construir_reporte_vacio_solo_emite_selects(self):
        with CaptureQueriesContext(connection) as consultas:
            reporte = AuditorCCTV().construir()
        escrituras = [
            q["sql"] for q in consultas.captured_queries
            if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE", "ALTER", "DROP"))
        ]
        self.assertEqual(escrituras, [])
        self.assertTrue(reporte["solo_lectura"])
        self.assertFalse(reporte["eliminacion_autorizada"])
        self.assertTrue(reporte["bloqueos"])

    def test_dry_run_no_escribe_aunque_termine_con_bloqueos(self):
        salida = io.StringIO()
        with patch(
            "apps.almacen.management.commands.auditar_limpieza_cctv_docker._entorno_seguro"
        ), CaptureQueriesContext(connection) as consultas, self.assertRaises(CommandError):
            call_command("auditar_limpieza_cctv_docker", "--dry-run", stdout=salida)
        self.assertIn('"solo_lectura": true', salida.getvalue())
        self.assertFalse(any(
            q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE"))
            for q in consultas.captured_queries
        ))
