"""Carga recuperable de ClaveProdServ para búsqueda; nunca activa ClaveSAT."""
import hashlib
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.ventas.models import CatalogoClaveSAT
from apps.finanzas.models import LoteCatalogoSAT
from apps.finanzas.services.catalogos_sat import _extraer_registros


class Command(BaseCommand):
    help = "Previsualiza o añade claves al catálogo informativo SAT sin activar claves operativas."

    def add_arguments(self, parser):
        parser.add_argument("archivo", help="XLSX/CSV con c_ClaveProdServ y Descripción")
        parser.add_argument("--aplicar", action="store_true", help="Confirmar altas informativas de claves faltantes")
        parser.add_argument("--sha256-esperado", default="", help="Huella aprobada del archivo de origen")
        parser.add_argument("--fuente", default="", help="Referencia de procedencia para el reporte, no certificación")

    def handle(self, *args, **options):
        ruta = Path(options["archivo"]).expanduser().resolve()
        if not ruta.is_file():
            raise CommandError(f"No existe el archivo de origen: {ruta}")
        contenido = ruta.read_bytes()
        sha256 = hashlib.sha256(contenido).hexdigest()
        esperado = options["sha256_esperado"].strip().lower()
        if esperado and esperado != sha256:
            raise CommandError("SHA-256 no coincide: no se modificaron registros.")
        registros = _extraer_registros(
            contenido, ruta.name, LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV,
        )
        invalidos = [registro for registro in registros if not registro["valido"]]
        actuales = set(CatalogoClaveSAT.objects.values_list("clave", flat=True))
        nuevos = [registro for registro in registros if registro["clave"] not in actuales]
        self.stdout.write(f"Archivo: {ruta}")
        self.stdout.write(f"Fuente declarada: {options['fuente'] or 'SIN VERIFICAR'}")
        self.stdout.write(f"SHA-256: {sha256}")
        self.stdout.write(
            f"Filas: {len(registros)} | inválidas: {len(invalidos)} | "
            f"ya existentes: {len(registros) - len(nuevos)} | altas previstas: {len(nuevos)}"
        )
        for registro in invalidos[:5]:
            self.stdout.write(f"Fila {registro['numero_fila']}: {', '.join(registro['errores'])}")
        if invalidos:
            raise CommandError("El archivo contiene filas inválidas: no se importó nada.")
        if not options["aplicar"]:
            self.stdout.write(self.style.WARNING(
                "SOLO VISTA PREVIA. Para crear claves de consulta usa --aplicar tras validar la procedencia."
            ))
            return
        # Sólo altas; nunca actualiza, borra ni promueve claves a ClaveSAT.
        modelos = [CatalogoClaveSAT(
            clave=item["clave"], descripcion=item["descripcion"],
            fecha_inicio_vigencia=item["fecha_inicio_vigencia"],
            fecha_fin_vigencia=item["fecha_fin_vigencia"],
            activo=True,
        ) for item in nuevos]
        with transaction.atomic():
            CatalogoClaveSAT.objects.bulk_create(
                modelos, batch_size=1000, ignore_conflicts=True,
            )
        self.stdout.write(self.style.SUCCESS(
            "Alta informativa completada. Las claves operativas NO se activaron. "
            f"Total en catálogo de consulta: {CatalogoClaveSAT.objects.count()}"
        ))
