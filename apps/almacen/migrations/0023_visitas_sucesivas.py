import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("almacen", "0022_renombrar_decision_proyectos"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="preparacionservicioalmacen",
            name="fecha_solicitud",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="preparacionservicioalmacen",
            name="numero_visita",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="preparacionservicioalmacen",
            name="solicitada_por",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="visitas_almacen_solicitadas",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="preparacionservicioalmacen",
            name="requisicion",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="preparaciones_almacen",
                to="ventas.requisicionmaterialventa",
            ),
        ),
        migrations.AlterField(
            model_name="preparacionserviciodetalle",
            name="detalle_requisicion",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="preparaciones_almacen",
                to="ventas.requisicionmaterialventadetalle",
            ),
        ),
        migrations.AddConstraint(
            model_name="preparacionservicioalmacen",
            constraint=models.UniqueConstraint(
                fields=("requisicion", "numero_visita"),
                name="almacen_preparacion_visita_unica",
            ),
        ),
    ]
