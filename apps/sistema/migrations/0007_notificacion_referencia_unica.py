from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sistema', '0006_alter_rolsistema_area'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='notificacionsistema',
            constraint=models.UniqueConstraint(
                fields=('modulo_destino', 'referencia_modelo', 'referencia_id'),
                name='sistema_notificacion_referencia_unica',
            ),
        ),
    ]
