from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('finanzas','0010_respaldo_catalogos_sat')]
    operations = [
        migrations.RemoveConstraint(model_name='expedientefacturacion', name='fin_expediente_origen_vinculo_ck'),
        migrations.AlterField(model_name='expedientefacturacion',name='origen',field=models.CharField(choices=[('INDEPENDIENTE','Facturación independiente'),('COTIZACION','Cotización autorizada'),('LICITACION','Licitación adjudicada')],default='INDEPENDIENTE',editable=False,max_length=20)),
        migrations.AddConstraint(model_name='expedientefacturacion',constraint=models.CheckConstraint(condition=(models.Q(origen__in=['INDEPENDIENTE','LICITACION'],cotizacion__isnull=True,cotizacion_consecutivo__isnull=True)|models.Q(origen='COTIZACION',cotizacion__isnull=False,cotizacion_consecutivo__isnull=False)),name='fin_expediente_origen_vinculo_ck')),
    ]
