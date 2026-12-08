from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("almacen", "0042_infraestructura_longitudinal")]
    operations = [migrations.AddField(
        model_name="regularizacionlongitudinalalmacen", name="clave_captura",
        field=models.UUIDField(null=True, blank=True, unique=True, editable=False),
    )]
