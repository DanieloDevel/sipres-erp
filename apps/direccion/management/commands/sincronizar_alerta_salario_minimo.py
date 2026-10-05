from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.direccion.services.alertas_salario_minimo_service import (
    sincronizar_alerta_salario_minimo_siguiente_anio,
)


class Command(BaseCommand):
    help = (
        "Sincroniza el recordatorio de registro del salario mínimo general "
        "del siguiente año."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--fecha",
            help="Fecha de proceso en formato AAAA-MM-DD; por defecto usa la fecha local.",
        )

    def handle(self, *args, **options):
        fecha_texto = options["fecha"]
        try:
            fecha = date.fromisoformat(fecha_texto) if fecha_texto else None
        except ValueError as error:
            raise CommandError("La fecha debe tener formato AAAA-MM-DD.") from error

        resultado = sincronizar_alerta_salario_minimo_siguiente_anio(hoy=fecha)
        if not resultado["revisado"]:
            mensaje = "Fuera de la ventana anual de revisión; no se realizaron cambios."
        elif resultado["salario_registrado"]:
            mensaje = (
                f"El salario mínimo general de {resultado['anio']} ya está registrado."
            )
        elif resultado["creada"]:
            mensaje = f"Se creó el recordatorio para {resultado['anio']}."
        else:
            mensaje = f"El recordatorio para {resultado['anio']} ya existía."

        self.stdout.write(self.style.SUCCESS(mensaje))
