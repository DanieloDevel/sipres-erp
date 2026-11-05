# Generated manually for per-user notification reads; intentionally unapplied.

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("sistema", "0020_permisorolmodulo_puede_administrar_folios_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="LecturaNotificacionSistema",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("leida_en", models.DateTimeField(auto_now_add=True)),
                (
                    "notificacion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lecturas",
                        to="sistema.notificacionsistema",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lecturas_notificaciones_sistema",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Lectura de notificación del sistema",
                "verbose_name_plural": "Lecturas de notificaciones del sistema",
                "indexes": [
                    models.Index(
                        fields=["usuario", "notificacion"],
                        name="sistema_lec_usuario_notif_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("notificacion", "usuario"),
                        name="sistema_lectura_notificacion_usuario_unica",
                    ),
                ],
            },
        ),
    ]
