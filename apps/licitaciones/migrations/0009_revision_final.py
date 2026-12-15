from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('licitaciones','0008_economia'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(
        name='RevisionFinalLicitacion',
        fields=[
            ('id', models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('version',models.PositiveIntegerField()),
            ('estado',models.CharField(choices=[('PENDIENTE','Pendiente de revisión'),('AUTORIZADA','Autorizada para presentar'),('DEVUELTA','Devuelta a preparación')],default='PENDIENTE',max_length=16)),
            ('snapshot',models.JSONField(default=dict)),
            ('huella',models.CharField(max_length=64)),
            ('solicitado_en',models.DateTimeField(auto_now_add=True)),
            ('resuelto_en',models.DateTimeField(blank=True,null=True)),
            ('motivo',models.TextField(blank=True)),
            ('expediente',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='revisiones_finales',to='licitaciones.expedientelicitacion')),
            ('economia',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='revisiones_finales',to='licitaciones.versioneconomicalicitacion')),
            ('solicitado_por',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name='revisiones_licitacion_solicitadas',to=settings.AUTH_USER_MODEL)),
            ('resuelto_por',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='revisiones_licitacion_resueltas',to=settings.AUTH_USER_MODEL)),
        ],
        options={'ordering':('-version',),'constraints':[
            models.UniqueConstraint(fields=('expediente','version'),name='lic_rev_version_unica'),
            models.CheckConstraint(condition=models.Q(version__gte=1),name='lic_rev_version_positiva'),
            models.CheckConstraint(condition=(models.Q(estado='PENDIENTE',resuelto_por__isnull=True,resuelto_en__isnull=True,motivo='') | models.Q(estado__in=['AUTORIZADA','DEVUELTA'],resuelto_por__isnull=False,resuelto_en__isnull=False)),name='lic_rev_resolucion_coherente'),
        ]},
    )]
