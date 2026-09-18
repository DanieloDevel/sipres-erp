from django.conf import settings
from django.db import migrations, models
from django.utils import timezone
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0020_conclusionvisitaalmacen"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name="devolucionalmacendetalle", name="anulada", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="devolucionalmacendetalle", name="anulada_en", field=models.DateTimeField(blank=True, null=True)),
        migrations.AlterField(model_name="cuarentenaalmacen", name="estado", field=models.CharField(choices=[("PENDIENTE_REVISION", "Pendiente de revisión"), ("REINTEGRADA", "Reintegrada a inventario"), ("BAJA", "Baja definitiva"), ("REPARACION", "En reparación"), ("ANULADA", "Anulada por corrección")], default="PENDIENTE_REVISION", max_length=30)),
        migrations.CreateModel(
            name="CorreccionDevolucionAlmacen",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("estado", models.CharField(choices=[("SOLICITADA", "Pendiente de autorización"), ("AUTORIZADA", "Autorizada y aplicada"), ("RECHAZADA", "Rechazada")], default="SOLICITADA", max_length=20)),
                ("motivo", models.TextField()),
                ("resolucion", models.TextField(blank=True, null=True)),
                ("fecha_solicitud", models.DateTimeField(default=timezone.now)),
                ("fecha_resolucion", models.DateTimeField(blank=True, null=True)),
                ("autorizada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="correcciones_devolucion_autorizadas", to=settings.AUTH_USER_MODEL)),
                ("detalle_devolucion", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="correccion", to="almacen.devolucionalmacendetalle")),
                ("incidencia_perdida", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="correccion_captura", to="almacen.incidenciadevolucionalmacen")),
                ("solicitada_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="correcciones_devolucion_solicitadas", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "Corrección de devolución", "verbose_name_plural": "Correcciones de devoluciones", "ordering": ["-fecha_solicitud", "-pk"]},
        ),
        migrations.AddConstraint(model_name="correcciondevolucionalmacen", constraint=models.CheckConstraint(condition=models.Q(models.Q(("detalle_devolucion__isnull", False), ("incidencia_perdida__isnull", True)), models.Q(("detalle_devolucion__isnull", True), ("incidencia_perdida__isnull", False)), _connector="OR"), name="almacen_correccion_devolucion_un_origen")),
    ]
