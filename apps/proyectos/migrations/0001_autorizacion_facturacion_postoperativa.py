import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("ventas", "0037_permiso_gestion_site_surveys"),
    ]

    operations = [
        migrations.CreateModel(
            name="AutorizacionFacturacionPostoperativa",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("consecutivo_cadena", models.PositiveIntegerField(db_index=True, editable=False)),
                ("estado_proyectos", models.CharField(choices=[("PENDIENTE", "Pendiente"), ("APROBADA", "Aprobada"), ("RECHAZADA", "Rechazada")], default="PENDIENTE", max_length=16)),
                ("revisada_en_proyectos", models.DateTimeField(blank=True, null=True)),
                ("observaciones_proyectos", models.TextField(blank=True, max_length=2000)),
                ("evidencia_proyectos", models.JSONField(blank=True, default=dict, editable=False)),
                ("estado_direccion", models.CharField(choices=[("PENDIENTE", "Pendiente"), ("APROBADA", "Aprobada"), ("RECHAZADA", "Rechazada")], default="PENDIENTE", max_length=16)),
                ("autorizada_en_direccion", models.DateTimeField(blank=True, null=True)),
                ("observaciones_direccion", models.TextField(blank=True, max_length=2000)),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                ("actualizada_en", models.DateTimeField(auto_now=True)),
                ("autorizada_por_direccion", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cierres_postoperativos_autorizados", to=settings.AUTH_USER_MODEL)),
                ("cotizacion", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="autorizacion_facturacion_postoperativa", to="ventas.cotizacion")),
                ("revisada_por_proyectos", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cierres_postoperativos_revisados", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Autorizacion de facturacion postoperativa",
                "verbose_name_plural": "Autorizaciones de facturacion postoperativa",
                "ordering": ("-actualizada_en", "-pk"),
                "indexes": [models.Index(fields=["estado_proyectos", "estado_direccion", "-actualizada_en"], name="proy_postop_estados_idx")],
                "constraints": [models.UniqueConstraint(fields=("consecutivo_cadena",), name="proy_postop_cadena_uniq")],
            },
        ),
    ]
