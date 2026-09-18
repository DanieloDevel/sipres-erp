from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0016_alter_devolucionalmacendetalle_condicion"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="cuarentenaalmacen",
            name="resolucion",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="cuarentenaalmacen",
            name="resuelta_por",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="cuarentenas_almacen_resueltas", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="incidenciadevolucionalmacen",
            name="resolucion",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="incidenciadevolucionalmacen",
            name="resuelta_por",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="incidencias_devolucion_resueltas", to=settings.AUTH_USER_MODEL),
        ),
    ]
