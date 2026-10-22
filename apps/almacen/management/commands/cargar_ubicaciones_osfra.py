import os
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.almacen.models import AlmacenFisico, UbicacionAlmacen


ALMACENES_OSFRA = {
    "Bodega 1 Planta Baja": {
        "racks": {letra: 5 for letra in "ABCDE"},
        "zonas": (
            ("Área de material", UbicacionAlmacen.TipoUbicacion.AREA, ()),
            ("Cajas de bobinas", UbicacionAlmacen.TipoUbicacion.BOBINERO, ()),
        ),
    },
    "Almacén Piso 1": {
        "racks": {letra: 5 for letra in "ABCDEFG"},
        "zonas": (
            (
                "Equipo de Protección Personal",
                UbicacionAlmacen.TipoUbicacion.PERCHERO,
                ("Perchero de EPP",),
            ),
            ("Zona de cables", UbicacionAlmacen.TipoUbicacion.AREA, ("Área de cables",)),
            ("Herramienta", UbicacionAlmacen.TipoUbicacion.PERCHERO, ("Perchero de herramienta",)),
            ("Escritorio", UbicacionAlmacen.TipoUbicacion.ESCRITORIO, ()),
            ("Lavabo", UbicacionAlmacen.TipoUbicacion.AREA, ()),
            ("Área libre izquierda", UbicacionAlmacen.TipoUbicacion.AREA, ("Área libre 1",)),
            ("Área libre derecha", UbicacionAlmacen.TipoUbicacion.AREA, ("Área libre 2",)),
        ),
    },
    "Bodega 2 Terraza": {
        "racks": {
            **{letra: 5 for letra in "ABCDEFGHIJKLMN"},
            **{letra: 3 for letra in "OPQ"},
            **{letra: 2 for letra in "RST"},
        },
        "zonas": (),
    },
    "Almacén Trasero": {
        "racks": {"A": 5},
        "zonas": (
            ("Perchero de escaleras", UbicacionAlmacen.TipoUbicacion.PERCHERO, (), 2),
            (
                "Perchero de andamios",
                UbicacionAlmacen.TipoUbicacion.PERCHERO,
                ("Perchero de andamios - Espacio 1",),
                1,
            ),
        ),
    },
}


POSICIONES_REFERENCIA = (
    ("Bodega 1 Planta Baja", None, None, "Área libre"),
    ("Almacén Trasero", None, None, "Área libre 1"),
    ("Bodega 2 Terraza", "Rack R", 3, None),
    ("Bodega 2 Terraza", "Rack S", 3, None),
    ("Bodega 2 Terraza", "Rack T", 3, None),
)


def _nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


def _slug(valor):
    normalizado = (
        valor.upper()
        .replace("Á", "A").replace("É", "E").replace("Í", "I")
        .replace("Ó", "O").replace("Ú", "U").replace("Ñ", "N")
    )
    return re.sub(r"[^A-Z0-9]+", "-", normalizado).strip("-")


class Command(BaseCommand):
    help = "Completa únicamente las posiciones físicas almacenables de los cuatro almacenes OSFRA."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Valida toda la estructura y revierte la transacción.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        nombre_base = _nombre_base()
        esperada = os.getenv("PILOTO_EXPECTED_DB_NAME", "sipres_piloto").strip()
        if nombre_base.casefold() == "db_sipres" or nombre_base != esperada:
            raise CommandError(
                "Este comando solo puede ejecutarse contra la base piloto esperada."
            )

        almacenes = {}
        for nombre in ALMACENES_OSFRA:
            try:
                almacenes[nombre] = AlmacenFisico.objects.select_for_update().get(
                    empresa=AlmacenFisico.Empresa.OSFRA,
                    nombre=nombre,
                )
            except AlmacenFisico.DoesNotExist as exc:
                raise CommandError(f"No existe OSFRA · {nombre}; no se creó otro almacén.") from exc

        creadas = existentes = retiradas = 0
        for nombre, configuracion in ALMACENES_OSFRA.items():
            almacen = almacenes[nombre]
            for letra, cantidad in configuracion["racks"].items():
                for espacio in range(1, cantidad + 1):
                    creada = self._asegurar_rack(almacen, letra, espacio)
                    creadas += int(creada)
                    existentes += int(not creada)
            for especificacion in configuracion["zonas"]:
                nombre_zona, tipo, alias, *cantidad = especificacion
                total = cantidad[0] if cantidad else 1
                for espacio in range(1, total + 1):
                    creada = self._asegurar_zona(
                        almacen, nombre_zona, tipo, alias, espacio, total
                    )
                    creadas += int(creada)
                    existentes += int(not creada)

        for nombre, rack, espacio, nombre_ubicacion in POSICIONES_REFERENCIA:
            almacen = almacenes[nombre]
            filtro = {"almacen": almacen, "activo": True}
            if rack:
                filtro.update(rack__iexact=rack, espacio=espacio)
            else:
                filtro["nombre__iexact"] = nombre_ubicacion
            candidatos = list(UbicacionAlmacen.objects.select_for_update().filter(**filtro))
            if len(candidatos) > 1:
                raise CommandError(
                    f"Hay varias ubicaciones para la referencia {nombre} / {rack or nombre_ubicacion}."
                )
            if not candidatos:
                continue
            ubicacion = candidatos[0]
            if self._tiene_referencias(ubicacion):
                raise CommandError(
                    f"No se retiró {ubicacion}: ya tiene referencias operativas."
                )
            ubicacion.activo = False
            ubicacion.save(update_fields=["activo", "actualizado_en"])
            retiradas += 1

        if options["dry_run"]:
            transaction.set_rollback(True)
        modo = "Simulación" if options["dry_run"] else "Carga"
        self.stdout.write(self.style.SUCCESS(
            f"{modo} OSFRA: {creadas} ubicaciones creadas, {existentes} existentes, "
            f"{retiradas} referencias visuales retiradas de selección."
        ))

    def _asegurar_rack(self, almacen, letra, espacio):
        rack = f"Rack {letra}"
        candidatos = list(
            UbicacionAlmacen.objects.select_for_update().filter(
                almacen=almacen,
                rack__iexact=rack,
                cara__isnull=True,
                espacio=espacio,
                nivel__isnull=True,
            )
        )
        if len(candidatos) > 1:
            raise CommandError(f"Posición duplicada: {almacen} / {rack} / {espacio}.")
        if candidatos:
            if not candidatos[0].activo:
                raise CommandError(f"La posición esperada está inactiva: {candidatos[0]}.")
            return False
        self.stdout.write(f"  + {almacen.nombre}: {rack} / Espacio {espacio}")
        UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre=f"{rack} - Espacio {espacio}",
            codigo=f"OSFRA-{_slug(almacen.nombre)}-RACK-{letra}-E{espacio:02d}",
            descripcion="Posición física de almacenamiento confirmada en inspección OSFRA.",
            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.RACK,
            rack=rack,
            espacio=espacio,
            activo=True,
        )
        return True

    def _asegurar_zona(self, almacen, nombre, tipo, alias, espacio, total):
        nombres = [nombre, *alias]
        if total > 1:
            nombres = [f"{item} - Espacio {espacio}" for item in nombres]
        candidatos = list(
            UbicacionAlmacen.objects.select_for_update().filter(
                almacen=almacen,
                nombre__in=nombres,
            )
        )
        if len(candidatos) > 1:
            raise CommandError(f"Zona duplicada: {almacen} / {nombre} / {espacio}.")
        if candidatos:
            if not candidatos[0].activo:
                raise CommandError(f"La zona esperada está inactiva: {candidatos[0]}.")
            return False
        nombre_fila = f"{nombre} - Espacio {espacio}" if total > 1 else nombre
        self.stdout.write(f"  + {almacen.nombre}: {nombre_fila}")
        UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre=nombre_fila,
            codigo=f"OSFRA-{_slug(almacen.nombre)}-{_slug(nombre)}-E{espacio:02d}",
            descripcion="Zona física de almacenamiento confirmada en inspección OSFRA.",
            tipo_ubicacion=tipo,
            rack=nombre if total > 1 else None,
            espacio=espacio if total > 1 else None,
            activo=True,
        )
        return True

    @staticmethod
    def _tiene_referencias(ubicacion):
        return any(
            (
                ubicacion.existencias.exists(),
                ubicacion.productos_predeterminados.exists(),
                ubicacion.paquetes_resguardados.exists(),
                ubicacion.contenidos_paquetes_destinados.exists(),
            )
        )
