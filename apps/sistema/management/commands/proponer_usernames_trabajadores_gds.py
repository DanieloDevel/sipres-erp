from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.recursos_humanos.models import Trabajador
from apps.sistema.services.credenciales_iniciales import proponer_usernames


class Command(BaseCommand):
    help = "Muestra una vista previa no secreta de usernames para trabajadores sin cuenta."

    def add_arguments(self, parser):
        parser.add_argument("--esperados", type=int, default=19)

    def handle(self, *args, **opts):
        trabajadores = list(Trabajador.objects.filter(
            activo=True, usuario__isnull=True,
        ).exclude(estado_laboral__in=("BAJA", "FINIQUITADO")).order_by("pk"))
        if len(trabajadores) != opts["esperados"]:
            raise CommandError("La cantidad de identidades candidatas no coincide con la revisión autorizada.")
        ocupados = get_user_model().objects.values_list("username", flat=True)
        propuestas = proponer_usernames(trabajadores, ocupados)
        self.stdout.write("trabajador_id | username propuesto")
        for trabajador in trabajadores:
            self.stdout.write(f"{trabajador.pk} | {propuestas[trabajador.pk]}")
        self.stdout.write(self.style.SUCCESS("Vista previa únicamente; no se realizaron escrituras."))
