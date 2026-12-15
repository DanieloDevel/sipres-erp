from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('licitaciones', '0005_repositorio'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='EventoLicitacion', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('tipo', models.CharField(max_length=20, choices=[('JUNTA','Junta de aclaraciones'),('VISITA','Visita al sitio'),('PRESENTACION','Presentación de propuestas'),('APERTURA','Apertura de propuestas'),('FALLO','Fallo'),('FIRMA','Firma de contrato'),('OTRO','Otro')])),
        ('titulo', models.CharField(blank=True, max_length=180)),
        ('fecha', models.DateTimeField()),
        ('lugar', models.CharField(blank=True, max_length=255)),
        ('enlace', models.URLField(blank=True, max_length=1000)),
        ('notas', models.TextField(blank=True)),
        ('estado', models.CharField(max_length=16, choices=[('PROGRAMADO','Programado'),('REALIZADO','Realizado'),('CANCELADO','Cancelado')], default='PROGRAMADO')),
        ('creado_en', models.DateTimeField(auto_now_add=True)),
        ('actualizado_en', models.DateTimeField(auto_now=True)),
        ('expediente', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='eventos', to='licitaciones.expedientelicitacion')),
        ('creado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='eventos_licitacion_creados', to=settings.AUTH_USER_MODEL)),
        ('actualizado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='eventos_licitacion_actualizados', to=settings.AUTH_USER_MODEL)),
    ], options={'ordering':('fecha','pk'), 'indexes':[models.Index(fields=['fecha','estado'], name='lic_evento_fecha_estado')], 'constraints':[
        models.CheckConstraint(condition=models.Q(tipo__in=['JUNTA','VISITA','PRESENTACION','APERTURA','FALLO','FIRMA','OTRO']), name='lic_evento_tipo_valido'),
        models.CheckConstraint(condition=models.Q(estado__in=['PROGRAMADO','REALIZADO','CANCELADO']), name='lic_evento_estado_valido'),
        models.CheckConstraint(condition=~models.Q(tipo='OTRO') | ~models.Q(titulo=''), name='lic_evento_otro_titulo'),
    ]})]
