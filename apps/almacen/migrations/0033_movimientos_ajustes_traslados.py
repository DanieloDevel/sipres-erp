from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("almacen", "0032_movimiento_inventario_manual"),
    ]

    operations = [
        migrations.AddField(
            model_name="movimientoinventarioalmacen",
            name="operacion_vinculada",
            field=models.UUIDField(
                blank=True,
                db_index=True,
                editable=False,
                help_text="Identifica los movimientos que forman una misma operación.",
                null=True,
            ),
        ),
        migrations.AlterField(
            model_name="movimientoinventarioalmacen",
            name="origen",
            field=models.CharField(
                choices=[
                    ("MANUAL", "Captura manual"),
                    ("AJUSTE", "Conteo físico"),
                    ("TRASLADO", "Traslado entre ubicaciones"),
                ],
                default="MANUAL",
                max_length=30,
            ),
        ),
        migrations.AlterField(
            model_name="movimientoinventarioalmacen",
            name="tipo",
            field=models.CharField(
                choices=[
                    ("ENTRADA_MANUAL", "Entrada manual"),
                    ("AJUSTE_POSITIVO", "Ajuste positivo"),
                    ("AJUSTE_NEGATIVO", "Ajuste negativo"),
                    ("TRASLADO_SALIDA", "Traslado (salida)"),
                    ("TRASLADO_ENTRADA", "Traslado (entrada)"),
                ],
                max_length=30,
            ),
        ),
    ]
