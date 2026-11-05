from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("almacen", "0040_clasificacion_paqueteria_servicio_mixto")]

    operations = [
        migrations.AlterField(
            model_name="existenciaalmacen", name="cantidad_total",
            field=models.DecimalField(decimal_places=3, default=0, max_digits=13),
        ),
        migrations.AlterField(
            model_name="existenciaalmacen", name="cantidad_reservada",
            field=models.DecimalField(decimal_places=3, default=0, max_digits=13),
        ),
        migrations.AlterField(
            model_name="existenciaalmacen", name="cantidad_disponible",
            field=models.DecimalField(decimal_places=3, default=0, max_digits=13),
        ),
        *[
            migrations.AlterField(
                model_name="movimientoinventarioalmacen", name=nombre,
                field=models.DecimalField(decimal_places=3, max_digits=13),
            )
            for nombre in (
                "cantidad", "saldo_total_anterior", "saldo_total_posterior",
                "saldo_reservado", "saldo_disponible_posterior",
            )
        ],
    ]
