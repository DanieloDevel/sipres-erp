from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('recursos_humanos', '0030_alter_plantilladocumento_tipo_documento_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='trabajador',
            name='foto',
            field=models.ImageField(
                blank=True,
                null=True,
                upload_to='recursos_humanos/trabajadores/fotos/',
                verbose_name='Fotografía del trabajador',
            ),
        ),
    ]
