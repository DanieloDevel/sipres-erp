from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("finanzas", "0008_condiciones_pago")]
    operations = [migrations.AddField(model_name="prefactura", name="lista_revision", field=models.BooleanField(default=False, editable=False))]
