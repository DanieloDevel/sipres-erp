from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("compras", "0007_ordencompra_historialadquisicioncompra_and_more"),
        ("almacen", "0038_personas_operativas_servicios"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="RecepcionCompra",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("observaciones", models.TextField(blank=True)),
                ("creada_en", models.DateTimeField(auto_now_add=True)),
                ("envio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="recepciones_fisicas", to="compras.envioordencompra")),
                ("paquete", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="recepcion_compra", to="almacen.paquetealmacen")),
                ("registrada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="recepciones_compra_registradas", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-creada_en", "-pk"]},
        ),
        migrations.CreateModel(
            name="PartidaRecepcionCompra",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("cantidad_recibida", models.DecimalField(decimal_places=2, max_digits=12)),
                ("cantidad_aceptada", models.DecimalField(decimal_places=2, max_digits=12, default=0)),
                ("cantidad_rechazada", models.DecimalField(decimal_places=2, max_digits=12, default=0)),
                ("partida_envio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="recepciones_fisicas", to="compras.partidaenvioordencompra")),
                ("recepcion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="partidas", to="compras.recepcioncompra")),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=["recepcion", "partida_envio"], name="compras_rec_partida_unica"),
                models.CheckConstraint(condition=models.Q(cantidad_recibida__gt=0), name="compras_rec_cant_positiva"),
                models.CheckConstraint(condition=models.Q(cantidad_aceptada__gte=0), name="compras_rec_aceptada_positiva"),
                models.CheckConstraint(condition=models.Q(cantidad_rechazada__gte=0), name="compras_rec_rechazada_positiva"),
                models.CheckConstraint(condition=models.Q(cantidad_aceptada__lte=models.F("cantidad_recibida")), name="compras_rec_aceptada_limite"),
                models.CheckConstraint(condition=models.Q(cantidad_rechazada__lte=models.F("cantidad_recibida")), name="compras_rec_rechazada_limite"),

                models.CheckConstraint(
                    condition=models.Q(
                        cantidad_aceptada__lte=models.F("cantidad_recibida") - models.F("cantidad_rechazada")
                    ),
                    name="compras_rec_clasificacion_limite",
                ),
            ]},
        ),
    ]
