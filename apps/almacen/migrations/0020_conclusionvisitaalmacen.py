from django.conf import settings
from django.db import migrations, models
from django.utils import timezone
import apps.almacen.models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0019_vale_visita_terminada"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ConclusionVisitaAlmacen",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("resultado", models.CharField(choices=[("REQUIERE_OTRA_VISITA", "Requiere otra visita"), ("TRABAJO_CONCLUIDO", "Trabajo concluido")], max_length=30)),
                ("resumen_trabajo", models.TextField()),
                ("pendientes", models.TextField(blank=True, null=True)),
                ("evidencia_final", models.FileField(blank=True, null=True, upload_to=apps.almacen.models.evidencia_conclusion_visita_upload_to)),
                ("fecha_conclusion", models.DateTimeField(default=timezone.now)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("registrada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="conclusiones_visita_almacen", to=settings.AUTH_USER_MODEL)),
                ("vale", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="conclusion_visita", to="almacen.valesalidaalmacen")),
            ],
            options={"verbose_name": "Conclusión de visita", "verbose_name_plural": "Conclusiones de visita", "ordering": ["-fecha_conclusion", "-pk"]},
        ),
    ]
