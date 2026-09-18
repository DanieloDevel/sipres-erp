from django.db import migrations, models
import django.db.models.deletion


def asignar_plantillas_existentes_a_gds(apps, schema_editor):
    Empresa = apps.get_model('direccion', 'Empresa')
    Plantilla = apps.get_model('recursos_humanos', 'PlantillaDocumento')
    if not Plantilla.objects.filter(empresa__isnull=True).exists():
        return
    gds = Empresa.objects.filter(nombre_comercial__iexact='GDS').first()
    if not gds:
        gds = Empresa.objects.filter(
            razon_social__icontains='GRUPO DESARROLLADOR DE SISTEMAS'
        ).first()
    if not gds:
        raise RuntimeError(
            'No se encontró la empresa GDS para asignar las plantillas existentes.'
        )
    Plantilla.objects.filter(empresa__isnull=True).update(empresa=gds)


class Migration(migrations.Migration):
    dependencies = [
        ('direccion', '0001_initial'),
        ('recursos_humanos', '0031_trabajador_foto'),
    ]

    operations = [
        migrations.AddField(
            model_name='plantilladocumento',
            name='empresa',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='plantillas_rrhh',
                to='direccion.empresa',
                verbose_name='Empresa',
            ),
        ),
        migrations.RunPython(
            asignar_plantillas_existentes_a_gds,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name='plantilladocumento',
            name='empresa',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='plantillas_rrhh',
                to='direccion.empresa',
                verbose_name='Empresa',
            ),
        ),
    ]
