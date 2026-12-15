from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('licitaciones', '0007_mercado'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name='VersionEconomicaLicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('version', models.PositiveIntegerField()),
                ('parametros', models.JSONField(default=dict)),
                ('snapshot', models.JSONField(default=dict)),
                ('huella_mercado', models.CharField(max_length=64)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('creado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versiones_economicas_licitacion', to=settings.AUTH_USER_MODEL)),
                ('expediente', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versiones_economicas', to='licitaciones.expedientelicitacion')),
            ],
            options={'ordering': ('-version',), 'constraints': [models.UniqueConstraint(fields=('expediente', 'version'), name='lic_econ_version_unica')]},
        ),
    ]
