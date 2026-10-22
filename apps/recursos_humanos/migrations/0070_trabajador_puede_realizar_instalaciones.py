from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("recursos_humanos", "0069_supervisor_externo_usuario")]

    operations = [
        migrations.AddField(
            model_name="trabajador",
            name="puede_realizar_instalaciones",
            field=models.BooleanField(
                default=False,
                help_text="Capacidad operativa confirmada por GDS; no concede permisos del sistema.",
                verbose_name="Puede realizar instalaciones",
            ),
        ),
    ]
