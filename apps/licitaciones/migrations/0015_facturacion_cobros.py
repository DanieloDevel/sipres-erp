from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
from apps.licitaciones.models.seguimiento import ruta_evidencia

def fk(to,**kwargs): return models.ForeignKey(to,on_delete=django.db.models.deletion.PROTECT,**kwargs)
def one(to,**kwargs): return models.OneToOneField(to,on_delete=django.db.models.deletion.PROTECT,**kwargs)
def money(): return models.DecimalField(max_digits=18,decimal_places=2)
def comunes(): return [('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),('registrado_por',fk(settings.AUTH_USER_MODEL,related_name='+')),('registrado_en',models.DateTimeField(auto_now_add=True))]
def evidencia(): return [('archivo',models.FileField(upload_to=ruta_evidencia,max_length=255,blank=True)),('nombre_original',models.CharField(max_length=255,blank=True)),('sha256',models.CharField(max_length=64,blank=True)),('documento',fk('licitaciones.versiondocumentolicitacion',null=True,blank=True,related_name='+'))]
class Migration(migrations.Migration):
    dependencies=[('licitaciones','0014_cumplimiento'),('finanzas','0011_origen_licitacion'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name='SolicitudFacturacionLicitacion',fields=comunes()+[('expediente',one('licitaciones.expedientelicitacion',related_name='solicitud_facturacion')),('contrato',fk('licitaciones.contratolicitacion',related_name='solicitudes_facturacion')),('prefactura',one('finanzas.prefactura',null=True,blank=True,related_name='solicitud_licitacion')),('partidas',models.JSONField(default=list)),('subtotal',money()),('impuesto',money()),('total',money()),('rfc_receptor',models.CharField(max_length=13)),('fecha_limite',models.DateField()),('notas',models.TextField(blank=True))]),
        migrations.CreateModel(name='FacturaExternaLicitacion',fields=comunes()+evidencia()+[('solicitud',one('licitaciones.solicitudfacturacionlicitacion',related_name='factura')),('uuid_cfdi',models.UUIDField(unique=True)),('folio',models.CharField(max_length=180,blank=True)),('fecha',models.DateField()),('total',money()),('version_prefactura',models.PositiveIntegerField())]),
        migrations.CreateModel(name='CobroLicitacion',fields=comunes()+evidencia()+[('factura',fk('licitaciones.facturaexternalicitacion',related_name='cobros')),('fecha',models.DateField()),('importe',money()),('forma',models.CharField(max_length=20,choices=[('TRANSFERENCIA','Transferencia'),('CHEQUE','Cheque'),('EFECTIVO','Efectivo'),('OTRA','Otra')])),('referencia',models.CharField(max_length=180)),('notas',models.TextField(blank=True))],options={'constraints':[models.CheckConstraint(condition=models.Q(importe__gt=0),name='lic_cobro_positivo'),models.UniqueConstraint(fields=['factura','referencia'],name='lic_cobro_ref_unica')]}),
        migrations.CreateModel(name='ComplementoCobroLicitacion',fields=comunes()+evidencia()+[('cobro',one('licitaciones.cobrolicitacion',related_name='complemento')),('factura',fk('licitaciones.facturaexternalicitacion',related_name='complementos')),('uuid_cfdi',models.UUIDField()),('parcialidad',models.PositiveIntegerField()),('fecha',models.DateField())],options={'constraints':[models.UniqueConstraint(fields=['factura','parcialidad'],name='lic_rep_parcialidad_unica')]}),
    ]
