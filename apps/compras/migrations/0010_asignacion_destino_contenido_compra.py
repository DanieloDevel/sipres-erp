# Generated manually for INC 5C.1.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("compras", "0009_conciliacion_contenido_compra"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AsignacionDestinoContenidoCompra",
            fields=[
                (
                    "id",
                    models.BigAutoField(primary_key=True, serialize=False),
                ),
                (
                    "clave_idempotencia",
                    models.UUIDField(editable=False, unique=True),
                ),
                (
                    "cantidad_asignada",
                    models.DecimalField(decimal_places=2, max_digits=12),
                ),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                (
                    "asignada_por",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="asignaciones_destino_compra_registradas",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "conciliacion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="asignaciones_destino",
                        to="compras.conciliacioncontenidocompra",
                    ),
                ),
                (
                    "destino",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="asignaciones_contenido_compra",
                        to="compras.destinosolicitudcompra",
                    ),
                ),
            ],
            options={
                "ordering": ["pk"],
                "indexes": [
                    models.Index(
                        fields=["conciliacion", "destino"],
                        name="compras_asig_conc_dest_idx",
                    )
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("cantidad_asignada__gt", 0)),
                        name="compras_asig_dest_cantidad_positiva",
                    )
                ],
            },
        ),
    ]
