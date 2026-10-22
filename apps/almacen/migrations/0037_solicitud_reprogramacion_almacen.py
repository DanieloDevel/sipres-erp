from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0036_existencia_visibilidad_listado"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SolicitudReprogramacionAlmacen",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("clave_programacion", models.CharField(max_length=180, unique=True)),
                ("horario_vigente", models.DateTimeField()),
                ("horario_solicitado", models.DateTimeField()),
                ("horario_minimo", models.DateTimeField()),
                ("motivo", models.TextField()),
                ("estado", models.CharField(choices=[("PENDIENTE", "Pendiente"), ("ATENDIDA", "Atendida por reprogramación")], default="PENDIENTE", max_length=20)),
                ("creada_en", models.DateTimeField(default=django.utils.timezone.now)),
                ("atendida_en", models.DateTimeField(blank=True, null=True)),
                ("horario_aplicado", models.DateTimeField(blank=True, null=True)),
                ("atendida_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="solicitudes_reprogramacion_almacen_atendidas", to=settings.AUTH_USER_MODEL)),
                ("preparacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="solicitudes_reprogramacion_almacen", to="almacen.preparacionservicioalmacen")),
                ("solicitada_por", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="solicitudes_reprogramacion_almacen_creadas", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-creada_en", "-pk"]},
        ),
        migrations.AddIndex(
            model_name="solicitudreprogramacionalmacen",
            index=models.Index(fields=["preparacion", "estado"], name="almacen_sol_prepara_3d886e_idx"),
        ),
        migrations.AddIndex(
            model_name="solicitudreprogramacionalmacen",
            index=models.Index(fields=["estado", "creada_en"], name="almacen_sol_estado_35c7d8_idx"),
        ),
    ]
