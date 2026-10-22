"""Backfill controlado de PersonaOperativa para el laboratorio Docker."""

import os
from collections import Counter

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.recursos_humanos.services.personas_operativas_service import (
    BackfillPersonasOperativasBloqueado,
    construir_plan_vinculacion_operativa,
    ejecutar_backfill_personas_operativas,
    validar_integridad_personas_operativas,
    validar_plan_backfill_personas_operativas,
)


BASE_DESTINO = "sipres_docker"
BASES_PROTEGIDAS = {"db_sipres", "sipres_piloto", "sipres_gds_limpio"}
SETTINGS_DESTINO = "config.settings_docker"
CONFIRMACION_APLICAR = "BACKFILL_PERSONAS_OPERATIVAS_SIPRES_DOCKER"


class Command(BaseCommand):
    help = (
        "Valida, simula o aplica el backfill de PersonaOperativa exclusivamente "
        "en el laboratorio sipres_docker."
    )

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--validar", action="store_true")
        grupo.add_argument("--dry-run", action="store_true")
        grupo.add_argument("--aplicar", action="store_true")
        parser.add_argument(
            "--actor",
            help="Superusuario técnico activo responsable de una aplicación real.",
        )
        parser.add_argument(
            "--confirmar",
            help="Frase de confirmación obligatoria para --aplicar.",
        )

    @staticmethod
    def _modulo_settings():
        return (
            getattr(settings, "SETTINGS_MODULE", "")
            or os.environ.get("DJANGO_SETTINGS_MODULE", "")
        )

    def _validar_entorno(self, *, aplicar):
        nombre = str(settings.DATABASES["default"]["NAME"])
        modulo = self._modulo_settings()
        if nombre in BASES_PROTEGIDAS:
            raise CommandError("La base configurada está protegida; operación rechazada.")

        # settings_test solo se admite para las pruebas automatizadas. Nunca
        # habilita el modo de escritura del comando.
        if modulo == "config.settings_test":
            if aplicar:
                raise CommandError(
                    "--aplicar está prohibido con config.settings_test."
                )
            return

        if modulo != SETTINGS_DESTINO or nombre != BASE_DESTINO:
            raise CommandError(
                "Este comando exige config.settings_docker y la base sipres_docker."
            )

    def _imprimir_plan(self, casos, *, detallado=False):
        conteos = Counter(caso.estado for caso in casos)
        tipos = Counter(caso.origen_tipo for caso in casos)
        self.stdout.write(f"Orígenes revisados: {len(casos)}")
        self.stdout.write(f"Trabajadores: {tipos['TRABAJADOR']}")
        self.stdout.write(f"Personal externo: {tipos['PERSONAL_EXTERNO']}")
        for estado in ("EXISTENTE", "VINCULABLE", "REVISION_MANUAL", "CONFLICTO"):
            self.stdout.write(f"{estado}: {conteos[estado]}")
        if detallado:
            for caso in casos:
                identidad = (
                    f"; identidad={caso.persona_operativa_id}"
                    if caso.persona_operativa_id else ""
                )
                self.stdout.write(
                    f"{caso.estado} {caso.origen_tipo}#{caso.origen_id}"
                    f"{identidad}: {caso.motivo}"
                )

    def _imprimir_integridad(self):
        estado = validar_integridad_personas_operativas()
        self.stdout.write(f"Identidades existentes: {estado['identidades']}")
        self.stdout.write(
            f"Trabajadores sin identidad: {estado['trabajadores_sin_identidad']}"
        )
        self.stdout.write(
            f"Personal externo sin identidad: {estado['externos_sin_identidad']}"
        )
        if estado["errores"]:
            raise CommandError(
                "La verificación de integridad detectó identidades inconsistentes."
            )

    def handle(self, *args, **options):
        aplicar = options["aplicar"]
        self._validar_entorno(aplicar=aplicar)

        casos = construir_plan_vinculacion_operativa()
        self.stdout.write("Backfill de identidades operativas")
        self._imprimir_plan(casos, detallado=options["dry_run"])
        self._imprimir_integridad()
        try:
            validar_plan_backfill_personas_operativas(casos)
        except BackfillPersonasOperativasBloqueado as exc:
            raise CommandError(str(exc)) from exc

        if not aplicar:
            modo = "Simulación" if options["dry_run"] else "Validación"
            self.stdout.write(
                self.style.SUCCESS(f"{modo} terminada sin escrituras.")
            )
            return

        if options.get("confirmar") != CONFIRMACION_APLICAR:
            raise CommandError(f"Se exige --confirmar {CONFIRMACION_APLICAR}.")
        actor = get_user_model().objects.filter(
            username=options.get("actor"), is_active=True, is_superuser=True
        ).first()
        if not actor:
            raise CommandError("--actor debe identificar al superusuario técnico activo.")

        try:
            resultado = ejecutar_backfill_personas_operativas(actor=actor)
        except BackfillPersonasOperativasBloqueado as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Identidades creadas: {resultado.creados}; "
                f"ya existentes: {resultado.existentes}."
            )
        )
        self._imprimir_integridad()
