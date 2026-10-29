import json
import re
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.ventas.models import (
    Cotizacion,
    RegistroFolioCotizacion,
    SerieFolioCotizacion,
)


class Command(BaseCommand):
    help = (
        "Diagnostica, sin escribir, la conciliacion entre cotizaciones, registro "
        "central y un archivo JSON opcional de la libreta manual."
    )

    def add_arguments(self, parser):
        parser.add_argument("--serie", default="GDS_XAL")
        parser.add_argument(
            "--archivo",
            help="JSON opcional con una lista de objetos que incluyan al menos 'folio'.",
        )
        parser.add_argument("--json", action="store_true", dest="salida_json")

    def handle(self, *args, **options):
        try:
            serie = SerieFolioCotizacion.objects.get(clave=options["serie"])
        except SerieFolioCotizacion.DoesNotExist as error:
            raise CommandError("La serie indicada no existe; no se modifico ningun dato.") from error

        manuales = self._leer_archivo(options.get("archivo"))
        patron = re.compile(
            rf"^{re.escape(serie.prefijo)}(?P<numero>\d{{{serie.ancho_numerico}}})$"
        )
        registros = list(
            RegistroFolioCotizacion.objects.filter(serie_folio=serie)
            .select_related("cotizacion")
            .order_by("consecutivo")
        )
        cotizaciones_base = list(
            Cotizacion.objects.filter(version=1)
            .only("pk", "folio", "consecutivo", "version")
            .order_by("consecutivo", "pk")
        )
        registro_por_consecutivo = {item.consecutivo: item for item in registros}
        conflictos = []
        formatos_invalidos = []
        sin_registro = []
        protegidas_sin_registro = []
        corte = serie.ultimo_consecutivo_protegido

        for cotizacion in cotizaciones_base:
            if not cotizacion.folio or not patron.fullmatch(cotizacion.folio):
                formatos_invalidos.append(
                    {"origen": "SIPRES", "id": cotizacion.pk, "folio": cotizacion.folio}
                )
            registro = registro_por_consecutivo.get(cotizacion.consecutivo)
            if registro is None:
                destino = (
                    protegidas_sin_registro
                    if corte is not None and cotizacion.consecutivo <= corte
                    else sin_registro
                )
                destino.append({
                    "cotizacion_id": cotizacion.pk,
                    "folio": cotizacion.folio,
                    "protegida_por_corte": destino is protegidas_sin_registro,
                })
            elif registro.cotizacion_id not in (None, cotizacion.pk):
                conflictos.append({
                    "tipo": "COTIZACION_DIFERENTE",
                    "folio": cotizacion.folio,
                    "cotizacion_id": cotizacion.pk,
                    "registro_cotizacion_id": registro.cotizacion_id,
                })

        folios_manuales = [str(item.get("folio") or "").strip() for item in manuales]
        duplicados_manuales = sorted(
            folio for folio, cantidad in Counter(folios_manuales).items()
            if folio and cantidad > 1
        )
        for indice, item in enumerate(manuales, start=1):
            folio = str(item.get("folio") or "").strip()
            coincidencia = patron.fullmatch(folio)
            if not coincidencia:
                formatos_invalidos.append(
                    {"origen": "LIBRETA", "fila": indice, "folio": folio}
                )
                continue
            consecutivo = int(coincidencia.group("numero"))
            registro = registro_por_consecutivo.get(consecutivo)
            cotizacion = next(
                (c for c in cotizaciones_base if c.consecutivo == consecutivo), None
            )
            if registro or cotizacion:
                conflictos.append({
                    "tipo": "FOLIO_YA_PRESENTE",
                    "folio": folio,
                    "registro_id": getattr(registro, "pk", None),
                    "cotizacion_id": getattr(cotizacion, "pk", None),
                })

        registro_9841 = registro_por_consecutivo.get(9841)
        cotizacion_9841 = next(
            (c for c in cotizaciones_base if c.consecutivo == 9841), None
        )
        reporte = {
            "solo_lectura": True,
            "serie": serie.clave,
            "serie_activa": serie.activa,
            "serie_conciliada": serie.conciliada,
            "confirmacion_administrativa": serie.confirmacion_administrativa,
            "ultimo_consecutivo_protegido": corte,
            "siguiente_consecutivo": serie.siguiente_consecutivo,
            "conteos": {
                "registros": len(registros),
                "cotizaciones_base": len(cotizaciones_base),
                "folios_libreta": len(manuales),
                "cotizaciones_sin_registro": len(sin_registro),
                "cotizaciones_protegidas_sin_registro": len(protegidas_sin_registro),
                "conflictos": len(conflictos),
                "formatos_invalidos": len(formatos_invalidos),
            },
            "duplicados_libreta": duplicados_manuales,
            "formatos_invalidos": formatos_invalidos,
            "conflictos": conflictos,
            "cotizaciones_sin_registro": sin_registro,
            "cotizaciones_protegidas_sin_registro": protegidas_sin_registro,
            "folio_09841": {
                "registro_id": getattr(registro_9841, "pk", None),
                "registro_estado": getattr(registro_9841, "estado", None),
                "cotizacion_id": getattr(cotizacion_9841, "pk", None),
                "cotizacion_folio": getattr(cotizacion_9841, "folio", None),
            },
            "bloquea_activacion": bool(
                conflictos or formatos_invalidos or duplicados_manuales or sin_registro
                or not serie.confirmacion_administrativa
                or corte is None
            ),
        }
        contenido = json.dumps(reporte, ensure_ascii=False, indent=2, default=str)
        self.stdout.write(contenido if options["salida_json"] else self._resumen(reporte))

    @staticmethod
    def _leer_archivo(ruta):
        if not ruta:
            return []
        archivo = Path(ruta)
        if not archivo.is_file():
            raise CommandError("El archivo de libreta indicado no existe.")
        try:
            contenido = json.loads(archivo.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise CommandError("El archivo de libreta no es JSON UTF-8 valido.") from error
        if not isinstance(contenido, list) or not all(
            isinstance(item, dict) for item in contenido
        ):
            raise CommandError("El archivo debe contener una lista JSON de objetos.")
        return contenido

    @staticmethod
    def _resumen(reporte):
        conteos = reporte["conteos"]
        return (
            f"Serie: {reporte['serie']}\n"
            f"Registros centrales: {conteos['registros']}\n"
            f"Cotizaciones base: {conteos['cotizaciones_base']}\n"
            f"Cotizaciones sin registro: {conteos['cotizaciones_sin_registro']}\n"
            f"Cotizaciones protegidas solo por corte: {conteos['cotizaciones_protegidas_sin_registro']}\n"
            f"Conflictos: {conteos['conflictos']}\n"
            f"Formatos invalidos: {conteos['formatos_invalidos']}\n"
            f"Folio 09841: {reporte['folio_09841']}\n"
            f"Bloquea activacion: {'SI' if reporte['bloquea_activacion'] else 'NO'}"
        )
