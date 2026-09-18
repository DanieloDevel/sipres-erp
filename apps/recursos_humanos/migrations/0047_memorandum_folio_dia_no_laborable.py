from django.db import migrations, models
import django.db.models.deletion


def asignar_folios_historicos(apps, schema_editor):
    Memorandum = apps.get_model('recursos_humanos', 'Memorandum')
    for memorandum in Memorandum.objects.filter(folio__isnull=True).iterator():
        anio = memorandum.fecha_emision.year
        memorandum.folio = f'MEM-{anio}-{memorandum.pk:04d}'
        memorandum.save(update_fields=['folio'])


class Migration(migrations.Migration):

    dependencies = [
        ('recursos_humanos', '0046_incapacidad_reincorporacion'),
    ]

    operations = [
        migrations.AddField(
            model_name='memorandum',
            name='dia_no_laborable',
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='memorandum',
                to='recursos_humanos.dianolaborable',
                verbose_name='Día no laborable relacionado',
            ),
        ),
        migrations.AddField(
            model_name='memorandum',
            name='folio',
            field=models.CharField(
                blank=True,
                editable=False,
                max_length=30,
                null=True,
                unique=True,
                verbose_name='Folio',
            ),
        ),
        migrations.RunPython(
            asignar_folios_historicos,
            migrations.RunPython.noop,
        ),
    ]
