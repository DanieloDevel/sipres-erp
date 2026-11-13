from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("sistema", "0021_lecturanotificacionsistema")]
    operations = [
        migrations.AddField(model_name="permisorolmodulo", name="puede_administrar_emisores", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="permisorolmodulo", name="puede_administrar_configuracion_fiscal", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="permisousuariomodulo", name="puede_administrar_emisores", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="permisousuariomodulo", name="puede_administrar_configuracion_fiscal", field=models.BooleanField(default=False)),
    ]
