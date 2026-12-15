from django.conf import settings
from django.db import migrations, models
import apps.licitaciones.models.adquisiciones

class Migration(migrations.Migration):
    dependencies = [('licitaciones','0011_adquisiciones'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AlterField(model_name='adquisicionlicitacion', name='estado', field=models.CharField(max_length=24, choices=[('BORRADOR','Borrador'),('PENDIENTE_PAGO','Pendiente de autorización de pago'),('PAGO_AUTORIZADO','Pago autorizado'),('PAGO_PARCIAL','Transferencia parcial reportada'),('PAGO_REPORTADO','Transferencia completa reportada'),('SIN_PAGO','Autorizada sin importe a pagar')], default='BORRADOR')),
        migrations.CreateModel(name='MovimientoPagoLicitacion',fields=[
            ('id',models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('adquisicion', models.ForeignKey('licitaciones.AdquisicionLicitacion', on_delete=models.PROTECT, related_name='movimientos_pago')),
            ('accion', models.CharField(max_length=20, choices=[('AUTORIZAR','Autorización'),('DEVOLVER','Devolución'),('REPORTAR','Transferencia reportada')])),
            ('version_solicitud',models.PositiveIntegerField()),
            ('snapshot', models.JSONField(default=dict)),
            ('motivo',models.TextField(blank=True)),
            ('importe',models.DecimalField(max_digits=20,decimal_places=2,null=True,blank=True)),
            ('fecha_pago',models.DateField(null=True,blank=True)),
            ('referencia',models.CharField(max_length=180,blank=True)),
            ('comprobante',models.FileField(upload_to=apps.licitaciones.models.adquisiciones.ruta_comprobante_pago,max_length=255,blank=True)),
            ('nombre_original',models.CharField(max_length=255,blank=True)),
            ('registrado_por',models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='movimientos_pago_licitacion')),
            ('registrado_en',models.DateTimeField(auto_now_add=True)),
        ],options={'ordering':('-pk',)}),
    ]
