from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('recursos_humanos', '0064_dianolaborable_alcance_dianolaborable_trabajadores'),
    ]

    operations = [
        migrations.AlterField(
            model_name='trabajador',
            name='curp',
            field=models.CharField(blank=True, db_index=True, max_length=18, null=True),
        ),
        migrations.AlterField(
            model_name='trabajador',
            name='rfc',
            field=models.CharField(blank=True, db_index=True, max_length=13, null=True),
        ),
        migrations.AlterField(
            model_name='trabajador',
            name='salario_real_diario',
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=10, null=True,
                verbose_name='Salario real diario',
            ),
        ),
        migrations.AddField(
            model_name='trabajador',
            name='fecha_alta_imss',
            field=models.DateField(blank=True, null=True, verbose_name='Fecha de alta ante el IMSS'),
        ),
        migrations.AddField(
            model_name='trabajador',
            name='estado_expediente',
            field=models.CharField(
                choices=[('COMPLETO', 'Completo'), ('PENDIENTE', 'Pendiente de información')],
                db_index=True, default='COMPLETO', editable=False, max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='trabajador',
            name='informacion_pendiente',
            field=models.JSONField(blank=True, default=dict, editable=False),
        ),
        migrations.AddField(
            model_name='trabajador',
            name='clave_importacion',
            field=models.CharField(
                blank=True, editable=False, max_length=64, null=True, unique=True,
            ),
        ),
    ]
