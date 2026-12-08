from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    dependencies = [("almacen", "0050_presentaciones_recuperadas")]
    operations = [
        migrations.RemoveConstraint(model_name="reservalongitudinalalmacen", name="alm_long_res_aplicado_valido"),
        migrations.AddConstraint(model_name="reservalongitudinalalmacen", constraint=models.CheckConstraint(condition=Q(metraje_aplicado__gte=0, metraje_aplicado__lte=F("metraje_fisico")), name="alm_long_res_aplicado_valido")),
        migrations.RemoveConstraint(model_name="valesalidalongitudinaldetalle", name="alm_long_vale_requerido_valido"),
        migrations.AddConstraint(model_name="valesalidalongitudinaldetalle", constraint=models.CheckConstraint(condition=Q(metraje_requerido__gte=0, metraje_requerido__lte=F("metraje_fisico")), name="alm_long_vale_requerido_valido")),
    ]
