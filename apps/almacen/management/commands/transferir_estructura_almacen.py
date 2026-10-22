import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.almacen.models import AlmacenFisico, UbicacionAlmacen


VERSION_FORMATO = 1
CAMPOS_UBICACION = (
    "nombre",
    "codigo",
    "descripcion",
    "tipo_ubicacion",
    "rack",
    "cara",
    "espacio",
    "nivel",
    "activo",
)


def _nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


class Command(BaseCommand):
    help = (
        "Exporta desde db_sipres o importa en sipres_piloto únicamente "
        "almacenes físicos y ubicaciones, sin inventario operativo."
    )

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--exportar", metavar="ARCHIVO")
        grupo.add_argument("--importar", metavar="ARCHIVO")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Valida la importación y revierte todos sus cambios.",
        )

    def handle(self, *args, **options):
        if options["exportar"]:
            if options["dry_run"]:
                raise CommandError("--dry-run solo aplica a la importación.")
            return self._exportar(Path(options["exportar"]))
        return self._importar(Path(options["importar"]), options["dry_run"])

    def _exportar(self, ruta):
        if _nombre_base().casefold() != "db_sipres":
            raise CommandError(
                "La exportación solo puede ejecutarse contra db_sipres."
            )
        if ruta.exists():
            raise CommandError(
                "El archivo de exportación ya existe; no se sobrescribió."
            )
        if not ruta.parent.exists():
            raise CommandError("El directorio de destino no existe.")

        almacenes = list(
            AlmacenFisico.objects.filter(
                empresa__in=AlmacenFisico.Empresa.values,
            ).order_by("empresa", "nombre", "pk")
        )
        datos = {
            "version": VERSION_FORMATO,
            "origen": "db_sipres",
            "incluye_inventario": False,
            "almacenes": [],
        }
        for almacen in almacenes:
            ubicaciones = []
            for ubicacion in almacen.ubicaciones.order_by("pk"):
                fila = {campo: getattr(ubicacion, campo) for campo in CAMPOS_UBICACION}
                fila["id_origen"] = ubicacion.pk
                ubicaciones.append(fila)
            datos["almacenes"].append(
                {
                    "id_origen": almacen.pk,
                    "empresa": almacen.empresa,
                    "nombre": almacen.nombre,
                    "descripcion": almacen.descripcion,
                    "activo": almacen.activo,
                    "ubicaciones": ubicaciones,
                }
            )

        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")

        total_ubicaciones = sum(
            len(almacen["ubicaciones"]) for almacen in datos["almacenes"]
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Exportados {len(almacenes)} almacenes y "
                f"{total_ubicaciones} ubicaciones (sin inventario)."
            )
        )

    @transaction.atomic
    def _importar(self, ruta, dry_run):
        nombre_destino = _nombre_base()
        esperado = os.getenv("PILOTO_EXPECTED_DB_NAME", "sipres_piloto").strip()
        if nombre_destino != esperado or nombre_destino.casefold() == "db_sipres":
            raise CommandError(
                "La importación solo puede ejecutarse contra la base piloto esperada."
            )
        if not ruta.is_file():
            raise CommandError("No se encontró el archivo de estructura.")

        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError("El archivo de estructura no es JSON válido.") from exc
        if (
            datos.get("version") != VERSION_FORMATO
            or datos.get("origen") != "db_sipres"
            or datos.get("incluye_inventario") is not False
            or not isinstance(datos.get("almacenes"), list)
        ):
            raise CommandError("El archivo no corresponde al formato estructural permitido.")

        creados_almacenes = existentes_almacenes = 0
        creadas_ubicaciones = existentes_ubicaciones = 0
        for fila_almacen in datos["almacenes"]:
            empresa = fila_almacen.get("empresa")
            nombre = str(fila_almacen.get("nombre") or "").strip()
            if empresa not in AlmacenFisico.Empresa.values or not nombre:
                raise CommandError("El archivo contiene un almacén no operativo.")
            almacen, creado = AlmacenFisico.objects.get_or_create(
                empresa=empresa,
                nombre=nombre,
                defaults={
                    "descripcion": fila_almacen.get("descripcion"),
                    "activo": bool(fila_almacen.get("activo")),
                },
            )
            if creado:
                creados_almacenes += 1
            else:
                existentes_almacenes += 1
                esperado_almacen = (
                    fila_almacen.get("descripcion"),
                    bool(fila_almacen.get("activo")),
                )
                actual_almacen = (almacen.descripcion, almacen.activo)
                if actual_almacen != esperado_almacen:
                    raise CommandError(
                        f"El almacén existente {almacen} difiere del origen; "
                        "no se sobrescribió."
                    )

            ubicaciones = fila_almacen.get("ubicaciones")
            if not isinstance(ubicaciones, list):
                raise CommandError(f"Ubicaciones inválidas para {almacen}.")
            for fila in ubicaciones:
                nombre_ubicacion = str(fila.get("nombre") or "").strip()
                if not nombre_ubicacion:
                    raise CommandError(f"Una ubicación de {almacen} no tiene nombre.")
                defaults = {campo: fila.get(campo) for campo in CAMPOS_UBICACION}
                defaults["nombre"] = nombre_ubicacion

                conflicto_fisico = UbicacionAlmacen.objects.filter(
                    almacen=almacen,
                    rack=defaults["rack"],
                    cara=defaults["cara"],
                    espacio=defaults["espacio"],
                    nivel=defaults["nivel"],
                ).exclude(nombre=nombre_ubicacion)
                if defaults["rack"] and conflicto_fisico.exists():
                    raise CommandError(
                        f"La posición física de {nombre_ubicacion} ya pertenece a otra ubicación."
                    )

                ubicacion, creada = UbicacionAlmacen.objects.get_or_create(
                    almacen=almacen,
                    nombre=nombre_ubicacion,
                    defaults=defaults,
                )
                if creada:
                    creadas_ubicaciones += 1
                    continue
                existentes_ubicaciones += 1
                diferencias = [
                    campo
                    for campo in CAMPOS_UBICACION
                    if getattr(ubicacion, campo) != defaults[campo]
                ]
                if diferencias:
                    raise CommandError(
                        f"La ubicación existente {ubicacion} difiere en "
                        f"{', '.join(diferencias)}; no se sobrescribió."
                    )

        if dry_run:
            transaction.set_rollback(True)
        modo = "Validación" if dry_run else "Importación"
        self.stdout.write(
            self.style.SUCCESS(
                f"{modo}: almacenes creados={creados_almacenes}, "
                f"existentes={existentes_almacenes}; ubicaciones creadas="
                f"{creadas_ubicaciones}, existentes={existentes_ubicaciones}."
            )
        )
