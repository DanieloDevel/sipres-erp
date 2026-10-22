import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0031_participacion_servicio_personal"),
        ("ventas", "0031_cotizaciondetalle_sin_costo_adicional"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(model_name="cotizacion", name="tipo_cotizacion", field=models.CharField(choices=[("NORMAL", "Normal"), ("ADICIONAL", "Adicional posterior al servicio")], default="NORMAL", max_length=20)),
        migrations.AddField(model_name="cotizacion", name="cotizacion_original", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cotizaciones_adicionales", to="ventas.cotizacion")),
        migrations.CreateModel(
            name="ConceptoAdicionalServicio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tipo", models.CharField(choices=[("MATERIAL_EXTRA", "Material extra consumido"), ("COMPRA_EXTERNA", "Compra externa utilizada"), ("SERVICIO", "Servicio adicional")], max_length=25)),
                ("descripcion", models.CharField(max_length=255)), ("cantidad", models.DecimalField(decimal_places=2, max_digits=12)), ("unidad", models.CharField(max_length=50)),
                ("costo_unitario_referencia", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ("estado_proyectos", models.CharField(choices=[("PENDIENTE", "Pendiente de revisión"), ("ENVIAR_VENTAS", "Enviar a Ventas"), ("NO_FACTURABLE", "No facturable")], default="PENDIENTE", max_length=20)),
                ("justificacion_proyectos", models.TextField(blank=True)), ("revisado_en", models.DateTimeField(blank=True, null=True)), ("creado_en", models.DateTimeField(auto_now_add=True)), ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("compra_externa", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="concepto_adicional_comercial", to="almacen.compraexternaservicio")),
                ("cotizacion_original", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="conceptos_adicionales_origen", to="ventas.cotizacion")),
                ("detalle_vale", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="concepto_adicional_comercial", to="almacen.valesalidaalmacendetalle")),
                ("expediente", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="conceptos_adicionales", to="ventas.expedienteservicio")),
                ("preparacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="conceptos_adicionales_comerciales", to="almacen.preparacionservicioalmacen")),
                ("producto_almacen", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="conceptos_adicionales_comerciales", to="almacen.productoalmacen")),
                ("responsable_reporte", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="adicionales_servicio_reportados", to=settings.AUTH_USER_MODEL)),
                ("revisado_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="adicionales_servicio_revisados", to=settings.AUTH_USER_MODEL)),
            ], options={"ordering": ["creado_en", "pk"]},
        ),
        migrations.CreateModel(
            name="ImportacionAdicionalCotizacion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")), ("cantidad", models.DecimalField(decimal_places=2, max_digits=12)),
                ("estado", models.CharField(choices=[("INCORPORADA", "Incorporada"), ("CANCELADA", "Cancelada")], default="INCORPORADA", max_length=15)), ("importada_en", models.DateTimeField(auto_now_add=True)),
                ("concepto", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="importaciones", to="ventas.conceptoadicionalservicio")),
                ("cotizacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="importaciones_adicionales", to="ventas.cotizacion")),
                ("detalle", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="importaciones_adicionales", to="ventas.cotizaciondetalle")),
                ("importada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="adicionales_importados", to=settings.AUTH_USER_MODEL)),
            ], options={"ordering": ["importada_en", "pk"]},
        ),
        migrations.AddConstraint(model_name="conceptoadicionalservicio", constraint=models.CheckConstraint(condition=models.Q(("cantidad__gt", 0)), name="ventas_adicional_cantidad_gt_0")),
        migrations.AddConstraint(model_name="conceptoadicionalservicio", constraint=models.CheckConstraint(condition=models.Q(models.Q(("compra_externa__isnull", True), ("detalle_vale__isnull", True), ("tipo", "SERVICIO")), models.Q(("compra_externa__isnull", True), ("detalle_vale__isnull", False), ("tipo", "MATERIAL_EXTRA")), models.Q(("compra_externa__isnull", False), ("detalle_vale__isnull", True), ("tipo", "COMPRA_EXTERNA")), _connector="OR"), name="ventas_adicional_fuente_coherente")),
        migrations.AddConstraint(model_name="importacionadicionalcotizacion", constraint=models.CheckConstraint(condition=models.Q(("cantidad__gt", 0)), name="ventas_importacion_adicional_gt_0")),
    ]
