# Migración aditiva: órdenes del nuevo flujo sin reinterpretar expedientes históricos.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('compras', '0014_alter_presentacioncandidatoscompra_estado_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='ordencompra',
            name='autorizacion',
            field=models.ForeignKey(
                to='compras.solicitudautorizacioncompra',
                related_name='ordenes', on_delete=django.db.models.deletion.PROTECT,
                blank=True, null=True,
            ),
        ),
        migrations.AddField(
            model_name='ordencompra',
            name='adjudicacion',
            field=models.ForeignKey(
                to='compras.adjudicacioncompra',
                related_name='ordenes', on_delete=django.db.models.deletion.PROTECT,
                blank=True, null=True,
            ),
        ),
        migrations.AddField(
            model_name='ordencompra',
            name='cotizacion_origen',
            field=models.ForeignKey(
                to='compras.cotizacionproveedor',
                related_name='ordenes_adjudicadas', on_delete=django.db.models.deletion.PROTECT,
                blank=True, null=True,
            ),
        ),
        migrations.AddConstraint(
            model_name='ordencompra',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(autorizacion__isnull=False, adjudicacion__isnull=True)
                    | models.Q(autorizacion__isnull=True, adjudicacion__isnull=False)
                ),
                name='compras_oc_origen_exclusivo',
            ),
        ),
        migrations.AddConstraint(
            model_name='ordencompra',
            constraint=models.UniqueConstraint(
                fields=('adjudicacion', 'cotizacion_origen'),
                name='compras_oc_adjud_cotiz_unica',
            ),
        ),
    ]
