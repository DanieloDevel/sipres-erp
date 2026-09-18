from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.recursos_humanos.services.infonavit_service import (
    DIAS_ALERTA_INFONAVIT,
    sincronizar_notificaciones_descuentos_infonavit,
)


class Command(BaseCommand):
    help = 'Sincroniza las alertas de descuentos programados de Infonavit.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--fecha',
            help='Fecha de proceso en formato AAAA-MM-DD; por defecto usa la fecha local.',
        )
        parser.add_argument(
            '--dias-anticipacion',
            type=int,
            default=DIAS_ALERTA_INFONAVIT,
            help='Días naturales de anticipación para crear alertas.',
        )

    def handle(self, *args, **options):
        fecha_texto = options['fecha']
        try:
            fecha = date.fromisoformat(fecha_texto) if fecha_texto else None
        except ValueError as error:
            raise CommandError('La fecha debe tener formato AAAA-MM-DD.') from error

        dias = options['dias_anticipacion']
        if dias < 0:
            raise CommandError('Los días de anticipación no pueden ser negativos.')

        resultado = sincronizar_notificaciones_descuentos_infonavit(
            hoy=fecha,
            dias_anticipacion=dias,
        )
        self.stdout.write(self.style.SUCCESS(
            'Alertas Infonavit sincronizadas: '
            f"{resultado['creadas']} creadas, "
            f"{resultado['actualizadas']} actualizadas y "
            f"{resultado['activas']} activas."
        ))
