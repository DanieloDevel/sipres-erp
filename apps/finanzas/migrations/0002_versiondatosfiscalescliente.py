import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0001_initial"),
        ("sistema", "0023_permisos_prefacturacion"),
        ("ventas", "0037_permiso_gestion_site_surveys"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="VersionDatosFiscalesCliente",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.PositiveIntegerField()),
                ("vigencia_slot", models.CharField(blank=True, editable=False, help_text="Candado técnico para una sola versión fiscal vigente por cliente.", max_length=12, null=True)),
                ("rfc", models.CharField(max_length=13)),
                ("razon_social", models.CharField(max_length=220)),
                ("regimen_fiscal", models.CharField(max_length=3)),
                ("codigo_postal_fiscal", models.CharField(max_length=5)),
                ("domicilio_fiscal", models.TextField(blank=True)),
                ("correo_facturacion", models.EmailField(blank=True, max_length=254)),
                ("procedencia", models.CharField(choices=[("FINANZAS", "Captura desde Finanzas"), ("VENTAS", "Captura desde Ventas"), ("MIGRACION", "Migración controlada")], default="FINANZAS", max_length=12)),
                ("motivo", models.CharField(blank=True, max_length=500)),
                ("huella_contenido", models.CharField(db_index=True, editable=False, max_length=64)),
                ("vigente_desde", models.DateTimeField(auto_now_add=True)),
                ("vigente_hasta", models.DateTimeField(blank=True, editable=False, null=True)),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                ("cliente", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="versiones_datos_fiscales", to="ventas.cliente")),
                ("cliente_fiscal", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="versiones_historicas", to="ventas.clientefiscal")),
                ("creada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="versiones_fiscales_receptor_creadas", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Versión de datos fiscales del cliente",
                "verbose_name_plural": "Versiones de datos fiscales de clientes",
                "ordering": ("cliente", "-version"),
                "indexes": [models.Index(fields=["cliente", "-version"], name="fin_receptor_cliente_ver_idx")],
                "constraints": [
                    models.UniqueConstraint(fields=("cliente", "version"), name="fin_receptor_cliente_version_uniq"),
                    models.UniqueConstraint(fields=("cliente", "vigencia_slot"), name="fin_receptor_cliente_vigente_uniq"),
                    models.CheckConstraint(condition=models.Q(version__gt=0), name="fin_receptor_version_gt_0"),
                    models.CheckConstraint(condition=(models.Q(vigencia_slot="VIGENTE", vigente_hasta__isnull=True) | models.Q(vigencia_slot__isnull=True, vigente_hasta__isnull=False)), name="fin_receptor_vigencia_estado_ck"),
                    models.CheckConstraint(condition=(models.Q(vigente_hasta__isnull=True) | models.Q(vigente_hasta__gte=models.F("vigente_desde"))), name="fin_receptor_vigencia_fechas_ck"),
                ],
            },
        ),
    ]
