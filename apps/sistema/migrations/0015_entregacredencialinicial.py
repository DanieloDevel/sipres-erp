import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("recursos_humanos", "0069_supervisor_externo_usuario"),
        ("sistema", "0014_rolsistema_clave_roles_especializados"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EntregaCredencialInicial",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("folio", models.CharField(max_length=40, unique=True)),
                ("estado", models.CharField(choices=[("PENDIENTE", "Pendiente de entrega"), ("ENTREGADA", "Entregada"), ("ANULADA", "Anulada")], default="PENDIENTE", max_length=20)),
                ("ficha_nombre", models.CharField(max_length=180)),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                ("entregada_en", models.DateTimeField(blank=True, null=True)),
                ("anulada_en", models.DateTimeField(blank=True, null=True)),
                ("motivo_anulacion", models.CharField(blank=True, max_length=300)),
                ("anulada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="credenciales_iniciales_anuladas", to=settings.AUTH_USER_MODEL)),
                ("creada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="credenciales_iniciales_creadas", to=settings.AUTH_USER_MODEL)),
                ("entregada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="credenciales_iniciales_entregadas", to=settings.AUTH_USER_MODEL)),
                ("trabajador", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="entregas_credencial_inicial", to="recursos_humanos.trabajador")),
                ("usuario", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="entregas_credencial_inicial", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-creada_en", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="entregacredencialinicial",
            constraint=models.UniqueConstraint(condition=models.Q(("estado", "PENDIENTE")), fields=("usuario",), name="sis_credencial_pendiente_usuario_uniq"),
        ),
    ]
