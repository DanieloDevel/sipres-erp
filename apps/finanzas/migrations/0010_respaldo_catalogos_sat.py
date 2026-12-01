from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0009_prefactura_lista_revision")]
    operations = [migrations.AddField(model_name="prefacturaconcepto",
        name="respaldo_catalogos_sat", field=models.JSONField(default=dict, blank=True, editable=False))]
