from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import apps.licitaciones.models.seguimiento


def fk(model, **kwargs):
    return models.ForeignKey(model,on_delete=django.db.models.deletion.PROTECT,**kwargs)

def comunes():
    return [('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('archivo',models.FileField(blank=True,max_length=255,upload_to=apps.licitaciones.models.seguimiento.ruta_evidencia)),
        ('nombre_original',models.CharField(blank=True,max_length=255)),('sha256',models.CharField(blank=True,max_length=64)),
        ('documento',fk('licitaciones.versiondocumentolicitacion',blank=True,null=True,related_name='+')),
        ('notas',models.TextField(blank=True)),('registrado_por',fk(settings.AUTH_USER_MODEL,related_name='+')),('registrado_en',models.DateTimeField(auto_now_add=True))]

class Migration(migrations.Migration):
    dependencies=[('licitaciones','0013_logistica_licitacion'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name='ContratoLicitacion',fields=comunes()+[
            ('expediente',models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,related_name='contrato_licitacion',to='licitaciones.expedientelicitacion')),
            ('numero',models.CharField(max_length=180)),('firma',models.DateField()),('fecha_limite',models.DateField()),('lugar',models.CharField(blank=True,max_length=255))]),
        migrations.CreateModel(name='EntregaContractualLicitacion',fields=comunes()+[
            ('contrato',fk('licitaciones.contratolicitacion',related_name='entregas')),('fecha',models.DateField()),('referencia',models.CharField(blank=True,max_length=180)),('recibido_por',models.CharField(max_length=180)),('cantidades',models.JSONField(default=dict))]),
        migrations.CreateModel(name='ObligacionContractualLicitacion',fields=comunes()+[
            ('contrato',fk('licitaciones.contratolicitacion',related_name='obligaciones')),('nombre',models.CharField(max_length=220)),('fecha_limite',models.DateField()),('cumplida_en',models.DateField(blank=True,null=True)),('cumplida_por',fk(settings.AUTH_USER_MODEL,blank=True,null=True,related_name='+'))]),
    ]
