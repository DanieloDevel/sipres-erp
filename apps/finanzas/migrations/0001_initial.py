import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("direccion", "0004_salariominimogeneral"),
        ("sistema", "0022_permisos_administracion_fiscal"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="EmisorFiscal",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("rfc", models.CharField(max_length=13, unique=True)),
                ("alias", models.CharField(help_text="Nombre breve para identificar al emisor dentro de SiPREs.", max_length=120)),
                ("tipo_persona", models.CharField(choices=[("FISICA", "Persona física"), ("MORAL", "Persona moral")], max_length=10)),
                ("activo", models.BooleanField(default=True)), ("orden", models.PositiveSmallIntegerField(default=0)),
                ("creado_en", models.DateTimeField(auto_now_add=True)), ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("actualizado_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="emisores_fiscales_actualizados", to=settings.AUTH_USER_MODEL)),
                ("creado_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="emisores_fiscales_creados", to=settings.AUTH_USER_MODEL)),
                ("empresa", models.ForeignKey(blank=True, help_text="Relación organizacional opcional; no sustituye la identidad fiscal.", null=True, on_delete=django.db.models.deletion.PROTECT, related_name="emisores_fiscales", to="direccion.empresa")),
            ],
            options={"verbose_name": "Emisor fiscal", "verbose_name_plural": "Emisores fiscales", "ordering": ("orden", "alias", "rfc"), "indexes": [models.Index(fields=["activo", "orden"], name="fin_emisor_act_orden_idx")]},
        ),
        migrations.CreateModel(
            name="ConfiguracionFiscalEmisor",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.PositiveIntegerField()),
                ("estado", models.CharField(choices=[("BORRADOR", "Borrador"), ("VIGENTE", "Vigente"), ("RETIRADA", "Retirada")], default="BORRADOR", max_length=12)),
                ("vigencia_slot", models.CharField(blank=True, editable=False, help_text="Candado técnico para garantizar una sola versión vigente por emisor.", max_length=12, null=True)),
                ("razon_social", models.CharField(max_length=254)),
                ("regimen_fiscal", models.CharField(help_text="Clave SAT de tres dígitos, validada documentalmente.", max_length=3)),
                ("codigo_postal_expedicion", models.CharField(max_length=5)),
                ("observaciones", models.TextField(blank=True, max_length=2000)),
                ("vigente_desde", models.DateTimeField(blank=True, editable=False, null=True)), ("vigente_hasta", models.DateTimeField(blank=True, editable=False, null=True)),
                ("creada_en", models.DateTimeField(auto_now_add=True)), ("actualizada_en", models.DateTimeField(auto_now=True)), ("activada_en", models.DateTimeField(blank=True, editable=False, null=True)),
                ("activada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="configuraciones_fiscales_activadas", to=settings.AUTH_USER_MODEL)),
                ("actualizada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="configuraciones_fiscales_actualizadas", to=settings.AUTH_USER_MODEL)),
                ("creada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="configuraciones_fiscales_creadas", to=settings.AUTH_USER_MODEL)),
                ("emisor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="configuraciones", to="finanzas.emisorfiscal")),
            ],
            options={
                "verbose_name": "Configuración fiscal de emisor", "verbose_name_plural": "Configuraciones fiscales de emisores", "ordering": ("emisor", "-version"),
                "indexes": [models.Index(fields=["emisor", "estado"], name="fin_config_emisor_est_idx")],
                "constraints": [
                    models.UniqueConstraint(fields=("emisor", "version"), name="fin_config_emisor_version_uniq"),
                    models.UniqueConstraint(fields=("emisor", "vigencia_slot"), name="fin_config_emisor_vigente_uniq"),
                    models.CheckConstraint(condition=models.Q(version__gt=0), name="fin_config_version_gt_0"),
                    models.CheckConstraint(condition=(models.Q(estado="VIGENTE", vigencia_slot="VIGENTE") | ((models.Q(estado="BORRADOR") | models.Q(estado="RETIRADA")) & models.Q(vigencia_slot__isnull=True))), name="fin_config_slot_estado_ck"),
                ],
            },
        ),
        migrations.CreateModel(
            name="HistorialConfiguracionFiscalEmisor",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("accion", models.CharField(choices=[("CREADA", "Creada"), ("EDITADA", "Editada"), ("ACTIVADA", "Activada"), ("RETIRADA", "Retirada")], max_length=12)),
                ("estado_anterior", models.CharField(blank=True, max_length=12)), ("estado_nuevo", models.CharField(max_length=12)),
                ("snapshot", models.JSONField(default=dict)), ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="historial_configuracion_fiscal", to=settings.AUTH_USER_MODEL)),
                ("configuracion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="historial", to="finanzas.configuracionfiscalemisor")),
            ],
            options={"verbose_name": "Historial de configuración fiscal", "verbose_name_plural": "Historial de configuraciones fiscales", "ordering": ("-creado_en", "-pk"), "indexes": [models.Index(fields=["configuracion", "-creado_en"], name="fin_hist_config_fecha_idx")]},
        ),
    ]
