# Preparación fiscal parcial: nunca modifica las partidas de Ventas.
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0005_regularizacion_fiscal_versionada"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PreparacionPrefacturaVinculada",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("cotizacion_consecutivo", models.PositiveIntegerField(db_index=True, editable=False)),
                ("selecciones_fiscales", models.JSONField(default=dict, blank=True)),
                ("observaciones", models.TextField(blank=True, max_length=2000)),
                ("version_control", models.PositiveIntegerField(default=1)),
                ("clave_idempotencia", models.UUIDField(default=uuid.uuid4, unique=True, editable=False)),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                ("actualizada_en", models.DateTimeField(auto_now=True)),
                ("cotizacion", models.OneToOneField(to="ventas.cotizacion", on_delete=django.db.models.deletion.PROTECT, related_name="preparacion_prefactura_vinculada")),
                ("configuracion_emisor", models.ForeignKey(to="finanzas.configuracionfiscalemisor", on_delete=django.db.models.deletion.PROTECT, related_name="preparaciones_prefactura_vinculada")),
                ("responsable", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.PROTECT, related_name="preparaciones_prefactura_vinculada")),
                ("prefactura_final", models.OneToOneField(to="finanzas.prefactura", on_delete=django.db.models.deletion.PROTECT, null=True, blank=True, editable=False, related_name="preparacion_vinculada")),
            ],
            options={
                "verbose_name": "Preparación vinculada de prefactura",
                "verbose_name_plural": "Preparaciones vinculadas de prefacturas",
                "ordering": ("-actualizada_en", "-pk"),
            },
        ),
    ]
