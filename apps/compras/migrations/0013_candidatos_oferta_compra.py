import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("compras", "0012_validacion_alcance_previa"),
    ]

    operations = [
        migrations.AlterField(
            model_name="comparativocompra",
            name="estado",
            field=models.CharField(
                choices=[
                    ("EN_PREPARACION", "En preparación"),
                    ("CANDIDATOS_PRESENTADOS", "Candidatos presentados a Dirección"),
                    ("PREPARADO", "Preparado para autorización"),
                ],
                default="EN_PREPARACION",
                max_length=24,
            ),
        ),
        migrations.CreateModel(
            name="CandidatoOfertaCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("justificacion", models.TextField()),
                ("activo", models.BooleanField(default=True)),
                ("propuesto_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("comparativo", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="candidatos", to="compras.comparativocompra")),
                ("oferta", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="candidaturas", to="compras.partidacotizacionproveedor")),
                ("partida_solicitud", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="candidatos_compra", to="compras.partidasolicitudcompra")),
                ("propuesto_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="candidatos_compra_propuestos", to=settings.AUTH_USER_MODEL)),
                ("validacion_alcance", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="candidatos", to="compras.validacionalcancecompra")),
            ],
            options={"ordering": ["partida_solicitud__orden", "oferta__cotizacion__proveedor__nombre", "pk"]},
        ),
        migrations.CreateModel(
            name="PresentacionCandidatosCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uuid", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("clave_idempotencia", models.UUIDField(editable=False, unique=True)),
                ("folio", models.CharField(editable=False, max_length=36, unique=True)),
                ("version", models.PositiveIntegerField()),
                ("estado", models.CharField(choices=[("PRESENTADA", "Presentada a Dirección"), ("DEVUELTA", "Devuelta para correcciones"), ("SUSTITUIDA", "Sustituida por una nueva presentación")], default="PRESENTADA", max_length=20)),
                ("snapshot_candidatos", models.JSONField()),
                ("huella_snapshot", models.CharField(editable=False, max_length=64)),
                ("observaciones_compras", models.TextField(blank=True)),
                ("enviada_en", models.DateTimeField(auto_now_add=True)),
                ("devuelta_en", models.DateTimeField(blank=True, null=True)),
                ("motivo_devolucion", models.TextField(blank=True)),
                ("clave_devolucion_idempotencia", models.UUIDField(blank=True, editable=False, null=True, unique=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("comparativo", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="presentaciones_candidatos", to="compras.comparativocompra")),
                ("devuelta_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="presentaciones_candidatos_devueltas", to=settings.AUTH_USER_MODEL)),
                ("enviada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="presentaciones_candidatos_enviadas", to=settings.AUTH_USER_MODEL)),
                ("validacion_alcance", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="presentaciones_candidatos", to="compras.validacionalcancecompra")),
            ],
            options={"ordering": ["-enviada_en", "-pk"]},
        ),
        migrations.CreateModel(
            name="HistorialCandidatoOfertaCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("accion", models.CharField(choices=[("AGREGADO", "Agregado como candidato"), ("ACTUALIZADO", "Justificación actualizada"), ("RETIRADO", "Retirado de candidatos"), ("INVALIDADO", "Invalidado por cambio de oferta o alcance")], max_length=20)),
                ("justificacion", models.TextField(blank=True)),
                ("metadatos", models.JSONField(default=dict)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("candidato", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="historial", to="compras.candidatoofertacompra")),
            ],
            options={"ordering": ["-creado_en", "-pk"]},
        ),
        migrations.CreateModel(
            name="HistorialPresentacionCandidatosCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("accion", models.CharField(choices=[("PRESENTADA", "Presentada a Dirección"), ("DEVUELTA", "Devuelta para correcciones"), ("SUSTITUIDA", "Sustituida por una nueva versión")], max_length=20)),
                ("observaciones", models.TextField(blank=True)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("presentacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="historial", to="compras.presentacioncandidatoscompra")),
            ],
            options={"ordering": ["-creado_en", "-pk"]},
        ),
        migrations.CreateModel(
            name="EvidenciaPresentacionCandidatosCompra",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("documento", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="presentaciones_candidatos", to="compras.documentocotizacionproveedor")),
                ("presentacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="evidencias", to="compras.presentacioncandidatoscompra")),
            ],
        ),
        migrations.AddConstraint(
            model_name="candidatoofertacompra",
            constraint=models.UniqueConstraint(fields=("comparativo", "validacion_alcance", "oferta"), name="compras_candidato_oferta_contexto_unico"),
        ),
        migrations.AddConstraint(
            model_name="presentacioncandidatoscompra",
            constraint=models.UniqueConstraint(fields=("comparativo", "version"), name="compras_presentacion_candidatos_version_unica"),
        ),
        migrations.AddConstraint(
            model_name="evidenciapresentacioncandidatoscompra",
            constraint=models.UniqueConstraint(fields=("presentacion", "documento"), name="compras_presentacion_candidato_evidencia_unica"),
        ),
    ]
