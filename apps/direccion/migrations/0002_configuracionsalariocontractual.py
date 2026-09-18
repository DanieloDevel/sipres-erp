from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('direccion', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='ConfiguracionSalarioContractual',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=160, verbose_name='Nombre o referencia')),
                ('monto_diario', models.DecimalField(decimal_places=2, max_digits=10, verbose_name='Monto diario contractual')),
                ('vigencia_inicio', models.DateField(verbose_name='Inicio de vigencia')),
                ('vigencia_fin', models.DateField(blank=True, null=True, verbose_name='Fin de vigencia')),
                ('fundamento_observaciones', models.TextField(blank=True, null=True, verbose_name='Fundamento u observaciones')),
                ('activa', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
                ('creado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='configuraciones_salario_contractual_creadas', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Configuración de salario contractual',
                'verbose_name_plural': 'Configuraciones de salario contractual',
                'ordering': ['-vigencia_inicio', '-id'],
            },
        ),
    ]
