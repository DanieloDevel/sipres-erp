import json
from pathlib import Path

import numpy as np

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from sentence_transformers import SentenceTransformer

from apps.ventas.models import CatalogoClaveSAT


MODELO = "intfloat/multilingual-e5-small"


class Command(BaseCommand):
    help = (
        "Genera el índice semántico local del catálogo "
        "de claves SAT."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size",
            type=int,
            default=64,
            help="Cantidad de registros procesados por lote.",
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]

        carpeta = (
            Path(settings.BASE_DIR)
            / "data"
            / "sat"
            / "semantic"
        )

        carpeta.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.stdout.write(
            "Cargando catálogo SAT..."
        )

        registros = list(
            CatalogoClaveSAT.objects
            .filter(activo=True)
            .order_by("id")
            .values_list(
                "id",
                "descripcion",
                "palabras_similares",
            )
        )

        total = len(registros)

        if not total:
            self.stdout.write(
                self.style.ERROR(
                    "No existen claves SAT activas."
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Claves encontradas: {total:,}"
            )
        )

        self.stdout.write(
            f"Cargando modelo: {MODELO}"
        )

        modelo = SentenceTransformer(
            MODELO,
            device="cpu",
        )

        ids = np.array(
            [
                registro[0]
                for registro in registros
            ],
            dtype=np.int64,
        )

        textos = []

        for (
            catalogo_id,
            descripcion,
            palabras_similares,
        ) in registros:

            descripcion = (
                descripcion or ""
            ).strip()

            palabras_similares = (
                palabras_similares or ""
            ).strip()

            if palabras_similares:
                texto = (
                    f"passage: {descripcion}. "
                    f"Palabras similares: "
                    f"{palabras_similares}"
                )
            else:
                texto = (
                    f"passage: {descripcion}"
                )

            textos.append(texto)

        self.stdout.write(
            "Generando embeddings..."
        )

        embeddings = modelo.encode(
            textos,
            batch_size=batch_size,
            show_progress_bar=True,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )

        embeddings = embeddings.astype(
            np.float32,
            copy=False,
        )

        ruta_embeddings = (
            carpeta
            / "embeddings.npy"
        )

        ruta_ids = (
            carpeta
            / "catalogo_ids.npy"
        )

        np.save(
            ruta_embeddings,
            embeddings,
        )

        np.save(
            ruta_ids,
            ids,
        )

        metadata = {
            "modelo": MODELO,
            "total_registros": total,
            "dimensiones": int(
                embeddings.shape[1]
            ),
            "generado_en": (
                timezone.now()
                .isoformat()
            ),
        }

        ruta_metadata = (
            carpeta
            / "metadata.json"
        )

        ruta_metadata.write_text(
            json.dumps(
                metadata,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        self.stdout.write("")
        self.stdout.write(
            self.style.SUCCESS(
                "Índice semántico SAT generado."
            )
        )

        self.stdout.write(
            f"Registros: {total:,}"
        )

        self.stdout.write(
            f"Dimensiones: "
            f"{embeddings.shape[1]}"
        )

        self.stdout.write(
            f"Embeddings: "
            f"{ruta_embeddings}"
        )

        self.stdout.write(
            f"IDs: "
            f"{ruta_ids}"
        )

        self.stdout.write(
            f"Metadata: "
            f"{ruta_metadata}"
        )