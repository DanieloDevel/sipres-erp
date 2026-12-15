from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('licitaciones', '0017_solicitud_economica')]
    operations = [
        migrations.AlterField(
            model_name='recepcionlicitacion',
            name='ubicacion',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='resguardos_licitacion', to='almacen.ubicacionalmacen'),
        ),
    ]
