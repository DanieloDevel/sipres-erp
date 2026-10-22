import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.almacen.models import CategoriaAlmacen, UnidadMedidaAlmacen


VERSION_FORMATO = 1


def _nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


class Command(BaseCommand):
    help = (
        "Transfiere únicamente categorías y unidades de Almacén desde "
        "db_sipres hacia la base piloto, sin productos ni inventario."
    )

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--exportar", metavar="ARCHIVO")
        grupo.add_argument("--importar", metavar="ARCHIVO")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        if options["exportar"]:
            if options["dry_run"]:
                raise CommandError("--dry-run solo aplica a la importación.")
            return self._exportar(Path(options["exportar"]))
        return self._importar(Path(options["importar"]), options["dry_run"])

    def _exportar(self, ruta):
        if _nombre_base().casefold() != "db_sipres":
            raise CommandError("La exportación solo puede ejecutarse contra db_sipres.")
        if ruta.exists():
            raise CommandError("El archivo ya existe; no se sobrescribió.")
        if not ruta.parent.exists():
            raise CommandError("El directorio de destino no existe.")

        datos = {
            "version": VERSION_FORMATO,
            "origen": "db_sipres",
            "incluye_productos": False,
            "incluye_inventario": False,
            "categorias": list(
                CategoriaAlmacen.objects.order_by("pk").values(
                    "nombre", "descripcion", "activo"
                )
            ),
            "unidades": list(
                UnidadMedidaAlmacen.objects.order_by("pk").values(
                    "nombre", "clave", "descripcion", "activo"
                )
            ),
        }
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")
        self.stdout.write(self.style.SUCCESS(
            f"Exportadas {len(datos['categorias'])} categorías y "
            f"{len(datos['unidades'])} unidades (sin productos ni inventario)."
        ))

    @transaction.atomic
    def _importar(self, ruta, dry_run):
        nombre_destino = _nombre_base()
        esperado = os.getenv("PILOTO_EXPECTED_DB_NAME", "sipres_piloto").strip()
        if nombre_destino != esperado or nombre_destino.casefold() == "db_sipres":
            raise CommandError("La importación solo puede ejecutarse en la base piloto esperada.")
        if not ruta.is_file():
            raise CommandError("No se encontró el archivo de catálogos.")
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError("El archivo de catálogos no es JSON válido.") from exc
        if (
            datos.get("version") != VERSION_FORMATO
            or datos.get("origen") != "db_sipres"
            or datos.get("incluye_productos") is not False
            or datos.get("incluye_inventario") is not False
            or not isinstance(datos.get("categorias"), list)
            or not isinstance(datos.get("unidades"), list)
        ):
            raise CommandError("El archivo no corresponde al formato permitido.")

        resumen = {"categorias_creadas": 0, "categorias_existentes": 0,
                   "unidades_creadas": 0, "unidades_existentes": 0}
        for fila in datos["categorias"]:
            nombre = " ".join(str(fila.get("nombre") or "").split())
            if not nombre:
                raise CommandError("Una categoría no tiene nombre.")
            coincidencias = CategoriaAlmacen.objects.filter(nombre__iexact=nombre)
            if coincidencias.count() > 1:
                raise CommandError(f"Hay categorías duplicadas para {nombre}.")
            categoria = coincidencias.first()
            valores = {"descripcion": fila.get("descripcion"), "activo": bool(fila.get("activo"))}
            if categoria:
                resumen["categorias_existentes"] += 1
                if categoria.nombre != nombre or any(getattr(categoria, k) != v for k, v in valores.items()):
                    raise CommandError(f"La categoría existente {nombre} difiere del origen; no se sobrescribió.")
            else:
                CategoriaAlmacen.objects.create(nombre=nombre, **valores)
                resumen["categorias_creadas"] += 1

        for fila in datos["unidades"]:
            nombre = " ".join(str(fila.get("nombre") or "").split())
            clave = str(fila.get("clave") or "").strip().upper()
            if not nombre or not clave:
                raise CommandError("Una unidad no tiene nombre o clave.")
            coincidencias = UnidadMedidaAlmacen.objects.filter(clave__iexact=clave)
            if coincidencias.count() > 1:
                raise CommandError(f"Hay unidades duplicadas para {clave}.")
            unidad = coincidencias.first()
            valores = {"nombre": nombre, "descripcion": fila.get("descripcion"),
                       "activo": bool(fila.get("activo"))}
            if unidad:
                resumen["unidades_existentes"] += 1
                if unidad.clave != clave or any(getattr(unidad, k) != v for k, v in valores.items()):
                    raise CommandError(f"La unidad existente {clave} difiere del origen; no se sobrescribió.")
            else:
                UnidadMedidaAlmacen.objects.create(clave=clave, **valores)
                resumen["unidades_creadas"] += 1

        if dry_run:
            transaction.set_rollback(True)
        modo = "Validación" if dry_run else "Importación"
        self.stdout.write(self.style.SUCCESS(
            f"{modo}: categorías creadas={resumen['categorias_creadas']}, "
            f"existentes={resumen['categorias_existentes']}; unidades creadas="
            f"{resumen['unidades_creadas']}, existentes={resumen['unidades_existentes']}."
        ))
