from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import apps.licitaciones.models.seguimiento

class Migration(migrations.Migration):
    dependencies = [('licitaciones','0020_equipos_recepcion'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='GarantiaLicitacion',fields=[
        ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
        ('archivo',models.FileField(blank=True,max_length=255,upload_to=apps.licitaciones.models.seguimiento.ruta_evidencia)),
        ('nombre_original',models.CharField(blank=True,max_length=255)),('sha256',models.CharField(blank=True,max_length=64)),
        ('nombre',models.CharField(max_length=220)),('tipo',models.CharField(max_length=20,choices=[('FUNCIONAMIENTO','Funcionamiento / producto'),('CUMPLIMIENTO','Cumplimiento contractual'),('ANTICIPO','Anticipo'),('OTRA','Otra garantía')])),
        ('partida',models.CharField(blank=True,max_length=64)),('emisor',models.CharField(blank=True,max_length=180)),
        ('inicio',models.DateField(blank=True,null=True)),('fin',models.DateField(blank=True,null=True)),('notas',models.TextField(blank=True)),
        ('fuente',models.CharField(max_length=15,choices=[('ARCHIVO','Archivo nuevo'),('DOCUMENTO','Documento del expediente'),('CONTRATO','Contrato oficial'),('OBLIGACION','Evidencia de obligación')])),
        ('registrado_en',models.DateTimeField(auto_now_add=True)),
        ('contrato',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='garantias_historicas',to='licitaciones.contratolicitacion')),
        ('documento',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to='licitaciones.versiondocumentolicitacion')),
        ('obligacion',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='garantias_historicas',to='licitaciones.obligacioncontractuallicitacion')),
        ('registrado_por',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to=settings.AUTH_USER_MODEL)),
        ('series',models.ManyToManyField(blank=True,related_name='garantias',to='licitaciones.serierecepcionlicitacion')),
        ('sustituye',models.OneToOneField(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='sustituida_por',to='licitaciones.garantialicitacion')),
    ],options={'ordering':('fin','pk'),'constraints':[models.CheckConstraint(condition=models.Q(inicio__isnull=True)|models.Q(fin__isnull=True)|models.Q(fin__gte=models.F('inicio')),name='lic31_fechas_garantia')]})]
