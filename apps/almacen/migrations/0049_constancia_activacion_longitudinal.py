from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('almacen', '0048_devolucionlongitudinalalmacendetalle_and_more')]
    operations = [
        migrations.AddField(
            model_name='productoalmacen', name='activacion_longitudinal_en',
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddConstraint(
            model_name='productoalmacen',
            constraint=models.CheckConstraint(
                condition=models.Q(control_longitudinal=False, activacion_longitudinal_en__isnull=True)
                | models.Q(control_longitudinal=True, activacion_longitudinal_en__isnull=False),
                name='alm_long_control_constancia',
            ),
        ),
    ]
