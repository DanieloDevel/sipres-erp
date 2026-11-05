import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ventas", "0035_serie_folio_corte_conciliado"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="sitesurveyentrada",
            name="asignado_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="sitesurveyentrada",
            name="asignado_por",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="site_surveys_distribuidos",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="sitesurveyentrada",
            name="comentario_asignacion",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="sitesurveyentrada",
            name="cotizador_asignado",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="site_surveys_asignados",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddIndex(
            model_name="sitesurveyentrada",
            index=models.Index(
                fields=["cotizador_asignado", "-recibido_en"],
                name="ventas_site_cotizad_68b06d_idx",
            ),
        ),
    ]
