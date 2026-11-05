import json
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from config.docker_curado_guard import validar_entorno_curado
from apps.sistema.models import ModuloSistema, PermisoRolModulo, RolSistema
from apps.core.management.commands.transferir_institucional_curado import (
    BASE_DESTINO,
    MODELOS_INSTITUCIONALES,
    SECCIONES_BASELINE,
    TIPO,
    VERSION,
    Command,
    _claves_cctv,
    _proteger_destino,
    _proteger_origen,
    _serializar_objeto,
    _sha,
    _validar_manifiesto,
)


def manifiesto_minimo(codigos):
    productos = [
        {"modelo": "almacen.ProductoAlmacen", "pk": n + 100, "campos": {"codigo": codigo}, "m2m": {}}
        for n, codigo in enumerate(codigos)
    ]
    excluidos = [{"modelo": "ventas.Cotizacion", "id": n} for n in range(1, 161)]
    datos = {
        "version": VERSION, "tipo": TIPO, "origen": "sipres_docker",
        "destino_permitido": BASE_DESTINO, "registros": productos,
        "conteos": {"almacen.ProductoAlmacen": 716}, "productos_autenticos": 716,
        "excluidos_cctv": excluidos, "pendientes_revision": [],
        "archivos_institucionales": [],
    }
    datos["sha256_registros"] = _sha(productos)
    return datos


class TransferenciaCuradaSeguridadTests(SimpleTestCase):
    def test_guard_rechaza_bases_protegidas_y_host_incorrecto(self):
        base = {
            "SECRET_KEY": "x" * 60, "ALLOWED_HOSTS": "localhost",
            "DB_USER": "curado", "DB_PASSWORD": "secreto",
            "SIPRES_CURADO_CONFIRM_ISOLATION": "SIPRES_DOCKER_CURADO_AISLADO",
        }
        for nombre, host in (("sipres_docker", "db_limpio"), ("sipres_docker_limpio", "db_limpio"), (BASE_DESTINO, "db")):
            with self.subTest(nombre=nombre, host=host), self.assertRaises(ImproperlyConfigured):
                validar_entorno_curado({**base, "DB_NAME": nombre, "DB_HOST": host})

    def test_guard_acepta_solo_destino_curado(self):
        resultado = validar_entorno_curado({
            "SECRET_KEY": "x" * 60, "ALLOWED_HOSTS": "localhost,127.0.0.1",
            "DB_NAME": BASE_DESTINO, "DB_HOST": "db_limpio", "DB_USER": "curado",
            "DB_PASSWORD": "secreto",
            "SIPRES_CURADO_CONFIRM_ISOLATION": "SIPRES_DOCKER_CURADO_AISLADO",
        })
        self.assertEqual(resultado["nombre"], BASE_DESTINO)

    def test_protecciones_rechazan_cruces_fuera_de_tests(self):
        with patch("apps.core.management.commands.transferir_institucional_curado._es_test", return_value=False):
            with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_docker_limpio"}), self.assertRaises(CommandError):
                _proteger_origen()
            with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_docker"}), self.assertRaises(CommandError):
                _proteger_destino()

    def test_manifiesto_exige_716_codigos_y_exclusiones_cctv(self):
        codigos = {f"REAL-{n:04d}" for n in range(716)}
        datos = manifiesto_minimo(sorted(codigos))
        with patch("apps.core.management.commands.transferir_institucional_curado._codigos_716", return_value=codigos):
            _validar_manifiesto(datos)
            datos["excluidos_cctv"].pop()
            with self.assertRaisesMessage(CommandError, "160 claves"):
                _validar_manifiesto(datos)

    def test_rechaza_registro_cctv_dentro_de_seleccion(self):
        codigos = {f"REAL-{n:04d}" for n in range(716)}
        datos = manifiesto_minimo(sorted(codigos))
        datos["excluidos_cctv"][0] = {"modelo": "almacen.ProductoAlmacen", "id": datos["registros"][0]["pk"]}
        with patch("apps.core.management.commands.transferir_institucional_curado._codigos_716", return_value=codigos), self.assertRaisesMessage(
            CommandError, "seleccion institucional"
        ):
            _validar_manifiesto(datos)

    def test_exportacion_dependiente_de_cctv_permanece_bloqueada(self):
        reporte = {
            "auditoria": "limpieza_cctv_docker", "conteos_por_modelo": {},
            "plan_limpieza_solo_diagnostico": {"objetos": []}, "productos_ids_1_a_10": [],
        }
        with self.assertRaisesMessage(CommandError, "estrategia CCTV retirada"):
            _claves_cctv(reporte)

    def test_comando_no_permite_generar_nuevos_manifiestos_cctv(self):
        with TemporaryDirectory() as carpeta, patch(
            "apps.core.management.commands.transferir_institucional_curado._proteger_origen"
        ), self.assertRaisesMessage(CommandError, "estrategia CCTV retirada"):
            call_command(
                "transferir_institucional_curado",
                "--exportar", str(Path(carpeta) / "manifiesto.json"),
            )


class TransferenciaCuradaDatosTests(TestCase):
    def _ejecutar_carga(self, registros, aplicar=True):
        secciones = {nombre: {"cantidad": 1, "sha256": nombre} for nombre in SECCIONES_BASELINE}
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "baseline.json"
            ruta.write_text(json.dumps({"secciones": secciones}), encoding="utf-8")
            with patch(
                "apps.core.management.commands.transferir_institucional_curado.construir_inventario",
                return_value={"secciones": secciones, "valido": True},
            ):
                Command(stdout=io.StringIO()).cargar(
                    {"registros": registros, "archivos_institucionales": []},
                    {"media_root": None, "baseline_json": str(ruta)},
                    aplicar=aplicar,
                )

    def test_usuario_conserva_hash_y_no_expone_password_en_resumen(self):
        usuario = get_user_model().objects.create(username="institucional", is_active=True)
        usuario.set_password("temporal-solo-test")
        usuario.save(update_fields=["password"])
        fila, _ = _serializar_objeto(usuario)
        self.assertEqual(fila["campos"]["password"], usuario.password)
        self.assertIsNotNone(identify_hasher(fila["campos"]["password"]))
        self.assertNotIn("temporal-solo-test", json.dumps(fila, cls=DjangoJSONEncoder))

    def test_dry_run_revierte_todas_las_inserciones(self):
        modelo = get_user_model()
        fila = {
            "modelo": modelo._meta.label, "pk": 98765,
            "campos": {
                "password": "!hash-prueba", "last_login": None, "is_superuser": False,
                "username": "curado.prueba", "first_name": "", "last_name": "",
                "email": "", "is_staff": False, "is_active": True,
                "date_joined": "2026-01-01T00:00:00Z",
            },
            "m2m": {"groups": [], "user_permissions": []},
        }
        datos = {"registros": [fila], "archivos_institucionales": []}
        secciones = {nombre: {"cantidad": n, "sha256": str(n)} for n, nombre in enumerate(sorted(SECCIONES_BASELINE))}
        baseline = {"secciones": secciones}
        inventario = {"secciones": secciones, "valido": True}
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "baseline.json"
            ruta.write_text(json.dumps(baseline), encoding="utf-8")
            opciones = {"media_root": None, "baseline_json": str(ruta)}
            with patch(
                "apps.core.management.commands.transferir_institucional_curado.construir_inventario",
                return_value=inventario,
            ):
                Command(stdout=io.StringIO()).cargar(datos, opciones, aplicar=False)
        self.assertFalse(modelo.objects.filter(pk=98765).exists())

    def test_remapea_contenttype_y_permission_si_sus_ids_colisionan(self):
        """Reproduce el conflicto real: el PK técnico ya designa otro objeto."""
        ct_destino = ContentType.objects.get_for_model(get_user_model())
        ct_colision = ContentType.objects.exclude(pk=ct_destino.pk).first()
        permiso_destino = Permission.objects.filter(content_type=ct_destino).order_by("pk").first()
        permiso_colision = Permission.objects.exclude(pk=permiso_destino.pk).first()
        self.assertIsNotNone(ct_colision)
        self.assertIsNotNone(permiso_colision)

        grupo_pk = 987601
        usuario_pk = 987602
        registros = [
            {
                "modelo": "contenttypes.ContentType", "pk": ct_colision.pk,
                "campos": {"app_label": ct_destino.app_label, "model": ct_destino.model},
                "m2m": {},
            },
            {
                "modelo": "auth.Permission", "pk": permiso_colision.pk,
                "campos": {
                    "name": "Nombre de origen deliberadamente distinto",
                    "content_type_id": ct_colision.pk,
                    "codename": permiso_destino.codename,
                },
                "m2m": {},
            },
            {
                "modelo": "auth.Group", "pk": grupo_pk,
                "campos": {"name": "Grupo remapeo tecnico"},
                "m2m": {"permissions": [permiso_colision.pk]},
            },
            {
                "modelo": "auth.User", "pk": usuario_pk,
                "campos": {
                    "password": "!hash-prueba", "last_login": None, "is_superuser": False,
                    "username": "usuario.remapeo", "first_name": "", "last_name": "",
                    "email": "", "is_staff": False, "is_active": True,
                    "date_joined": "2026-01-01T00:00:00Z",
                },
                "m2m": {
                    "groups": [grupo_pk],
                    "user_permissions": [permiso_colision.pk],
                },
            },
        ]
        datos = {"registros": registros, "archivos_institucionales": []}
        secciones = {nombre: {"cantidad": 1, "sha256": nombre} for nombre in SECCIONES_BASELINE}
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "baseline.json"
            ruta.write_text(json.dumps({"secciones": secciones}), encoding="utf-8")
            with patch(
                "apps.core.management.commands.transferir_institucional_curado.construir_inventario",
                return_value={"secciones": secciones, "valido": True},
            ):
                Command(stdout=io.StringIO()).cargar(
                    datos,
                    {"media_root": None, "baseline_json": str(ruta)},
                    aplicar=True,
                )

        # No se sobrescribieron los objetos que ocupaban los PK del origen.
        ct_colision.refresh_from_db()
        permiso_colision.refresh_from_db()
        self.assertNotEqual(ct_colision.pk, ct_destino.pk)
        self.assertNotEqual(permiso_colision.pk, permiso_destino.pk)
        self.assertEqual(
            ContentType.objects.get(app_label=ct_destino.app_label, model=ct_destino.model).pk,
            ct_destino.pk,
        )
        grupo = Group.objects.get(pk=grupo_pk)
        usuario = get_user_model().objects.get(pk=usuario_pk)
        self.assertEqual(set(grupo.permissions.values_list("pk", flat=True)), {permiso_destino.pk})
        self.assertEqual(set(usuario.user_permissions.values_list("pk", flat=True)), {permiso_destino.pk})
        self.assertEqual(set(usuario.groups.values_list("pk", flat=True)), {grupo_pk})

    def test_remapea_colisiones_multiples_de_roles_modulos_y_permisos(self):
        rol_ocupado = RolSistema.objects.create(
            clave="ROL_DESTINO_OCUPANTE", nombre="Rol ocupante",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        modulo_ocupado = ModuloSistema.objects.create(
            clave="MODULO_DESTINO_OCUPANTE", nombre="Módulo ocupante",
        )
        permiso_ocupado = PermisoRolModulo.objects.create(
            rol=rol_ocupado, modulo=modulo_ocupado, puede_ver=True,
        )

        rol_origen = RolSistema(
            pk=rol_ocupado.pk, clave="ROL_ORIGEN_NUEVO_TECNICOS",
            nombre="Técnicos - Jefatura", area=RolSistema.AreaSistema.TECNICOS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA, activo=True,
            creado_en=timezone.now(), actualizado_en=timezone.now(),
        )
        modulo_origen = ModuloSistema(
            pk=modulo_ocupado.pk, clave="MI_ESPACIO", nombre="Mi Espacio",
            icono="bi bi-person", url_name="mi_espacio:index", orden=1, activo=True,
            creado_en=timezone.now(), actualizado_en=timezone.now(),
        )
        permiso_origen = PermisoRolModulo(
            pk=permiso_ocupado.pk, rol_id=rol_ocupado.pk,
            modulo_id=modulo_ocupado.pk, puede_ver=True,
        )
        registros = [
            _serializar_objeto(rol_origen)[0],
            _serializar_objeto(modulo_origen)[0],
            _serializar_objeto(permiso_origen)[0],
        ]
        self._ejecutar_carga(registros)

        rol_nuevo = RolSistema.objects.get(clave=rol_origen.clave)
        modulo_nuevo = ModuloSistema.objects.get(clave=modulo_origen.clave)
        permiso_nuevo = PermisoRolModulo.objects.get(rol=rol_nuevo, modulo=modulo_nuevo)
        self.assertNotEqual(rol_nuevo.pk, rol_ocupado.pk)
        self.assertNotEqual(modulo_nuevo.pk, modulo_ocupado.pk)
        self.assertNotEqual(permiso_nuevo.pk, permiso_ocupado.pk)
        rol_ocupado.refresh_from_db()
        modulo_ocupado.refresh_from_db()
        self.assertEqual(rol_ocupado.clave, "ROL_DESTINO_OCUPANTE")
        self.assertEqual(modulo_ocupado.clave, "MODULO_DESTINO_OCUPANTE")

    def test_reporta_todos_los_conflictos_naturales_en_un_diagnostico(self):
        roles = [
            RolSistema.objects.create(
                clave=f"ROL_CONFLICTO_{numero}", nombre=f"Destino {numero}",
                area=RolSistema.AreaSistema.VENTAS,
                jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
            )
            for numero in (1, 2)
        ]
        registros = []
        for numero, rol in enumerate(roles, start=1):
            fila, _ = _serializar_objeto(rol)
            fila["pk"] = 990000 + numero
            fila["campos"]["nombre"] = f"Origen incompatible {numero}"
            registros.append(fila)
        with self.assertRaises(CommandError) as contexto:
            self._ejecutar_carga(registros)
        mensaje = str(contexto.exception)
        self.assertIn("2 conflictos", mensaje)
        self.assertIn("ROL_CONFLICTO_1", json.dumps(registros, cls=DjangoJSONEncoder))
        self.assertEqual(RolSistema.objects.get(pk=roles[0].pk).nombre, "Destino 1")
        self.assertEqual(RolSistema.objects.get(pk=roles[1].pk).nombre, "Destino 2")

    def test_allowlist_no_contiene_operaciones_cctv(self):
        prohibidos = {
            "ventas.Cliente", "ventas.ExpedienteServicio", "ventas.Cotizacion",
            "ventas.PagoCotizacion", "ventas.SiteSurveyEntrada",
            "almacen.ValeSalidaAlmacen", "almacen.DevolucionAlmacen",
            "almacen.ExistenciaAlmacen", "almacen.MovimientoInventarioAlmacen",
        }
        self.assertFalse(prohibidos & set(MODELOS_INSTITUCIONALES))
