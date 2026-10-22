"""Inventario de solo lectura para comparar origen y clon Docker."""
import hashlib
import json
import os
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder

from apps.almacen.models import AlmacenFisico, ExistenciaAlmacen, MovimientoInventarioAlmacen, ProductoAlmacen, UbicacionAlmacen
from apps.recursos_humanos.models import PersonaOperativa, PersonalExterno, Trabajador
from apps.sistema.models import PerfilUsuarioSistema, PermisoRolModulo, RolSistema

PARES = {
    ("config.settings_docker", "sipres_docker"),
    ("config.settings_docker_limpio", "sipres_docker_limpio"),
}
MANIFIESTO = Path("datos_importacion/almacen_principal_716.json")


def _validar_entorno():
    par = (os.environ.get("DJANGO_SETTINGS_MODULE"), str(connection.settings_dict.get("NAME") or ""))
    if par not in PARES or connection.vendor != "mysql":
        raise CommandError("Inventario permitido únicamente en los pares settings/base Docker autorizados.")
    return par


def _huella(filas):
    digest = hashlib.sha256()
    for fila in filas:
        digest.update(json.dumps(fila, ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _seccion(queryset, campos):
    filas = list(queryset.order_by("pk").values_list(*campos))
    return {"cantidad": len(filas), "sha256": _huella(filas)}


def construir_inventario():
    ruta = Path(settings.BASE_DIR) / MANIFIESTO
    if not ruta.is_file():
        raise CommandError("No está disponible el manifiesto autorizado de 716 productos.")
    try:
        contenido = json.loads(ruta.read_text(encoding="utf-8"))
        registros = contenido["productos"]
        codigos = [str(fila["codigo_interno"]).strip() for fila in registros]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise CommandError("El manifiesto de inventario no es válido.") from exc
    if len(registros) != 716 or len(set(codigos)) != 716:
        raise CommandError("El manifiesto no contiene exactamente 716 códigos únicos.")

    productos = ProductoAlmacen.objects.filter(codigo__in=codigos)
    presentes = set(productos.values_list("codigo", flat=True))
    campos_producto = (
        "pk", "codigo", "nombre", "descripcion", "marca", "modelo", "codigo_barras",
        "tipo_control", "categoria_id", "unidad_id", "activo",
    )
    aplicadas = list(
        MigrationRecorder.Migration.objects.order_by("app", "name").values_list("app", "name")
    )
    secciones = {
        "usuarios": _seccion(get_user_model().objects.all(), ("pk", "username", "is_active", "is_staff", "is_superuser")),
        "perfiles": _seccion(PerfilUsuarioSistema.objects.all(), ("pk", "usuario_id", "rol_id", "empresa_id", "area_id", "activo")),
        "roles": _seccion(RolSistema.objects.all(), ("pk", "clave", "area", "jerarquia", "activo")),
        "permisos_roles": _seccion(PermisoRolModulo.objects.all(), tuple(f.name for f in PermisoRolModulo._meta.concrete_fields)),
        "trabajadores": _seccion(Trabajador.objects.all(), ("pk", "empresa_id", "area_id", "puesto_id", "estado_laboral")),
        "personal_externo": _seccion(PersonalExterno.objects.all(), ("pk", "empresa_id", "area_id", "puesto_id", "estado")),
        "personas_operativas": _seccion(PersonaOperativa.objects.all(), ("pk", "clave", "trabajador_id", "personal_externo_id", "usuario_id")),
        "almacenes": _seccion(AlmacenFisico.objects.all(), ("pk", "empresa", "nombre", "activo")),
        "ubicaciones": _seccion(UbicacionAlmacen.objects.all(), ("pk", "almacen_id", "codigo", "nombre", "rack", "espacio", "activo")),
        "productos_manifiesto": _seccion(productos, campos_producto),
        "existencias_manifiesto": _seccion(ExistenciaAlmacen.objects.filter(producto__codigo__in=codigos), ("pk", "producto_id", "ubicacion_id", "cantidad_total", "cantidad_reservada", "cantidad_disponible", "activo")),
        "movimientos_manifiesto": _seccion(MovimientoInventarioAlmacen.objects.filter(existencia__producto__codigo__in=codigos), ("pk", "existencia_id", "tipo", "origen", "cantidad", "saldo_total_anterior", "saldo_total_posterior", "clave_idempotencia")),
        "migraciones": {"cantidad": len(aplicadas), "sha256": _huella(aplicadas)},
    }
    return {
        "formato": 1,
        "base": str(connection.settings_dict["NAME"]),
        "manifiesto": {
            "registros": len(registros), "codigos_unicos": len(set(codigos)),
            "productos_presentes": len(presentes), "faltantes": sorted(set(codigos) - presentes),
        },
        "secciones": secciones,
        "valido": len(presentes) == 716,
        "solo_lectura": True,
    }


class Command(BaseCommand):
    help = "Genera o compara huellas de integridad del origen y clon Docker, sin escribir en la base."

    def add_arguments(self, parser):
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--validar", action="store_true")
        modo.add_argument("--dry-run", action="store_true")
        parser.add_argument("--baseline-json")
        parser.add_argument("--salida-json")

    def handle(self, *args, **opciones):
        _validar_entorno()
        reporte = construir_inventario()
        if opciones.get("baseline_json"):
            try:
                baseline = json.loads(Path(opciones["baseline_json"]).read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise CommandError("No se pudo leer el baseline.") from exc
            diferencias = []
            for nombre, esperado in baseline.get("secciones", {}).items():
                if reporte["secciones"].get(nombre) != esperado:
                    diferencias.append(nombre)
            reporte["comparacion"] = {
                "baseline_base": baseline.get("base"),
                "secciones_diferentes": diferencias,
                "coincide": not diferencias,
            }
            if diferencias:
                reporte["valido"] = False
        texto = json.dumps(reporte, ensure_ascii=False, indent=2)
        self.stdout.write(texto)
        if opciones.get("salida_json"):
            salida = Path(opciones["salida_json"]).expanduser().resolve()
            if salida.exists():
                raise CommandError("La salida ya existe; no se sobrescribe.")
            salida.parent.mkdir(parents=True, exist_ok=True)
            salida.write_text(texto + "\n", encoding="utf-8")
        if not reporte["valido"]:
            raise CommandError("La identidad/integridad del inventario no coincide con lo esperado.")
