from datetime import date, datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from openpyxl import load_workbook

from apps.ventas.models import CatalogoClaveSAT


NOMBRE_HOJA = "c_ClaveProdServ"
TAMANO_LOTE = 1000


def limpiar_texto(valor):
    if valor is None:
        return ""

    return str(valor).strip()


def normalizar_clave(valor):
    valor = limpiar_texto(valor)

    # Excel a veces puede interpretar números como 39121011.0
    if valor.endswith(".0"):
        valor = valor[:-2]

    valor = "".join(
        caracter
        for caracter in valor
        if caracter.isdigit()
    )

    if len(valor) != 8:
        return ""

    return valor


def convertir_fecha(valor):
    if not valor:
        return None

    if isinstance(valor, datetime):
        return valor.date()

    if isinstance(valor, date):
        return valor

    texto = limpiar_texto(valor)

    formatos = [
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
    ]

    for formato in formatos:
        try:
            return datetime.strptime(
                texto,
                formato,
            ).date()
        except ValueError:
            continue

    return None


def normalizar_encabezado(valor):
    texto = limpiar_texto(valor).lower()

    reemplazos = {
        "á": "a",
        "é": "e",
        "í": "i",
        "ó": "o",
        "ú": "u",
    }

    for original, nuevo in reemplazos.items():
        texto = texto.replace(
            original,
            nuevo,
        )

    return texto


class Command(BaseCommand):
    help = (
        "Importa el catálogo c_ClaveProdServ del SAT "
        "desde un archivo Excel CFDI 4.0."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "archivo",
            type=str,
            help="Ruta al archivo XLSX del catálogo SAT.",
        )

    def handle(self, *args, **options):
        ruta = Path(
            options["archivo"]
        ).expanduser().resolve()

        if not ruta.exists():
            raise CommandError(
                f"No existe el archivo: {ruta}"
            )

        self.stdout.write(
            f"Leyendo catálogo SAT: {ruta}"
        )

        try:
            workbook = load_workbook(
                filename=ruta,
                read_only=True,
                data_only=True,
            )
        except Exception as error:
            raise CommandError(
                f"No se pudo abrir el Excel: {error}"
            ) from error

        if NOMBRE_HOJA not in workbook.sheetnames:
            raise CommandError(
                f'No existe la hoja "{NOMBRE_HOJA}". '
                f"Hojas encontradas: {', '.join(workbook.sheetnames)}"
            )

        hoja = workbook[NOMBRE_HOJA]

        encabezados = None
        fila_encabezados = None

        # El catálogo SAT puede traer líneas informativas
        # antes de la tabla. Buscamos el encabezado real.
        for numero_fila, fila in enumerate(
            hoja.iter_rows(
                min_row=1,
                max_row=30,
                values_only=True,
            ),
            start=1,
        ):
            valores = [
                normalizar_encabezado(valor)
                for valor in fila
            ]

            if (
                "c_claveprodserv" in valores
                and "descripcion" in valores
            ):
                encabezados = {
                    valor: indice
                    for indice, valor in enumerate(
                        valores
                    )
                    if valor
                }

                fila_encabezados = numero_fila
                break

        if not encabezados:
            raise CommandError(
                "No se encontró la fila de encabezados "
                "del catálogo c_ClaveProdServ."
            )

        self.stdout.write(
            f"Encabezados encontrados en fila {fila_encabezados}."
        )

        def indice(*nombres):
            for nombre in nombres:
                nombre = normalizar_encabezado(
                    nombre
                )

                if nombre in encabezados:
                    return encabezados[nombre]

            return None

        idx_clave = indice(
            "c_ClaveProdServ"
        )

        idx_descripcion = indice(
            "Descripción"
        )

        idx_palabras = indice(
            "Palabras similares"
        )

        idx_inicio = indice(
            "FechaInicioVigencia",
            "Fecha inicio de vigencia",
        )

        idx_fin = indice(
            "FechaFinVigencia",
            "Fecha fin de vigencia",
        )

        idx_iva = indice(
            "Incluir IVA trasladado"
        )

        idx_ieps = indice(
            "Incluir IEPS trasladado"
        )

        idx_complemento = indice(
            "Complemento que debe incluir"
        )

        if idx_clave is None or idx_descripcion is None:
            raise CommandError(
                "El Excel no contiene las columnas "
                "c_ClaveProdServ y Descripción."
            )

        # Cargamos las claves existentes una sola vez.
        existentes = {
            objeto.clave: objeto
            for objeto in CatalogoClaveSAT.objects.all()
        }

        nuevos = []
        actualizados = []

        claves_archivo = set()

        filas_validas = 0
        filas_ignoradas = 0

        for fila in hoja.iter_rows(
            min_row=fila_encabezados + 1,
            values_only=True,
        ):
            clave = normalizar_clave(
                fila[idx_clave]
            )

            descripcion = limpiar_texto(
                fila[idx_descripcion]
            )

            if not clave or not descripcion:
                filas_ignoradas += 1
                continue

            if clave in claves_archivo:
                continue

            claves_archivo.add(clave)
            filas_validas += 1

            palabras_similares = (
                limpiar_texto(fila[idx_palabras])
                if idx_palabras is not None
                else ""
            )

            fecha_inicio = (
                convertir_fecha(fila[idx_inicio])
                if idx_inicio is not None
                else None
            )

            fecha_fin = (
                convertir_fecha(fila[idx_fin])
                if idx_fin is not None
                else None
            )

            incluir_iva = (
                limpiar_texto(fila[idx_iva])
                if idx_iva is not None
                else ""
            )

            incluir_ieps = (
                limpiar_texto(fila[idx_ieps])
                if idx_ieps is not None
                else ""
            )

            complemento = (
                limpiar_texto(fila[idx_complemento])
                if idx_complemento is not None
                else ""
            )

            datos = {
                "descripcion": descripcion,
                "palabras_similares": palabras_similares,
                "fecha_inicio_vigencia": fecha_inicio,
                "fecha_fin_vigencia": fecha_fin,
                "incluir_iva_trasladado": incluir_iva,
                "incluir_ieps_trasladado": incluir_ieps,
                "complemento": complemento,
                "activo": True,
            }

            existente = existentes.get(
                clave
            )

            if existente:
                cambio = False

                for campo, valor in datos.items():
                    if getattr(
                        existente,
                        campo,
                    ) != valor:
                        setattr(
                            existente,
                            campo,
                            valor,
                        )
                        cambio = True

                if cambio:
                    actualizados.append(
                        existente
                    )

            else:
                nuevos.append(
                    CatalogoClaveSAT(
                        clave=clave,
                        **datos,
                    )
                )

        workbook.close()

        self.stdout.write(
            ""
        )

        self.stdout.write(
            f"Registros válidos encontrados: {filas_validas}"
        )

        self.stdout.write(
            f"Nuevas claves: {len(nuevos)}"
        )

        self.stdout.write(
            f"Claves a actualizar: {len(actualizados)}"
        )

        self.stdout.write(
            f"Filas ignoradas: {filas_ignoradas}"
        )

        with transaction.atomic():

            if nuevos:
                CatalogoClaveSAT.objects.bulk_create(
                    nuevos,
                    batch_size=TAMANO_LOTE,
                )

            if actualizados:
                CatalogoClaveSAT.objects.bulk_update(
                    actualizados,
                    [
                        "descripcion",
                        "palabras_similares",
                        "fecha_inicio_vigencia",
                        "fecha_fin_vigencia",
                        "incluir_iva_trasladado",
                        "incluir_ieps_trasladado",
                        "complemento",
                        "activo",
                    ],
                    batch_size=TAMANO_LOTE,
                )

        total = CatalogoClaveSAT.objects.count()

        self.stdout.write(
            ""
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Catálogo SAT importado correctamente."
            )
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Total almacenado en MySQL: {total}"
            )
        )