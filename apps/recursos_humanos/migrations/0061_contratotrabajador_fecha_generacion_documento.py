from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("recursos_humanos", "0060_contratotrabajador_usuarios_trazabilidad"),
    ]

    operations = [
        migrations.AddField(
            model_name="contratotrabajador",
            name="fecha_generacion_documento",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="Fecha real de generación del documento",
            ),
        ),
    ]
