import uuid
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    dependencies = [("almacen", "0041_precision_milesimas_inventario"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name="productoalmacen", name="control_longitudinal", field=models.BooleanField(default=False, editable=False)),
        migrations.AddConstraint(model_name="productoalmacen", constraint=models.CheckConstraint(condition=Q(control_longitudinal=False), name="alm_long_inactivo_rc2b")),
        migrations.AddField(model_name="movimientoinventarioalmacen", name="unidad_historica", field=models.CharField(max_length=80, blank=True, default="")),
        migrations.CreateModel(name="UnidadLongitudinalAlmacen", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ('codigo', models.UUIDField(default=uuid.uuid4, unique=True, editable=False)),
            ('existencia', models.ForeignKey("almacen.existenciaalmacen", on_delete=models.PROTECT, related_name='unidades_longitudinales')),
            ('presentacion', models.CharField(max_length=10, choices=[('BOBINA', 'Bobina'), ('TRAMO', 'Tramo suelto')])),
            ('estado_uso', models.CharField(max_length=15, choices=[('NUEVO', 'Nuevo'), ('USADO', 'Usado'), ('PEDACERIA', 'Pedacería')])),
            ('estado_operativo', models.CharField(max_length=15, choices=[('DISPONIBLE', 'Disponible'), ('RESERVADO', 'Reservado'), ('ENTREGADO', 'Entregado'), ('AGOTADO', 'Agotado'), ('CUARENTENA', 'Cuarentena')], default='DISPONIBLE')),
            ('metraje_inicial', models.DecimalField(max_digits=13, decimal_places=3)),
            ('metraje_actual', models.DecimalField(max_digits=13, decimal_places=3)),
            ('unidad_origen', models.ForeignKey('almacen.unidadlongitudinalalmacen', on_delete=models.PROTECT, null=True, blank=True, related_name='tramos_derivados')),
            ('observaciones', models.TextField(blank=True)),
            ('creado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='unidades_longitudinales_creadas')),
            ('creado_en', models.DateTimeField(auto_now_add=True)),
            ('actualizado_en', models.DateTimeField(auto_now=True)),
        ], options={"constraints": [models.CheckConstraint(condition=Q(metraje_inicial__gt=0, metraje_actual__gte=0, metraje_actual__lte=F('metraje_inicial')), name='alm_long_metrajes_validos'), models.CheckConstraint(condition=Q(presentacion='TRAMO', estado_uso='PEDACERIA') | Q(presentacion='BOBINA', estado_uso__in=['NUEVO', 'USADO']), name='alm_long_presentacion_uso'), models.CheckConstraint(condition=Q(estado_operativo='AGOTADO', metraje_actual=0) | Q(estado_operativo__in=['DISPONIBLE', 'RESERVADO', 'ENTREGADO', 'CUARENTENA'], metraje_actual__gt=0), name='alm_long_estado_metraje'), models.CheckConstraint(condition=~Q(estado_uso='NUEVO') | Q(metraje_actual=F('metraje_inicial')), name='alm_long_nueva_completa')]}),
        migrations.CreateModel(name="MovimientoLongitudinalAlmacen", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ('unidad', models.ForeignKey("almacen.unidadlongitudinalalmacen", on_delete=models.PROTECT, related_name='movimientos')),
            ('tipo', models.CharField(max_length=30, choices=[('ENTRADA', 'Entrada'), ('RESERVA', 'Reserva'), ('LIBERACION', 'Liberación'), ('ENTREGA', 'Entrega'), ('DEVOLUCION', 'Devolución'), ('TRASLADO', 'Traslado'), ('AJUSTE', 'Ajuste'), ('BAJA', 'Baja'), ('DERIVACION', 'Derivación')])),
            ('metraje_anterior', models.DecimalField(max_digits=13, decimal_places=3)),
            ('metraje_posterior', models.DecimalField(max_digits=13, decimal_places=3)),
            ('clave_idempotencia', models.UUIDField(unique=True, editable=False)),
            ('referencia', models.CharField(max_length=180, blank=True)),
            ('registrado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='movimientos_longitudinales_registrados')),
            ('creado_en', models.DateTimeField(auto_now_add=True)),
        ], options={"constraints": [models.CheckConstraint(condition=Q(metraje_anterior__gte=0, metraje_posterior__gte=0), name='alm_long_mov_no_negativo')]}),
        migrations.CreateModel(name="RegularizacionLongitudinalAlmacen", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ('producto', models.ForeignKey("almacen.productoalmacen", on_delete=models.PROTECT, related_name='regularizaciones_longitudinales')),
            ('unidad_anterior', models.CharField(max_length=80)),
            ('cantidad_anterior', models.DecimalField(max_digits=13, decimal_places=3)),
            ('metraje_verificado', models.DecimalField(max_digits=13, decimal_places=3)),
            ('detalle_medicion', models.JSONField(default=list)),
            ('justificacion', models.TextField()),
            ('registrado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='regularizaciones_longitudinales_registradas')),
            ('creado_en', models.DateTimeField(auto_now_add=True)),
        ], options={"constraints": [models.CheckConstraint(condition=Q(cantidad_anterior__gte=0, metraje_verificado__gte=0), name='alm_long_reg_no_negativa')]}),
    ]
