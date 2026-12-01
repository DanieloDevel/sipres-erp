from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("finanzas", "0007_precision_impuesto_concepto")]
    operations = [
        migrations.AddField(model_name="prefactura", name="condiciones_pago", field=models.JSONField(default=dict, blank=True)),
        migrations.AddField(model_name="preparacionprefacturavinculada", name="condiciones_pago", field=models.JSONField(default=dict, blank=True)),
    ]
