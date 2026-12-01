import decimal
import uuid

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0002_versiondatosfiscalescliente"),
        ("recursos_humanos", "0072_resguardos_persona_operativa"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExpedienteFacturacion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("origen", models.CharField(choices=[("INDEPENDIENTE", "Facturación independiente")], default="INDEPENDIENTE", editable=False, max_length=20)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("area", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="expedientes_facturacion", to="recursos_humanos.area")),
                ("cliente", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="expedientes_facturacion", to="ventas.cliente")),
                ("creado_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="expedientes_facturacion_creados", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Expediente de facturación",
                "verbose_name_plural": "Expedientes de facturación",
                "ordering": ("-creado_en", "-pk"),
                "indexes": [
                    models.Index(fields=["cliente", "-creado_en"], name="fin_expediente_cliente_idx"),
                    models.Index(fields=["area", "-creado_en"], name="fin_expediente_area_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="Prefactura",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("revision", models.PositiveIntegerField(default=1, editable=False)),
                ("estado", models.CharField(choices=[("BORRADOR", "Borrador")], default="BORRADOR", editable=False, max_length=16)),
                ("receptor_snapshot", models.JSONField(default=dict, editable=False)),
                ("receptor_hash", models.CharField(editable=False, max_length=64)),
                ("moneda", models.CharField(choices=[("MXN", "Peso mexicano")], default="MXN", editable=False, max_length=3)),
                ("observaciones", models.TextField(blank=True, max_length=2000)),
                ("subtotal", models.DecimalField(decimal_places=2, default=decimal.Decimal("0.00"), editable=False, max_digits=18)),
                ("total_impuestos_trasladados", models.DecimalField(decimal_places=2, default=decimal.Decimal("0.00"), editable=False, max_digits=18)),
                ("total", models.DecimalField(decimal_places=2, default=decimal.Decimal("0.00"), editable=False, max_digits=18)),
                ("version_contenido", models.PositiveIntegerField(default=1, editable=False)),
                ("huella_contenido", models.CharField(editable=False, max_length=64)),
                ("clave_idempotencia", models.UUIDField(editable=False, unique=True)),
                ("huella_solicitud", models.CharField(editable=False, max_length=64)),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                ("actualizada_en", models.DateTimeField(auto_now=True)),
                ("actualizada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="prefacturas_actualizadas", to=settings.AUTH_USER_MODEL)),
                ("area_competente", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas", to="recursos_humanos.area")),
                ("configuracion_emisor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas", to="finanzas.configuracionfiscalemisor")),
                ("creador_original", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas_creadas", to=settings.AUTH_USER_MODEL)),
                ("emisor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas", to="finanzas.emisorfiscal")),
                ("expediente", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas", to="finanzas.expedientefacturacion")),
                ("receptor_version", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas", to="finanzas.versiondatosfiscalescliente")),
                ("responsable", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prefacturas_asignadas", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Prefactura",
                "verbose_name_plural": "Prefacturas",
                "ordering": ("-actualizada_en", "-pk"),
                "indexes": [
                    models.Index(fields=["responsable", "estado", "-actualizada_en"], name="fin_pref_resp_estado_idx"),
                    models.Index(fields=["area_competente", "estado", "-actualizada_en"], name="fin_pref_area_estado_idx"),
                    models.Index(fields=["emisor", "estado"], name="fin_pref_emisor_estado_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(fields=("expediente", "revision"), name="fin_prefactura_expediente_revision_uniq"),
                    models.CheckConstraint(condition=models.Q(revision__gt=0), name="fin_prefactura_revision_gt_0"),
                    models.CheckConstraint(condition=models.Q(version_contenido__gt=0), name="fin_prefactura_version_contenido_gt_0"),
                    models.CheckConstraint(condition=(models.Q(subtotal__gte=0) & models.Q(total_impuestos_trasladados__gte=0) & models.Q(total__gte=0)), name="fin_prefactura_totales_no_negativos_ck"),
                ],
            },
        ),
        migrations.CreateModel(
            name="PrefacturaConcepto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("numero", models.PositiveIntegerField()),
                ("clave_sat", models.CharField(editable=False, max_length=20)),
                ("unidad_sat", models.CharField(editable=False, max_length=20)),
                ("unidad_descripcion", models.CharField(editable=False, max_length=180)),
                ("descripcion_origen", models.TextField()),
                ("descripcion", models.TextField()),
                ("cantidad", models.DecimalField(decimal_places=6, max_digits=18, validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.000001"))])),
                ("valor_unitario", models.DecimalField(decimal_places=6, max_digits=18, validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.000001"))])),
                ("importe", models.DecimalField(decimal_places=2, editable=False, max_digits=18)),
                ("tratamiento_fiscal", models.CharField(choices=[("IVA_16", "IVA trasladado 16 %")], default="IVA_16", max_length=16)),
                ("objeto_impuesto", models.CharField(default="02", editable=False, max_length=2)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("clave_sat_catalogo", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="conceptos_prefactura", to="ventas.clavesat")),
                ("prefactura", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="conceptos", to="finanzas.prefactura")),
                ("unidad_sat_catalogo", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="conceptos_prefactura", to="ventas.unidadsat")),
            ],
            options={
                "verbose_name": "Concepto de prefactura",
                "verbose_name_plural": "Conceptos de prefactura",
                "ordering": ("numero", "pk"),
                "indexes": [models.Index(fields=["prefactura", "numero"], name="fin_pref_concepto_orden_idx")],
                "constraints": [
                    models.UniqueConstraint(fields=("prefactura", "numero"), name="fin_pref_concepto_numero_uniq"),
                    models.CheckConstraint(condition=models.Q(numero__gt=0), name="fin_pref_concepto_numero_gt_0"),
                    models.CheckConstraint(condition=models.Q(cantidad__gt=0), name="fin_pref_concepto_cantidad_gt_0"),
                    models.CheckConstraint(condition=models.Q(valor_unitario__gt=0), name="fin_pref_concepto_valor_gt_0"),
                    models.CheckConstraint(condition=models.Q(importe__gte=0), name="fin_pref_concepto_importe_gte_0"),
                ],
            },
        ),
        migrations.CreateModel(
            name="PrefacturaConceptoImpuesto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("impuesto", models.CharField(choices=[("002", "IVA")], default="002", editable=False, max_length=3)),
                ("tipo_factor", models.CharField(choices=[("Tasa", "Tasa")], default="Tasa", editable=False, max_length=8)),
                ("tasa_cuota", models.DecimalField(decimal_places=6, default=decimal.Decimal("0.160000"), editable=False, max_digits=8)),
                ("base", models.DecimalField(decimal_places=2, editable=False, max_digits=18)),
                ("importe", models.DecimalField(decimal_places=2, editable=False, max_digits=18)),
                ("concepto", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="impuestos", to="finanzas.prefacturaconcepto")),
            ],
            options={
                "verbose_name": "Impuesto de concepto de prefactura",
                "verbose_name_plural": "Impuestos de conceptos de prefactura",
                "constraints": [
                    models.UniqueConstraint(fields=("concepto", "impuesto"), name="fin_pref_concepto_impuesto_uniq"),
                    models.CheckConstraint(condition=models.Q(base__gte=0), name="fin_pref_impuesto_base_gte_0"),
                    models.CheckConstraint(condition=models.Q(importe__gte=0), name="fin_pref_impuesto_importe_gte_0"),
                    models.CheckConstraint(condition=models.Q(tasa_cuota=decimal.Decimal("0.160000")), name="fin_pref_impuesto_tasa_iva_16_ck"),
                ],
            },
        ),
    ]
