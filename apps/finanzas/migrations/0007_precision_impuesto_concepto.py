# Ampliar escala sin reducir capacidad entera ni recalcular documentos existentes.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0006_preparacion_prefactura_vinculada")]
    operations = [
        migrations.AlterField(
            model_name="prefacturaconceptoimpuesto",
            name="importe",
            field=models.DecimalField(max_digits=22, decimal_places=6, editable=False),
        ),
    ]
