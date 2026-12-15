from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('licitaciones','0010_seguimiento'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name='AdquisicionLicitacion', fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fallo', models.ForeignKey('licitaciones.FalloLicitacion', on_delete=models.PROTECT, related_name='adquisiciones')),
                ('cotizacion', models.ForeignKey('licitaciones.CotizacionMercadoLicitacion', on_delete=models.PROTECT, related_name='adquisiciones')),
                ('proveedor_nombre', models.CharField(max_length=180)),
                ('moneda', models.CharField(max_length=3)),
                ('origen', models.JSONField(default=dict)),
                ('partidas', models.JSONField(default=list)),
                ('envio', models.DecimalField(max_digits=20, decimal_places=2, default=0)),
                ('otros_costos', models.DecimalField(max_digits=20, decimal_places=2, default=0)),
                ('subtotal', models.DecimalField(max_digits=20, decimal_places=2, default=0)),
                ('impuesto', models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)),
                ('total', models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)),
                ('referencia', models.CharField(max_length=120, blank=True)),
                ('fecha_cotizacion', models.DateField(null=True, blank=True)),
                ('entrega', models.CharField(max_length=180, blank=True)),
                ('condiciones', models.TextField(blank=True)),
                ('notas', models.TextField(blank=True)),
                ('evidencia', models.ForeignKey('licitaciones.VersionDocumentoLicitacion', on_delete=models.PROTECT, null=True, blank=True, related_name='adquisiciones_licitacion')),
                ('estado', models.CharField(max_length=24, choices=[('BORRADOR','Borrador'),('PENDIENTE_PAGO','Pendiente de autorización de pago')], default='BORRADOR')),
                ('version', models.PositiveIntegerField(default=1)),
                ('creado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='adquisiciones_licitacion_creadas')),
                ('actualizado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='adquisiciones_licitacion_actualizadas')),
                ('solicitado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='pagos_licitacion_solicitados')),
                ('solicitado_en', models.DateTimeField(null=True, blank=True)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
    ], options={'ordering': ('proveedor_nombre','pk'), 'constraints': [models.UniqueConstraint(fields=('fallo','cotizacion'), name='lic_adq_fallo_cot_unica')]})]
