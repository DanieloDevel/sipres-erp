import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("recursos_humanos", "0070_trabajador_puede_realizar_instalaciones"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PersonaOperativa",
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
                (
                    "clave",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                (
                    "vinculacion_multiple_confirmada",
                    models.BooleanField(
                        default=False,
                        editable=False,
                        help_text=(
                            "Indica que la correspondencia entre el expediente laboral y el "
                            "expediente externo fue revisada expresamente."
                        ),
                    ),
                ),
                (
                    "fecha_confirmacion_vinculacion",
                    models.DateTimeField(blank=True, editable=False, null=True),
                ),
                (
                    "metadatos_vinculacion",
                    models.JSONField(blank=True, default=dict, editable=False),
                ),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                (
                    "personal_externo",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="identidad_operativa",
                        to="recursos_humanos.personalexterno",
                    ),
                ),
                (
                    "trabajador",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="identidad_operativa",
                        to="recursos_humanos.trabajador",
                    ),
                ),
                (
                    "usuario",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="persona_operativa",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "vinculada_por",
                    models.ForeignKey(
                        blank=True,
                        editable=False,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="personas_operativas_vinculadas",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "vinculacion_confirmada_por",
                    models.ForeignKey(
                        blank=True,
                        editable=False,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="vinculaciones_persona_operativa_confirmadas",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Persona operativa",
                "verbose_name_plural": "Personas operativas",
                "ordering": ("pk",),
            },
        ),
        migrations.AddConstraint(
            model_name="personaoperativa",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("trabajador__isnull", False))
                    | models.Q(("personal_externo__isnull", False))
                ),
                name="rrhh_persona_operativa_con_origen",
            ),
        ),
    ]
