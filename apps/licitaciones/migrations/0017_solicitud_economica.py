from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [('licitaciones', '0016_cierre_contractual'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='SolicitudEconomicaLicitacion', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('huella_mercado', models.CharField(max_length=64)),
        ('snapshot', models.JSONField(default=dict)),
        ('solicitado_en', models.DateTimeField(auto_now_add=True)),
        ('liberado_en', models.DateTimeField(null=True, blank=True)),
        ('invalidada_en', models.DateTimeField(null=True, blank=True)),
        ('expediente', models.ForeignKey(on_delete=deletion.PROTECT, related_name='solicitudes_economicas', to='licitaciones.expedientelicitacion')),
        ('solicitado_por', models.ForeignKey(on_delete=deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
        ('borrador', models.ForeignKey(on_delete=deletion.PROTECT, null=True, blank=True, related_name='+', to='licitaciones.versioneconomicalicitacion')),
        ('liberada', models.ForeignKey(on_delete=deletion.PROTECT, null=True, blank=True, related_name='+', to='licitaciones.versioneconomicalicitacion')),
        ('liberado_por', models.ForeignKey(on_delete=deletion.PROTECT, null=True, blank=True, related_name='+', to=settings.AUTH_USER_MODEL)),
    ], options={'ordering': ('-pk',)})]
