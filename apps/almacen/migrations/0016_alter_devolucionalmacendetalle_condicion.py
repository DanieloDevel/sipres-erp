from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("almacen", "0015_alter_devolucionalmacendetalle_condicion_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="devolucionalmacendetalle",
            name="condicion",
            field=models.CharField(
                choices=[
                    ("BUENO", "En buen estado"),
                    ("DANADO", "Dañado"),
                    ("INCOMPLETO", "Incompleto"),
                    ("PERDIDO", "No regresó / perdido"),
                    ("CONSUMIDO", "Utilizado en el servicio"),
                ],
                default="BUENO",
                max_length=20,
            ),
        ),
    ]
