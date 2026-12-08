from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("almacen", "0045_inventario_longitudinal_preparatorio")]
    operations = [migrations.AlterField(model_name="planinventariolongitudinal", name="captura", field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="plan_inventario", to="almacen.regularizacionlongitudinalalmacen"))]
