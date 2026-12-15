from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('licitaciones', '0015_facturacion_cobros'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='CierreLicitacion', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('registrado_en', models.DateTimeField(auto_now_add=True)),
        ('version_expediente', models.PositiveIntegerField()),
        ('observaciones', models.TextField()),
        ('snapshot', models.JSONField(default=dict)),
        ('expediente', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='cierre_contractual', to='licitaciones.expedientelicitacion')),
        ('registrado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
    ])]
