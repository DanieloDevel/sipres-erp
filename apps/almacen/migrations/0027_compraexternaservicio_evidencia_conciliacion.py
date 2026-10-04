from django.db import migrations, models

import apps.almacen.models


class Migration(migrations.Migration):

    dependencies = [
        ("almacen", "0026_compraexternaservicio"),
    ]

    operations = [
        migrations.AddField(
            model_name="compraexternaservicio",
            name="evidencia_conciliacion",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to=apps.almacen.models.evidencia_conciliacion_compra_externa_upload_to,
            ),
        ),
    ]
