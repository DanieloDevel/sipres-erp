from django.db import migrations


class Migration(migrations.Migration):
    # Solo registra el permiso; no altera datos ni concede acceso a nadie.
    dependencies = [("ventas", "0036_site_survey_asignacion_cotizador")]

    operations = [
        migrations.AlterModelOptions(
            name="sitesurveyentrada",
            options={
                "ordering": ["-recibido_en"],
                "permissions": [("gestionar_site_surveys", "Puede importar y asignar Site Surveys")],
                "verbose_name": "Site Survey recibido",
                "verbose_name_plural": "Site Surveys recibidos",
            },
        ),
    ]
