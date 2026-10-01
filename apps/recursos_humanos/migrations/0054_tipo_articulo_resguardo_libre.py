from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("recursos_humanos", "0053_trabajador_tiene_licencia_conducir")]
    operations = [
        migrations.AlterField(
            model_name="detalleresguardotrabajador",
            name="tipo_articulo",
            field=models.CharField(max_length=40),
        ),
    ]
