from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('direccion', '0002_configuracionsalariocontractual'),
        ('recursos_humanos', '0032_plantilladocumento_empresa'),
    ]
    operations = [
        migrations.RenameField(
            model_name='trabajador',
            old_name='salario_diario',
            new_name='salario_real_diario',
        ),
        migrations.AlterField(
            model_name='trabajador',
            name='salario_real_diario',
            field=models.DecimalField(
                decimal_places=2,
                max_digits=10,
                verbose_name='Salario real diario',
            ),
        ),
        migrations.AddField(
            model_name='contratotrabajador',
            name='configuracion_salarial',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='contratos', to='direccion.configuracionsalariocontractual', verbose_name='Configuración salarial aplicada'),
        ),
        migrations.AddField(
            model_name='contratotrabajador',
            name='salario_contractual_diario',
            field=models.DecimalField(blank=True, decimal_places=2, help_text='Copia histórica del monto utilizado al generar el contrato.', max_digits=10, null=True, verbose_name='Salario diario aplicado al contrato'),
        ),
    ]
