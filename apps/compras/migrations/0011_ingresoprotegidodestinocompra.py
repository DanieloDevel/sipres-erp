from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("almacen", "0038_personas_operativas_servicios"),
        ("compras", "0010_asignacion_destino_contenido_compra"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="IngresoProtegidoDestinoCompra",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("cantidad", models.DecimalField(decimal_places=2, max_digits=12)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                (
                    "asignacion",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="ingreso_protegido",
                        to="compras.asignaciondestinocontenidocompra",
                    ),
                ),
                (
                    "entrada_inventario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="destinos_servicio_protegidos",
                        to="almacen.entradainventariopaquete",
                    ),
                ),
                (
                    "registrada_por",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="ingresos_compra_protegidos_registrados",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "reserva",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="origen_compra_protegida",
                        to="almacen.reservamaterialalmacen",
                    ),
                ),
            ],
            options={"ordering": ["pk"]},
        ),
        migrations.AddConstraint(
            model_name="ingresoprotegidodestinocompra",
            constraint=models.CheckConstraint(
                condition=models.Q(("cantidad__gt", 0)),
                name="compras_ing_prot_cantidad_positiva",
            ),
        ),
    ]
