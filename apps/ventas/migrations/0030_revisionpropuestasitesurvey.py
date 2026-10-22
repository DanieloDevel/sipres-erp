import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ventas", "0029_solicitud_inicio_operacion"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="RevisionPropuestaSiteSurvey",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("clave", models.CharField(max_length=64)),
                ("estado", models.CharField(choices=[("PENDIENTE", "Pendiente"), ("INCORPORADA", "Incorporada"), ("DESCARTADA", "Descartada")], default="PENDIENTE", max_length=20)),
                ("propuesta_snapshot", models.JSONField(blank=True, default=dict)),
                ("revisada_en", models.DateTimeField(blank=True, null=True)),
                ("recuperada_en", models.DateTimeField(blank=True, null=True)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("cotizacion", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="revisiones_propuestas_site_survey", to="ventas.cotizacion")),
                ("detalle", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="revisiones_site_survey", to="ventas.cotizaciondetalle")),
                ("recuperada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="propuestas_site_survey_recuperadas", to=settings.AUTH_USER_MODEL)),
                ("revisada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="propuestas_site_survey_revisadas", to=settings.AUTH_USER_MODEL)),
                ("site_survey", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="revisiones_propuestas", to="ventas.sitesurveyentrada")),
            ],
            options={"ordering": ["creado_en", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="revisionpropuestasitesurvey",
            constraint=models.UniqueConstraint(fields=("site_survey", "cotizacion", "clave"), name="ventas_revision_propuesta_ss_unica"),
        ),
    ]
