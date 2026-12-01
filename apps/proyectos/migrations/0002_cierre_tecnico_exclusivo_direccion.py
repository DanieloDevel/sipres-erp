from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("proyectos", "0001_autorizacion_facturacion_postoperativa"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="autorizacionfacturacionpostoperativa",
            name="estado_cierre_tecnico",
            field=models.CharField(choices=[("PENDIENTE", "Pendiente"), ("APROBADA", "Aprobada"), ("RECHAZADA", "Rechazada")], default="PENDIENTE", max_length=16),
        ),
        migrations.AddField(
            model_name="autorizacionfacturacionpostoperativa",
            name="confirmado_por_direccion",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cierres_tecnicos_confirmados_direccion", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="autorizacionfacturacionpostoperativa",
            name="confirmado_en_direccion",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="autorizacionfacturacionpostoperativa",
            name="observaciones_cierre_tecnico",
            field=models.TextField(blank=True, max_length=2000),
        ),
        migrations.AddField(
            model_name="autorizacionfacturacionpostoperativa",
            name="evidencia_cierre_tecnico",
            field=models.JSONField(blank=True, default=dict, editable=False),
        ),
    ]
