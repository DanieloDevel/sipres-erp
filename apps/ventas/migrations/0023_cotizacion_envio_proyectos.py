from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("ventas", "0022_expedienteservicio_cotizador_responsable"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="cotizacion",
            name="enviada_proyectos_por",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="cotizaciones_entregadas_proyectos",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="cotizacion",
            name="fecha_envio_proyectos",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
