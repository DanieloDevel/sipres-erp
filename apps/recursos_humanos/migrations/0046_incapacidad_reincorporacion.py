from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('recursos_humanos', '0045_cancelacion_baja_y_relacion_renuncia'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='incapacidadtrabajador',
            name='estado_reincorporacion',
            field=models.CharField(
                choices=[
                    ('PENDIENTE', 'Pendiente de confirmar'),
                    ('REINCORPORADO', 'Se reincorporó'),
                    ('NO_REINCORPORADO', 'No se reincorporó'),
                    ('NO_APLICA', 'No aplica'),
                ],
                default='PENDIENTE',
                max_length=30,
            ),
        ),
        migrations.AddField(
            model_name='incapacidadtrabajador',
            name='fecha_confirmacion_reincorporacion',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='incapacidadtrabajador',
            name='fecha_reincorporacion',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='incapacidadtrabajador',
            name='observaciones_reincorporacion',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='incapacidadtrabajador',
            name='reincorporacion_confirmada_por',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='reincorporaciones_incapacidad_confirmadas',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
