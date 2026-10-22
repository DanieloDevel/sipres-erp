import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ventas", "0028_flujo_revision_cotizaciones"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SolicitudInicioOperacion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("estado", models.CharField(choices=[("PENDIENTE", "Pendiente de Dirección"), ("AUTORIZADA", "Autorizada excepcionalmente"), ("RECHAZADA", "Rechazada"), ("SUPERADA", "Anticipo cubierto posteriormente")], default="PENDIENTE", max_length=20)),
                ("monto_requerido", models.DecimalField(decimal_places=2, max_digits=12)),
                ("monto_pagado_solicitud", models.DecimalField(decimal_places=2, max_digits=12)),
                ("solicitada_en", models.DateTimeField(default=django.utils.timezone.now)),
                ("decidida_en", models.DateTimeField(blank=True, null=True)),
                ("motivo_decision", models.TextField(blank=True, null=True)),
                ("monto_pagado_decision", models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True)),
                ("activada_en", models.DateTimeField(blank=True, null=True)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("cotizacion", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="solicitud_inicio_operacion", to="ventas.cotizacion")),
                ("decidida_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="solicitudes_inicio_operacion_decididas", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Solicitud excepcional de inicio operativo",
                "verbose_name_plural": "Solicitudes excepcionales de inicio operativo",
                "ordering": ["-solicitada_en", "-pk"],
            },
        ),
        migrations.AddIndex(
            model_name="solicitudiniciooperacion",
            index=models.Index(fields=["estado", "solicitada_en"], name="ventas_soli_estado_a6ce4f_idx"),
        ),
    ]
