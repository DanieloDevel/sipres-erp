from django.core.management.base import BaseCommand

from apps.recursos_humanos.services.alertas_documentos_service import (
    sincronizar_alertas_documentos,
)


class Command(BaseCommand):
    help = (
        'Sincroniza las alertas de vencimiento y renovación '
        'de documentos de trabajadores.'
    )

    def handle(self, *args, **options):
        resultado = sincronizar_alertas_documentos()

        self.stdout.write(
            self.style.SUCCESS(
                'Alertas documentales sincronizadas: '
                f'{resultado["documentos_revisados"]} '
                'documentos revisados y '
                f'{resultado["notificaciones_creadas"]} '
                'notificaciones nuevas.'
            )
        )
