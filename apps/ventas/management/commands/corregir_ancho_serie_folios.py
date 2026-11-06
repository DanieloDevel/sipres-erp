from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError

from django.db.models import Max, Q

from apps.ventas.models import Cotizacion, RegistroFolioCotizacion, SerieFolioCotizacion
from apps.ventas.services.folios_cotizacion import corregir_ancho_numerico_serie


class Command(BaseCommand):
    help = (
        "Diagnostica o corrige de forma excepcional el ancho numérico de una "
        "serie conciliada que aún no tenga registros centrales."
    )

    def add_arguments(self, parser):
        parser.add_argument("--serie", required=True)
        parser.add_argument("--ancho-actual", type=int, required=True)
        parser.add_argument("--ancho-nuevo", type=int, required=True)
        parser.add_argument("--usuario-id", type=int)
        parser.add_argument("--motivo", default="")
        parser.add_argument("--confirmar", default="")
        parser.add_argument("--aplicar", action="store_true")

    def handle(self, *args, **options):
        clave = options["serie"].strip().upper()
        try:
            serie = SerieFolioCotizacion.objects.get(clave=clave)
        except SerieFolioCotizacion.DoesNotExist as error:
            raise CommandError("La serie indicada no existe.") from error

        registros = RegistroFolioCotizacion.objects.filter(serie_folio=serie).count()
        actual = serie.formar_folio(serie.siguiente_consecutivo)
        propuesto = (
            f"{serie.prefijo}"
            f"{serie.siguiente_consecutivo:0{options['ancho_nuevo']}d}"
        )
        conflictos_siguiente = Cotizacion.objects.filter(
            Q(consecutivo=serie.siguiente_consecutivo) | Q(folio=propuesto)
        ).count()
        maximo_cotizacion = (
            Cotizacion.objects.filter(version=1).aggregate(valor=Max("consecutivo"))["valor"]
            or 0
        )
        self.stdout.write(f"SERIE={serie.clave}")
        self.stdout.write(f"ANCHO_VIGENTE={serie.ancho_numerico}")
        self.stdout.write(f"REGISTROS_CENTRALES={registros}")
        self.stdout.write(f"SIGUIENTE_ACTUAL={actual}")
        self.stdout.write(f"SIGUIENTE_PROPUESTO={propuesto}")
        self.stdout.write(f"MAXIMO_COTIZACION_BASE={maximo_cotizacion}")
        self.stdout.write(
            "COTIZACIONES_DESDE_SIGUIENTE="
            f"{Cotizacion.objects.filter(version=1, consecutivo__gte=serie.siguiente_consecutivo).count()}"
        )
        self.stdout.write(f"CONFLICTOS_SIGUIENTE_PROPUESTO={conflictos_siguiente}")

        ancho_admisible = serie.ancho_numerico in {
            options["ancho_actual"], options["ancho_nuevo"],
        }
        seguro = bool(
            ancho_admisible
            and registros == 0
            and maximo_cotizacion < serie.siguiente_consecutivo
            and conflictos_siguiente == 0
        )
        self.stdout.write(f"APLICABLE={'SI' if seguro else 'NO'}")
        if not seguro:
            raise CommandError(
                "La serie no cumple las precondiciones para corregir el formato."
            )

        if not options["aplicar"]:
            self.stdout.write("SOLO_DIAGNOSTICO=1")
            return
        if not options.get("usuario_id"):
            raise CommandError("--usuario-id es obligatorio al aplicar la corrección.")

        try:
            usuario = get_user_model().objects.get(pk=options["usuario_id"], is_active=True)
            serie, modificada = corregir_ancho_numerico_serie(
                usuario=usuario,
                serie_clave=clave,
                ancho_actual=options["ancho_actual"],
                ancho_nuevo=options["ancho_nuevo"],
                motivo=options["motivo"],
                confirmacion=options["confirmar"],
            )
        except get_user_model().DoesNotExist as error:
            raise CommandError("El usuario de auditoría no existe o no está activo.") from error
        except (ValidationError, PermissionDenied) as error:
            raise CommandError(str(error)) from error

        estado = "CORREGIDO" if modificada else "YA_CORREGIDO"
        self.stdout.write(self.style.SUCCESS(f"RESULTADO={estado}"))
        self.stdout.write(
            f"SIGUIENTE_FOLIO={serie.formar_folio(serie.siguiente_consecutivo)}"
        )
