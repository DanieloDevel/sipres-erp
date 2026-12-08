from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("almacen", "0049_constancia_activacion_longitudinal")]
    operations = [
        migrations.AddField(
            model_name="devolucionlongitudinalalmacendetalle",
            name="presentaciones_recuperadas",
            field=models.JSONField(default=list, blank=True),
        ),
    ]
