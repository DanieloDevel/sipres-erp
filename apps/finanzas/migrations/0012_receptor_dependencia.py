from django.db import migrations, models
import django.db.models.deletion as deletion

class Migration(migrations.Migration):
    dependencies=[('finanzas','0011_origen_licitacion'),('licitaciones','0018_recepcion_sin_ubicacion')]
    operations=[
        migrations.AlterField(model_name='versiondatosfiscalescliente',name='cliente',field=models.ForeignKey(to='ventas.cliente',on_delete=deletion.PROTECT,related_name='versiones_datos_fiscales',null=True,blank=True)),
        migrations.AlterField(model_name='versiondatosfiscalescliente',name='cliente_fiscal',field=models.ForeignKey(to='ventas.clientefiscal',on_delete=deletion.PROTECT,related_name='versiones_historicas',null=True,blank=True)),
        migrations.AddField(model_name='versiondatosfiscalescliente',name='dependencia',field=models.ForeignKey(to='licitaciones.dependencialicitacion',on_delete=deletion.PROTECT,related_name='versiones_fiscales',null=True,blank=True)),
        migrations.AddConstraint(model_name='versiondatosfiscalescliente',constraint=models.CheckConstraint(condition=(models.Q(dependencia__isnull=True,cliente__isnull=False,cliente_fiscal__isnull=False)|models.Q(dependencia__isnull=False,cliente__isnull=True,cliente_fiscal__isnull=True)),name='fin_rec_origen_ck')),
        migrations.AddConstraint(model_name='versiondatosfiscalescliente',constraint=models.UniqueConstraint(fields=('dependencia','version'),name='fin_rec_dep_ver_uniq')),
        migrations.AddConstraint(model_name='versiondatosfiscalescliente',constraint=models.UniqueConstraint(fields=('dependencia','vigencia_slot'),name='fin_rec_dep_vig_uniq')),
        migrations.AlterField(model_name='expedientefacturacion',name='cliente',field=models.ForeignKey(to='ventas.cliente',on_delete=deletion.PROTECT,related_name='expedientes_facturacion',null=True,blank=True)),
        migrations.AddConstraint(model_name='expedientefacturacion',constraint=models.CheckConstraint(condition=models.Q(origen='LICITACION')|models.Q(cliente__isnull=False),name='fin_exp_cliente_origen_ck')),
    ]
