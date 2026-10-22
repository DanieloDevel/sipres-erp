from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('sistema', '0010_roles_choferes_tecnicos'),
    ]

    operations = [
        migrations.AddField(
            model_name='permisorolmodulo',
            name='puede_registrar_entrada_manual',
            field=models.BooleanField(
                default=False,
                verbose_name='Puede registrar entradas manuales de inventario',
            ),
        ),
        migrations.AddField(
            model_name='permisousuariomodulo',
            name='puede_registrar_entrada_manual',
            field=models.BooleanField(
                default=False,
                verbose_name='Puede registrar entradas manuales de inventario',
            ),
        ),
    ]
