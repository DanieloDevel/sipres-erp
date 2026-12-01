import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0003_prefacturacion_independiente"),
        ("proyectos", "0001_autorizacion_facturacion_postoperativa"),
        ("ventas", "0037_permiso_gestion_site_surveys"),
    ]

    operations = [
        migrations.AlterField(
            model_name="expedientefacturacion",
            name="origen",
            field=models.CharField(choices=[("INDEPENDIENTE", "Facturación independiente"), ("COTIZACION", "Cotización autorizada")], default="INDEPENDIENTE", editable=False, max_length=20),
        ),
        migrations.AddField(
            model_name="expedientefacturacion",
            name="cotizacion",
            field=models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="expedientes_facturacion_vinculados", to="ventas.cotizacion"),
        ),
        migrations.AddField(
            model_name="expedientefacturacion",
            name="cotizacion_consecutivo",
            field=models.PositiveIntegerField(blank=True, editable=False, help_text="Identificador estable de la cadena comercial vinculada.", null=True, unique=True),
        ),
        migrations.AddIndex(
            model_name="expedientefacturacion",
            index=models.Index(fields=["origen", "-creado_en"], name="fin_expediente_origen_idx"),
        ),
        migrations.AddConstraint(
            model_name="expedientefacturacion",
            constraint=models.CheckConstraint(condition=(models.Q(("cotizacion__isnull", True), ("cotizacion_consecutivo__isnull", True), ("origen", "INDEPENDIENTE")) | models.Q(("cotizacion__isnull", False), ("cotizacion_consecutivo__isnull", False), ("origen", "COTIZACION"))), name="fin_expediente_origen_vinculo_ck"),
        ),
        migrations.RemoveConstraint(
            model_name="prefacturaconcepto",
            name="fin_pref_concepto_valor_gt_0",
        ),
        migrations.AlterField(
            model_name="prefacturaconcepto",
            name="valor_unitario",
            field=models.DecimalField(decimal_places=6, max_digits=18, validators=[django.core.validators.MinValueValidator(Decimal("0.000000"))]),
        ),
        migrations.AddConstraint(
            model_name="prefacturaconcepto",
            constraint=models.CheckConstraint(condition=models.Q(("valor_unitario__gte", 0)), name="fin_pref_concepto_valor_gte_0"),
        ),
    ]
