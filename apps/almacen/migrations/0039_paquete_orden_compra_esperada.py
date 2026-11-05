"""Enlace documental de la llegada física a una orden confirmada; no mueve stock."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0038_personas_operativas_servicios"),
        ("compras", "0015_ordenes_desde_adjudicacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="paquetealmacen",
            name="orden_compra_esperada",
            field=models.ForeignKey(
                blank=True, null=True,
                to="compras.ordencompra",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="paquetes_esperados_recibidos",
            ),
        ),
    ]
