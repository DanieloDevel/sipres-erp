from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("almacen", "0033_movimientos_ajustes_traslados")]

    operations = [
        migrations.AddField(
            model_name="ubicacionalmacen",
            name="cara",
            field=models.CharField(
                blank=True,
                choices=[("FRENTE", "Frente"), ("TRASERO", "Trasero"), ("LATERAL", "Lateral")],
                help_text="Cara física del rack; puede quedar vacía en ubicaciones no orientadas.",
                max_length=20,
                null=True,
            ),
        ),
        migrations.AddConstraint(
            model_name="ubicacionalmacen",
            constraint=models.UniqueConstraint(
                fields=("almacen", "rack", "cara", "espacio", "nivel"),
                name="almacen_ubicacion_fisica_unica",
            ),
        ),
    ]
