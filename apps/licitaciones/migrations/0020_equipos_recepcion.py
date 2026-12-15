from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import apps.licitaciones.models.logistica

class Migration(migrations.Migration):
    dependencies = [('licitaciones','0019_revision_obligaciones'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='SerieRecepcionLicitacion', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('partida',models.CharField(max_length=64)),('serie',models.CharField(max_length=180)),('normalizada',models.CharField(max_length=180)),
            ('registrado_en',models.DateTimeField(auto_now_add=True)),
            ('recepcion',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='series_equipos',to='licitaciones.recepcionlicitacion')),
            ('registrado_por',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to=settings.AUTH_USER_MODEL)),
            ('entrega_contractual',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='series_equipos',to='licitaciones.entregacontractuallicitacion')),
        ],options={'ordering':('partida','serie','pk'),'constraints':[models.UniqueConstraint(fields=('recepcion','partida','normalizada'),name='lic30_serie_recepcion_unica')]}),
        migrations.CreateModel(name='FotoRecepcionLicitacion', fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('archivo',models.FileField(max_length=255,upload_to=apps.licitaciones.models.logistica.ruta_foto_recepcion)),
            ('nombre_original',models.CharField(max_length=255)),('sha256',models.CharField(max_length=64)),('registrado_en',models.DateTimeField(auto_now_add=True)),
            ('recepcion',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='fotos_equipos',to='licitaciones.recepcionlicitacion')),
            ('registrado_por',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='+',to=settings.AUTH_USER_MODEL)),
        ],options={'ordering':('pk',),'constraints':[models.UniqueConstraint(fields=('recepcion','sha256'),name='lic30_foto_recepcion_unica')]}),
    ]
