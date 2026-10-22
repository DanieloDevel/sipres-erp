from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0035_normalizar_caras_racks_efg"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="existenciaalmacen", name="oculta_en_listado",
            field=models.BooleanField(
                default=False,
                help_text="Preferencia visual para posiciones vacías; no afecta su operatividad.",
            ),
        ),
        migrations.AddField(
            model_name="existenciaalmacen", name="ocultada_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="existenciaalmacen", name="ocultada_por",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="existencias_ocultadas_del_listado", to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="existenciaalmacen", name="restaurada_en",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="existenciaalmacen", name="restaurada_por",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="existencias_restauradas_al_listado", to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="movimientoinventarioalmacen", name="ocultar_origen_vacio",
            field=models.BooleanField(
                blank=True, null=True,
                help_text="Decisión visual aplicada al origen de un traslado total.",
            ),
        ),
    ]
