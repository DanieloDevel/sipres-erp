from decimal import Decimal
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q
from django.core.validators import MinValueValidator


class Migration(migrations.Migration):
    dependencies = [('licitaciones','0006_eventos'), ('ventas','0037_permiso_gestion_site_surveys'), ('compras','0015_ordenes_desde_adjudicacion'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name='PartidaLicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('expediente', models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='partidas_mercado')),
                ('numero', models.CharField(max_length=40)),
                ('producto', models.ForeignKey('ventas.ProductoCotizable', on_delete=models.PROTECT, null=True, blank=True, related_name='partidas_licitacion')),
                ('descripcion', models.TextField()),
                ('unidad', models.CharField(max_length=30)),
                ('cantidad', models.DecimalField(max_digits=14, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])),
                ('creado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='partidas_licitacion_creadas')),
                ('actualizado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='partidas_licitacion_actualizadas')),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ('pk',),
                'constraints': [models.UniqueConstraint(fields=('expediente', 'numero'), name='lic_partida_numero_unico'), models.CheckConstraint(condition=Q(cantidad__gt=0), name='lic_partida_cant_positiva')],
            },
        ),
        migrations.CreateModel(
            name='CotizacionMercadoLicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('expediente', models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='cotizaciones_mercado')),
                ('proveedor', models.ForeignKey('compras.Proveedor', on_delete=models.PROTECT, null=True, blank=True, related_name='cotizaciones_licitacion')),
                ('nombre_proveedor', models.CharField(max_length=180)),
                ('referencia', models.CharField(max_length=120, blank=True)),
                ('fecha', models.DateField()),
                ('vigencia_hasta', models.DateField(null=True, blank=True)),
                ('moneda', models.CharField(max_length=3, choices=[('MXN', 'MXN'), ('USD', 'USD'), ('EUR', 'EUR')], default='MXN')),
                ('envio', models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal('0'))])),
                ('otros_costos', models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal('0'))])),
                ('entrega', models.CharField(max_length=180, blank=True)),
                ('condiciones', models.TextField(blank=True)),
                ('enlace', models.URLField(max_length=1000, blank=True)),
                ('evidencia', models.ForeignKey('licitaciones.VersionDocumentoLicitacion', on_delete=models.PROTECT, null=True, blank=True, related_name='cotizaciones_mercado')),
                ('activa', models.BooleanField(default=True)),
                ('creado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cotizaciones_licitacion_creadas')),
                ('actualizado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cotizaciones_licitacion_actualizadas')),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ('-pk',),
                'constraints': [models.CheckConstraint(condition=Q(envio__gte=0, otros_costos__gte=0), name='lic_mercado_extras_no_neg'), models.CheckConstraint(condition=Q(vigencia_hasta__isnull=True) | Q(vigencia_hasta__gte=models.F('fecha')), name='lic_mercado_vigencia')],
            },
        ),
        migrations.CreateModel(
            name='OfertaPartidaLicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('partida', models.ForeignKey('licitaciones.partidalicitacion', on_delete=models.PROTECT, related_name='ofertas')),
                ('cotizacion', models.ForeignKey('licitaciones.cotizacionmercadolicitacion', on_delete=models.PROTECT, related_name='ofertas')),
                ('precio_unitario', models.DecimalField(max_digits=16, decimal_places=4, validators=[MinValueValidator(Decimal('0'))])),
                ('observaciones', models.CharField(max_length=250, blank=True)),
                ('seleccionada', models.BooleanField(default=False)),
                ('creado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ofertas_licitacion_creadas')),
                ('actualizado_por', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ofertas_licitacion_actualizadas')),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ('pk',),
                'constraints': [models.UniqueConstraint(fields=('partida', 'cotizacion'), name='lic_oferta_part_cot_unica'), models.CheckConstraint(condition=Q(precio_unitario__gte=0), name='lic_oferta_precio_no_neg')],
            },
        ),
    ]
