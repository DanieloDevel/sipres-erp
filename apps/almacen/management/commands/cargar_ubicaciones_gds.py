import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.almacen.models import AlmacenFisico, UbicacionAlmacen


RACKS_PRINCIPAL = {
    "A": {None: 5}, "B": {None: 5}, "C": {None: 8}, "D": {None: 7},
    "E": {"FRENTE": 5, "TRASERO": 5},
    "F": {"FRENTE": 6, "TRASERO": 6},
    "G": {"FRENTE": 5, "TRASERO": 5, "LATERAL": 5},
    "H": {None: 4}, "I": {None: 5}, "J": {None: 5}, "K": {None: 5},
    "L": {None: 5}, "M": {None: 6}, "N": {None: 6}, "O": {None: 9},
    "P": {None: 9}, "Q": {None: 3}, "R": {None: 22},
}
RACKS_TRASERO = {
    "A": 9, "B": 8, "C": 5, "D": 5,
    "E": 5, "F": 9, "G": 9, "H": 9,
}
BOBINEROS_TRASERO = {"A": 4, "B": 4, "C": 3}

ZONAS_PRINCIPAL = (
    ("Escritorio Cámaras", UbicacionAlmacen.TipoUbicacion.ESCRITORIO, ()),
    ("Cajonera", UbicacionAlmacen.TipoUbicacion.GABETA, ()),
    ("Librero", UbicacionAlmacen.TipoUbicacion.AREA, ()),
    ("Área Libre", UbicacionAlmacen.TipoUbicacion.AREA, ()),
)
ZONAS_TRASERO = (
    ("Área Libre", UbicacionAlmacen.TipoUbicacion.AREA, ()),
    ("Fierros Pedaseria", UbicacionAlmacen.TipoUbicacion.AREA, ("Pedaceria Fierros",)),
    ("Tubos Pedaseria", UbicacionAlmacen.TipoUbicacion.AREA, ("Pedaceria Tubos",)),
    ("Cajón tubos", UbicacionAlmacen.TipoUbicacion.GABETA, ()),
    ("Perchero de Escaleras", UbicacionAlmacen.TipoUbicacion.PERCHERO, ()),
)


def _slug(valor):
    return re.sub(r"[^A-Z0-9]+", "-", valor.upper()).strip("-")


class Command(BaseCommand):
    help = "Normaliza y completa las ubicaciones físicas vigentes de los almacenes GDS."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Muestra el resultado y revierte la transacción.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        principal = self._almacen("Almacén Principal")
        trasero = self._almacen("Almacén Trasero")
        movidas = self._mover_ubicaciones_trasero(principal, trasero)
        creadas = desactivadas = 0
        actualizadas = movidas

        for almacen, clave, racks in (
            (principal, "PRINCIPAL", RACKS_PRINCIPAL),
            (trasero, "TRASERO", RACKS_TRASERO),
        ):
            for letra, configuracion in racks.items():
                caras = configuracion if isinstance(configuracion, dict) else {None: configuracion}
                for cara, cantidad in caras.items():
                    resultado = self._normalizar_grupo(
                        almacen, clave, f"Rack {letra}", cantidad,
                        UbicacionAlmacen.TipoUbicacion.RACK, cara=cara,
                    )
                    creadas += resultado[0]
                    actualizadas += resultado[1]
                    desactivadas += resultado[2]

        for letra, cantidad in BOBINEROS_TRASERO.items():
            resultado = self._normalizar_grupo(
                trasero, "TRASERO", f"Bobinero {letra}", cantidad,
                UbicacionAlmacen.TipoUbicacion.BOBINERO,
            )
            creadas += resultado[0]
            actualizadas += resultado[1]
            desactivadas += resultado[2]

        for almacen, clave, zonas in (
            (principal, "PRINCIPAL", ZONAS_PRINCIPAL),
            (trasero, "TRASERO", ZONAS_TRASERO),
        ):
            for nombre, tipo, alias in zonas:
                resultado = self._normalizar_zona(almacen, clave, nombre, tipo, alias)
                creadas += resultado[0]
                actualizadas += resultado[1]
                desactivadas += resultado[2]

        demo = AlmacenFisico.objects.filter(nombre="Almacén demo Site Survey").first()
        self.stdout.write(self.style.SUCCESS(
            f"Ubicaciones GDS: {creadas} creadas, {actualizadas} normalizadas, "
            f"{desactivadas} duplicadas sin uso desactivadas."
        ))
        if demo:
            self.stdout.write(
                "Datos demo preservados y aislados por empresa no operativa: "
                f"{demo.ubicaciones.count()} ubicación(es), "
                f"{demo.ubicaciones.filter(existencias__isnull=False).distinct().count()} "
                "ubicación(es) con existencias."
            )
        if options["dry_run"]:
            transaction.set_rollback(True)
            self.stdout.write(self.style.WARNING(
                "Simulación revertida; no se guardaron cambios."
            ))

    def _almacen(self, nombre):
        try:
            return AlmacenFisico.objects.get(
                empresa=AlmacenFisico.Empresa.GDS,
                nombre=nombre,
            )
        except AlmacenFisico.DoesNotExist as exc:
            raise CommandError(f"No existe GDS · {nombre}.") from exc

    def _mover_ubicaciones_trasero(self, principal, trasero):
        movidas = 0
        for ubicacion in principal.ubicaciones.filter(nombre__startswith="AT -"):
            ubicacion.almacen = trasero
            ubicacion.nombre = ubicacion.nombre.removeprefix("AT -").strip()
            ubicacion.codigo = (ubicacion.codigo or "").removeprefix("AT -").strip() or None
            ubicacion.save(update_fields=["almacen", "nombre", "codigo", "actualizado_en"])
            movidas += 1
        return movidas

    def _normalizar_grupo(self, almacen, clave, etiqueta, cantidad, tipo, cara=None):
        candidatos = list(
            almacen.ubicaciones.filter(rack__iexact=etiqueta, cara=cara).order_by("pk")
        )
        usados = set()
        creadas = actualizadas = desactivadas = 0

        for espacio in range(1, cantidad + 1):
            ubicacion = next(
                (u for u in candidatos if u.pk not in usados and u.espacio == espacio),
                None,
            )
            if ubicacion is None:
                ubicacion = next(
                    (
                        u for u in candidatos
                        if u.pk not in usados and u.espacio is None
                        and re.search(
                            rf"(?:Frente|Trasero|Lateral)\s+{espacio}$",
                            u.nombre,
                            re.IGNORECASE,
                        )
                    ),
                    None,
                )
            if ubicacion is None:
                ubicacion = next(
                    (u for u in candidatos if u.pk not in usados and u.espacio is None),
                    None,
                )

            orientacion = f" · {cara.title()}" if cara else ""
            sufijo_codigo = f"-{cara}" if cara else ""
            nombre = f"{etiqueta}{orientacion} · Espacio {espacio}"
            codigo = f"GDS-{clave}-{_slug(etiqueta)}{sufijo_codigo}-E{espacio:02d}"
            if ubicacion is None:
                ubicacion = UbicacionAlmacen.objects.create(
                    almacen=almacen,
                    nombre=nombre,
                    codigo=codigo,
                    descripcion="Ubicación física conforme al mapa vigente de GDS.",
                    tipo_ubicacion=tipo,
                    rack=etiqueta,
                    cara=cara,
                    espacio=espacio,
                    activo=True,
                )
                candidatos.append(ubicacion)
                creadas += 1
            else:
                cambios = {
                    "nombre": nombre, "codigo": codigo, "tipo_ubicacion": tipo,
                    "rack": etiqueta, "cara": cara, "espacio": espacio, "activo": True,
                }
                if any(getattr(ubicacion, campo) != valor for campo, valor in cambios.items()):
                    for campo, valor in cambios.items():
                        setattr(ubicacion, campo, valor)
                    ubicacion.save(update_fields=[*cambios, "actualizado_en"])
                    actualizadas += 1
            usados.add(ubicacion.pk)

        for ubicacion in candidatos:
            if ubicacion.pk in usados or not ubicacion.activo:
                continue
            if ubicacion.existencias.exists() or ubicacion.productos_predeterminados.exists():
                self.stderr.write(self.style.WARNING(
                    f"No se desactivó {ubicacion}: conserva referencias operativas."
                ))
                continue
            ubicacion.activo = False
            ubicacion.save(update_fields=["activo", "actualizado_en"])
            desactivadas += 1
        return creadas, actualizadas, desactivadas

    def _normalizar_zona(self, almacen, clave, nombre, tipo, alias):
        nombre_ubicacion = f"{nombre} · Espacio 1"
        candidatos = list(
            almacen.ubicaciones.filter(
                nombre__in=(nombre, nombre_ubicacion, *alias)
            ).order_by("pk")
        )
        if tipo == UbicacionAlmacen.TipoUbicacion.PERCHERO:
            candidatos.extend(list(
                almacen.ubicaciones.filter(rack__iexact="Perchero de Escaleras")
                .exclude(pk__in=[u.pk for u in candidatos]).order_by("pk")
            ))
        ubicacion = candidatos[0] if candidatos else None
        codigo = f"GDS-{clave}-{_slug(nombre)}-E01"
        rack = "Perchero de Escaleras" if tipo == UbicacionAlmacen.TipoUbicacion.PERCHERO else None
        creadas = actualizadas = desactivadas = 0
        if ubicacion is None:
            ubicacion = UbicacionAlmacen.objects.create(
                almacen=almacen, nombre=nombre_ubicacion, codigo=codigo,
                descripcion="Zona física de almacenamiento conforme al mapa vigente de GDS.",
                tipo_ubicacion=tipo, rack=rack, espacio=1, activo=True,
            )
            creadas = 1
        else:
            cambios = {
                "nombre": nombre_ubicacion, "codigo": codigo,
                "tipo_ubicacion": tipo, "rack": rack, "espacio": 1, "activo": True,
            }
            if any(getattr(ubicacion, campo) != valor for campo, valor in cambios.items()):
                for campo, valor in cambios.items():
                    setattr(ubicacion, campo, valor)
                ubicacion.save(update_fields=[*cambios, "actualizado_en"])
                actualizadas = 1

        for extra in candidatos[1:]:
            if extra.existencias.exists() or extra.productos_predeterminados.exists():
                self.stderr.write(self.style.WARNING(
                    f"No se desactivó {extra}: conserva referencias operativas."
                ))
                continue
            if extra.activo:
                extra.activo = False
                extra.save(update_fields=["activo", "actualizado_en"])
                desactivadas += 1
        return creadas, actualizadas, desactivadas
