import uuid
from decimal import Decimal

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("compras", "0011_ingresoprotegidodestinocompra"),
    ]

    operations = [
        migrations.AddField(
            model_name="solicitudcompra",
            name="flujo_comercial_version",
            field=models.CharField(
                blank=True,
                choices=[("ALCANCE_V1", "Validación previa de alcance")],
                help_text="Vacío identifica expedientes históricos anteriores a la validación previa de alcance.",
                max_length=24,
                null=True,
            ),
        ),
        migrations.CreateModel(
            name="ValidacionAlcanceCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("clave_idempotencia", models.UUIDField(editable=False, unique=True)),
                ("folio", models.CharField(editable=False, max_length=36, unique=True)),
                ("version", models.PositiveIntegerField()),
                ("estado", models.CharField(choices=[("PENDIENTE", "Pendiente de Dirección"), ("AUTORIZADA", "Alcance autorizado"), ("DEVUELTA", "Devuelta para aclaración"), ("SUSTITUIDA", "Sustituida por una nueva versión")], default="PENDIENTE", max_length=20)),
                ("justificacion_revision", models.TextField()),
                ("solicitada_en", models.DateTimeField(auto_now_add=True)),
                ("decidida_en", models.DateTimeField(blank=True, null=True)),
                ("clave_decision_idempotencia", models.UUIDField(blank=True, editable=False, null=True, unique=True)),
                ("decision_observaciones", models.TextField(blank=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("decidida_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="validaciones_alcance_decididas", to=settings.AUTH_USER_MODEL)),
                ("solicitud", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="validaciones_alcance", to="compras.solicitudcompra")),
                ("solicitada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="validaciones_alcance_solicitadas", to=settings.AUTH_USER_MODEL)),
                ("sustituye_a", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="versiones_sustitutas", to="compras.validacionalcancecompra")),
            ],
            options={"ordering": ["-solicitada_en", "-pk"]},
        ),
        migrations.CreateModel(
            name="DecisionAlcancePartidaCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("resolucion", models.CharField(choices=[("AUTORIZAR_TOTAL", "Autorizar cantidad completa"), ("AUTORIZAR_PARCIAL", "Autorizar cantidad parcial"), ("EXCLUIR", "Excluir de esta compra")], max_length=24)),
                ("cantidad_solicitada_snapshot", models.DecimalField(decimal_places=2, max_digits=12)),
                ("cantidad_autorizada", models.DecimalField(decimal_places=2, max_digits=12)),
                ("cantidad_excluida", models.DecimalField(decimal_places=2, max_digits=12)),
                ("tratamiento_exclusion", models.CharField(blank=True, choices=[("NO_ADQUIRIR_EN_ESTA_SOLICITUD", "No adquirir en esta solicitud"), ("DIFERIR_A_NUEVA_SOLICITUD", "Diferir a una nueva solicitud")], max_length=40)),
                ("justificacion", models.TextField(blank=True)),
                ("decidida_en", models.DateTimeField(auto_now_add=True)),
                ("decidida_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="decisiones_alcance_partida", to=settings.AUTH_USER_MODEL)),
                ("partida", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="decisiones_alcance", to="compras.partidasolicitudcompra")),
                ("validacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="decisiones", to="compras.validacionalcancecompra")),
            ],
            options={"ordering": ["partida__orden", "pk"]},
        ),
        migrations.CreateModel(
            name="HistorialValidacionAlcanceCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("accion", models.CharField(choices=[("ENVIADA", "Enviada a Dirección"), ("AUTORIZADA", "Alcance autorizado"), ("DEVUELTA", "Devuelta para aclaración"), ("SUSTITUIDA", "Versión sustituida")], max_length=20)),
                ("observaciones", models.TextField(blank=True)),
                ("metadatos", models.JSONField(default=dict)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("validacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="historial", to="compras.validacionalcancecompra")),
            ],
            options={"ordering": ["-creado_en", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="validacionalcancecompra",
            constraint=models.UniqueConstraint(fields=("solicitud", "version"), name="compras_alcance_version_unica"),
        ),
        migrations.AddConstraint(
            model_name="decisionalcancepartidacompra",
            constraint=models.UniqueConstraint(fields=("validacion", "partida"), name="compras_alcance_partida_unica"),
        ),
        migrations.AddConstraint(
            model_name="decisionalcancepartidacompra",
            constraint=models.CheckConstraint(condition=models.Q(("cantidad_solicitada_snapshot__gt", Decimal("0"))), name="compras_alcance_solicitada_gt_0"),
        ),
        migrations.AddConstraint(
            model_name="decisionalcancepartidacompra",
            constraint=models.CheckConstraint(condition=models.Q(("cantidad_autorizada__gte", Decimal("0"))), name="compras_alcance_autorizada_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="decisionalcancepartidacompra",
            constraint=models.CheckConstraint(condition=models.Q(("cantidad_excluida__gte", Decimal("0"))), name="compras_alcance_excluida_gte_0"),
        ),
        migrations.AddConstraint(
            model_name="decisionalcancepartidacompra",
            constraint=models.CheckConstraint(condition=models.Q(("cantidad_solicitada_snapshot", models.F("cantidad_autorizada") + models.F("cantidad_excluida"))), name="compras_alcance_cantidades_concilian"),
        ),
    ]
