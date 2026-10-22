import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.core.management.base import CommandError
from django.db import connection
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.test import SimpleTestCase, TestCase

from apps.almacen.management.commands.limpiar_cctv_docker_limpio import (
    CONTEOS_APROBADOS,
    Command,
    _auditar_m2m,
    _auditar_recolector,
    _auditar_senales,
    _borrar_atomico,
    _entorno_seguro_limpieza,
    _extraer_manifest,
    _huella_eventos,
    _orden_eliminacion,
    _referencias_externas,
    _validar_salida,
    _verificar_sha,
)
from apps.sistema.models import EventoOperativo
from apps.ventas.models import Cliente, ContactoCliente, SiteSurveyEntrada


def reporte_aprobado_ficticio():
    objetos = []
    for etiqueta, cantidad in CONTEOS_APROBADOS.items():
        if etiqueta == "almacen.ProductoAlmacen":
            continue
        objetos.extend({"modelo": etiqueta, "id": pk} for pk in range(1, cantidad + 1))
    productos = [
        {
            "id": pk,
            "codigo": f"ARTIFICIAL-{pk}",
            "en_manifiesto_716": False,
            "en_cadena_cctv": True,
            "clasificacion": "EXCLUSIVO_POTENCIAL_REQUIERE_REVISION",
            "referencias": [{"fuera_cadena_cctv": 0}],
        }
        for pk in range(1, 11)
    ]
    return {
        "auditoria": "limpieza_cctv_docker",
        "solo_lectura": True,
        "eliminacion_autorizada": False,
        "comparacion_baseline": {
            "coincide": True,
            "secciones_comparadas": 13,
            "secciones_diferentes": [],
        },
        "conteos_por_modelo": dict(CONTEOS_APROBADOS),
        "plan_limpieza_solo_diagnostico": {"objetos": objetos},
        "productos_ids_1_a_10": productos,
    }


class LimpiezaCCTVSeguridadTests(SimpleTestCase):
    def test_rechaza_laboratorio_original_y_host_cruzado(self):
        casos = (
            ("config.settings_docker", "sipres_docker", "db"),
            ("config.settings_docker_limpio", "sipres_docker_limpio", "db"),
            ("config.settings_docker_limpio", "sipres_docker", "db_limpio"),
        )
        for settings_module, nombre, host in casos:
            with self.subTest(caso=(settings_module, nombre, host)), patch.dict(
                os.environ, {"DJANGO_SETTINGS_MODULE": settings_module}, clear=False
            ), patch.dict(connection.settings_dict, {"NAME": nombre, "HOST": host}):
                with self.assertRaisesMessage(CommandError, "exclusivamente"):
                    _entorno_seguro_limpieza()

    def test_acepta_solo_identidad_completa_del_clon(self):
        with patch.dict(
            os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_docker_limpio"}, clear=False
        ), patch.dict(
            connection.settings_dict, {"NAME": "sipres_docker_limpio", "HOST": "db_limpio"}
        ), patch.object(connection, "vendor", "mysql"):
            self.assertIsNone(_entorno_seguro_limpieza())

    def test_manifiesto_es_cerrado_y_excluye_eventos(self):
        manifest, _ = _extraer_manifest(reporte_aprobado_ficticio())
        self.assertEqual(sum(map(len, manifest.values())), 160)
        self.assertNotIn("sistema.EventoOperativo", manifest)

    def test_bloquea_producto_real_o_compartido(self):
        for cambio in (
            {"en_manifiesto_716": True},
            {"referencias": [{"fuera_cadena_cctv": 1}]},
            {"clasificacion": "COMPARTIDO_CATALOGO_REAL"},
        ):
            reporte = reporte_aprobado_ficticio()
            reporte["productos_ids_1_a_10"][0].update(cambio)
            with self.assertRaisesMessage(CommandError, "no es exclusivo"):
                _extraer_manifest(reporte)

    def test_bloquea_conteo_o_candidato_adicional(self):
        reporte = reporte_aprobado_ficticio()
        reporte["plan_limpieza_solo_diagnostico"]["objetos"].append(
            {"modelo": "ventas.Cliente", "id": 999}
        )
        with self.assertRaises(CommandError):
            _extraer_manifest(reporte)

    def test_simulacion_predeterminada_no_invoca_borrado(self):
        plan = {"referencias_externas": [], "modo": "SIMULACION"}
        comando = Command(stdout=io.StringIO())
        opciones = {
            "reporte": "no-usado", "baseline_json": "no-usado", "dry_run": False,
            "salida_json": None, "aplicar": False, "confirmacion": None,
            "reporte_sha256": None, "actor": None,
        }
        with patch.object(comando, "_preparar", return_value=(plan, {}, [], {})), patch(
            "apps.almacen.management.commands.limpiar_cctv_docker_limpio._borrar_atomico"
        ) as borrar:
            comando.handle(**opciones)
        borrar.assert_not_called()

    def test_aplicar_exige_confirmacion_antes_de_borrar(self):
        plan = {"referencias_externas": [], "reporte": {"sha256": "abc"}, "aplicable": True}
        comando = Command(stdout=io.StringIO())
        opciones = {
            "reporte": "no-usado", "baseline_json": "no-usado", "dry_run": False,
            "salida_json": None, "aplicar": True, "confirmacion": "INCORRECTA",
            "reporte_sha256": "abc", "actor": "nadie",
        }
        with patch.object(comando, "_preparar", return_value=(plan, {}, [], {})), patch(
            "apps.almacen.management.commands.limpiar_cctv_docker_limpio._borrar_atomico"
        ) as borrar, self.assertRaisesMessage(CommandError, "confirmacion literal"):
            comando.handle(**opciones)
        borrar.assert_not_called()

    def test_salida_invalida_se_rechaza_antes_de_preparar_transaccion(self):
        with TemporaryDirectory() as carpeta:
            salida = Path(carpeta) / "existente.json"
            salida.write_text("ocupado", encoding="utf-8")
            comando = Command(stdout=io.StringIO())
            opciones = {
                "reporte": "no-usado", "baseline_json": "no-usado", "dry_run": False,
                "salida_json": str(salida), "aplicar": True, "confirmacion": None,
                "reporte_sha256": None, "actor": None,
            }
            with patch.object(comando, "_preparar") as preparar, self.assertRaisesMessage(
                CommandError, "ya existe"
            ):
                comando.handle(**opciones)
            preparar.assert_not_called()

    def test_detecta_alteracion_del_reporte_entre_validaciones(self):
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "reporte.json"
            ruta.write_text('{"version":1}', encoding="utf-8")
            sha = _verificar_sha(ruta, None)
            ruta.write_text('{"version":2}', encoding="utf-8")
            with self.assertRaisesMessage(CommandError, "cambio entre validaciones"):
                _verificar_sha(ruta, sha)


class LimpiezaCCTVRelacionesTests(TestCase):
    def setUp(self):
        self.cliente = Cliente.objects.create(nombre_comercial="Prueba aislada")
        self.contacto = ContactoCliente.objects.create(cliente=self.cliente, nombre="Contacto")

    def test_detecta_referencia_externa_incluso_cascade(self):
        objetos = {(Cliente._meta.label_lower, self.cliente.pk): self.cliente}
        bloqueos, _ = _referencias_externas(objetos)
        self.assertTrue(any("ContactoCliente.cliente" in item for item in bloqueos))

        efectos, bloqueos_collector = _auditar_recolector(objetos)
        self.assertIn(
            {"modelo": "ventas.ContactoCliente", "id": self.contacto.pk},
            efectos["eliminaciones"],
        )
        self.assertTrue(any("no autorizado" in item for item in bloqueos_collector))

    def test_detecta_set_null_hacia_registro_no_autorizado(self):
        survey = SiteSurveyEntrada.objects.create(
            folio_externo="SS-SET-NULL", titulo_proyecto="Prueba",
            cliente_nombre="Prueba", cliente_direccion="Prueba",
            cliente_vinculado=self.cliente,
        )
        objetos = {(Cliente._meta.label_lower, self.cliente.pk): self.cliente}
        bloqueos, _ = _referencias_externas(objetos)
        self.assertTrue(any("SiteSurveyEntrada.cliente_vinculado" in item and "SET_NULL" in item for item in bloqueos))
        self.assertTrue(SiteSurveyEntrada.objects.filter(pk=survey.pk).exists())

    def test_m2m_con_registro_real_bloquea_si_no_hay_aprobacion_explicita(self):
        grupo = Group.objects.create(name="Candidato")
        permiso = Permission.objects.order_by("pk").first()
        grupo.permissions.add(permiso)
        objetos = {(Group._meta.label_lower, grupo.pk): grupo}
        filas, bloqueos = _auditar_m2m(objetos)
        self.assertEqual(len(filas), 1)
        self.assertTrue(bloqueos)
        self.assertEqual(filas[0]["destino_id"], permiso.pk)

    def test_post_delete_con_efecto_secundario_bloquea_aplicacion(self):
        llamadas = []

        def receptor(sender, instance, **kwargs):
            llamadas.append(instance.pk)

        post_delete.connect(receptor, sender=Cliente, dispatch_uid="prueba_limpieza_cctv")
        try:
            objetos = {(Cliente._meta.label_lower, self.cliente.pk): self.cliente}
            senales, bloqueos = _auditar_senales(objetos)
            self.assertTrue(senales)
            self.assertTrue(any("post_delete" in item for item in bloqueos))
            self.assertEqual(llamadas, [])
        finally:
            post_delete.disconnect(sender=Cliente, dispatch_uid="prueba_limpieza_cctv")

    def test_ordena_hijo_antes_que_padre_y_sin_bloqueo_si_ambos_son_candidatos(self):
        objetos = {
            (Cliente._meta.label_lower, self.cliente.pk): self.cliente,
            (ContactoCliente._meta.label_lower, self.contacto.pk): self.contacto,
        }
        bloqueos, _ = _referencias_externas(objetos)
        self.assertEqual(bloqueos, [])
        orden = _orden_eliminacion(objetos)
        self.assertLess(
            orden.index((ContactoCliente._meta.label_lower, self.contacto.pk)),
            orden.index((Cliente._meta.label_lower, self.cliente.pk)),
        )

    def test_error_posterior_revierte_la_eliminacion_atomica(self):
        objetos = {
            (Cliente._meta.label_lower, self.cliente.pk): self.cliente,
            (ContactoCliente._meta.label_lower, self.contacto.pk): self.contacto,
        }
        orden = _orden_eliminacion(objetos)

        def fallar():
            raise CommandError("fallo posterior")

        with self.assertRaisesMessage(CommandError, "fallo posterior"):
            _borrar_atomico(objetos, orden, fallar)
        self.assertTrue(Cliente.objects.filter(pk=self.cliente.pk).exists())
        self.assertTrue(ContactoCliente.objects.filter(pk=self.contacto.pk).exists())

    def test_conteo_de_efectos_distinto_provoca_rollback(self):
        objetos = {
            (Cliente._meta.label_lower, self.cliente.pk): self.cliente,
            (ContactoCliente._meta.label_lower, self.contacto.pk): self.contacto,
        }
        with self.assertRaisesMessage(CommandError, "efectos reales"):
            _borrar_atomico(objetos, _orden_eliminacion(objetos), lambda: None, {"ventas.Cliente": 99})
        self.assertTrue(Cliente.objects.filter(pk=self.cliente.pk).exists())

    def test_huella_detecta_modificacion_del_contenido_historico(self):
        evento = EventoOperativo.objects.create(
            modulo="ALMACEN", accion="PRUEBA", resultado="EXITOSO",
            descripcion="Contenido original", actor_tipo="SISTEMA",
            actor_username_snapshot="sistema", entidad_tipo="ventas.Cliente",
            entidad_id=str(self.cliente.pk), antes={}, despues={}, referencias={},
            metadatos={}, origen="PROCESO",
        )
        antes = _huella_eventos()
        EventoOperativo.objects.filter(pk=evento.pk).update(descripcion="Contenido alterado")
        despues = _huella_eventos()
        self.assertEqual(antes["cantidad"], despues["cantidad"])
        self.assertNotEqual(antes["sha256"], despues["sha256"])

    def test_eliminar_candidato_no_afecta_registro_institucional_ajeno(self):
        institucional = Cliente.objects.create(nombre_comercial="Institucional")
        objetos = {
            (Cliente._meta.label_lower, self.cliente.pk): self.cliente,
            (ContactoCliente._meta.label_lower, self.contacto.pk): self.contacto,
        }
        _borrar_atomico(objetos, _orden_eliminacion(objetos), lambda: None)
        self.assertTrue(Cliente.objects.filter(pk=institucional.pk).exists())
