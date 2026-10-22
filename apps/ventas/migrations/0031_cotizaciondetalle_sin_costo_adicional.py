from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ventas", "0030_revisionpropuestasitesurvey"),
    ]

    operations = [
        migrations.AddField(
            model_name="cotizaciondetalle",
            name="sin_costo_adicional",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Indica que este servicio se presta sin cargo al cliente. "
                    "No aplica a materiales, equipos u otros conceptos."
                ),
            ),
        ),
    ]
