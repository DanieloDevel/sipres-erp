from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("almacen", "0044_identificadores_longitudinales"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="PlanInventarioLongitudinal", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("fotografia", models.JSONField(default=dict)),
            ("creado_en", models.DateTimeField(auto_now_add=True)),
            ("producto", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="plan_longitudinal", to="almacen.productoalmacen")),
            ("captura", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="plan_inventario", to="almacen.regularizacionlongitudinalalmacen")),
            ("registrado_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="planes_longitudinales_registrados", to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.AlterField(model_name="unidadlongitudinalalmacen", name="existencia", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="unidades_longitudinales", to="almacen.existenciaalmacen")),
        migrations.AddField(model_name="unidadlongitudinalalmacen", name="plan_preparatorio", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="unidades", to="almacen.planinventariolongitudinal")),
        migrations.AddField(model_name="unidadlongitudinalalmacen", name="ubicacion_preparatoria", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="unidades_longitudinales_preparatorias", to="almacen.ubicacionalmacen")),
        migrations.AddConstraint(model_name="unidadlongitudinalalmacen", constraint=models.CheckConstraint(condition=Q(existencia__isnull=False, plan_preparatorio__isnull=True, ubicacion_preparatoria__isnull=True) | Q(existencia__isnull=True, plan_preparatorio__isnull=False, ubicacion_preparatoria__isnull=False, estado_operativo__in=["DISPONIBLE", "AGOTADO"]), name="alm_long_vinculo_exclusivo")),
        migrations.AddField(model_name="movimientolongitudinalalmacen", name="detalle_preparatorio", field=models.JSONField(blank=True, default=dict)),
    ]
