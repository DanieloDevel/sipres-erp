from collections import Counter

from django.core.management.base import BaseCommand

from apps.recursos_humanos.services.personas_operativas_service import (
    construir_plan_vinculacion_operativa,
)


class Command(BaseCommand):
    help = (
        "Diagnostica, sin escrituras, la futura vinculación de trabajadores y "
        "personal externo con PersonaOperativa."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--mostrar-casos",
            action="store_true",
            help="Muestra identificadores internos y motivos; nunca muestra datos personales.",
        )

    def handle(self, *args, **options):
        casos = construir_plan_vinculacion_operativa()
        totales = Counter(caso.estado for caso in casos)
        tipos = Counter(caso.origen_tipo for caso in casos)

        self.stdout.write("Diagnóstico de identidades operativas (solo lectura)")
        self.stdout.write(f"Orígenes revisados: {len(casos)}")
        self.stdout.write(f"Trabajadores: {tipos['TRABAJADOR']}")
        self.stdout.write(f"Personal externo: {tipos['PERSONAL_EXTERNO']}")
        for estado in ("EXISTENTE", "VINCULABLE", "REVISION_MANUAL", "CONFLICTO"):
            self.stdout.write(f"{estado}: {totales[estado]}")

        if options["mostrar_casos"]:
            for caso in casos:
                persona = (
                    f"; identidad={caso.persona_operativa_id}"
                    if caso.persona_operativa_id else ""
                )
                self.stdout.write(
                    f"{caso.estado} {caso.origen_tipo}#{caso.origen_id}{persona}: "
                    f"{caso.motivo}"
                )

        if totales["REVISION_MANUAL"] or totales["CONFLICTO"]:
            self.stdout.write(self.style.WARNING(
                "Hay casos que deben revisarse antes de cualquier backfill."
            ))
        else:
            self.stdout.write(self.style.SUCCESS(
                "No se detectaron ambigüedades. Este comando no creó registros."
            ))
