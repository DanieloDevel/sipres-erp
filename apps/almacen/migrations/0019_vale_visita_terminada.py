from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0018_bajaalmacen_bajaalmacendetalle"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="valesalidaalmacen",
            name="fecha_visita_terminada",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="valesalidaalmacen",
            name="visita_terminada_por",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="visitas_almacen_terminadas", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="valesalidaalmacen",
            name="estado",
            field=models.CharField(choices=[("BORRADOR", "Borrador"), ("IMPRESO", "Impreso / pendiente de evidencias"), ("ENTREGADO", "Entregado"), ("VISITA_TERMINADA", "Visita terminada"), ("CANCELADO", "Cancelado")], default="BORRADOR", max_length=20),
        ),
    ]
