from django.conf import settings
from django.db import migrations, models

def activar_existentes(apps, schema_editor):
    Adq=apps.get_model('licitaciones','AdquisicionLicitacion')
    Log=apps.get_model('licitaciones','LogisticaLicitacion')
    Mov=apps.get_model('licitaciones','MovimientoPagoLicitacion')
    alias=schema_editor.connection.alias
    for a in Adq.objects.using(alias).filter(estado__in=['PAGO_PARCIAL','PAGO_REPORTADO','SIN_PAGO']).iterator():
        accion='AUTORIZAR' if a.estado=='SIN_PAGO' else 'REPORTAR'
        m=Mov.objects.using(alias).filter(adquisicion_id=a.pk,accion=accion).order_by('pk').first()
        if m:
            Log.objects.using(alias).get_or_create(adquisicion_id=a.pk, defaults={'activada_en':m.registrado_en,'activada_por_id':m.registrado_por_id})

class Migration(migrations.Migration):
    dependencies=[('licitaciones','0012_pagos_licitacion'),('almacen','0051_respaldo_longitudinal'),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name='LogisticaLicitacion',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('adquisicion',models.OneToOneField(on_delete=models.PROTECT,related_name='logistica',to='licitaciones.adquisicionlicitacion')),
            ('activada_en',models.DateTimeField()),
            ('activada_por',models.ForeignKey(on_delete=models.PROTECT,related_name='logisticas_licitacion_activadas',to=settings.AUTH_USER_MODEL)),
            ('estado_envio',models.CharField(max_length=20,choices=[('ESPERADO','Envío esperado'),('EN_TRANSITO','En tránsito')],default='ESPERADO')),
            ('transportista',models.CharField(max_length=180,blank=True)),
            ('guia',models.CharField(max_length=500,blank=True)),
            ('entrega_estimada',models.DateField(null=True,blank=True)),
            ('notas',models.TextField(blank=True)),
            ('no_fisicas',models.JSONField(default=dict,blank=True)),
            ('historial',models.JSONField(default=list,blank=True)),
            ('version',models.PositiveIntegerField(default=1)),
        ]),
        migrations.CreateModel(name='RecepcionLicitacion',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('logistica',models.ForeignKey(on_delete=models.PROTECT,related_name='recepciones',to='licitaciones.logisticalicitacion')),
            ('ubicacion',models.ForeignKey(on_delete=models.PROTECT,related_name='resguardos_licitacion',to='almacen.ubicacionalmacen')),
            ('cantidades',models.JSONField(default=dict)),
            ('observaciones',models.TextField(blank=True)),
            ('recibido_por',models.ForeignKey(on_delete=models.PROTECT,related_name='recepciones_licitacion_registradas',to=settings.AUTH_USER_MODEL)),
            ('recibido_en',models.DateTimeField(auto_now_add=True)),
            ('solicitado_por',models.ForeignKey(on_delete=models.PROTECT,null=True,blank=True,related_name='entregas_licitacion_solicitadas',to=settings.AUTH_USER_MODEL)),
            ('solicitado_en',models.DateTimeField(null=True,blank=True)),
            ('entregado_por',models.ForeignKey(on_delete=models.PROTECT,null=True,blank=True,related_name='entregas_licitacion_registradas',to=settings.AUTH_USER_MODEL)),
            ('entregado_en',models.DateTimeField(null=True,blank=True)),
            ('recibido_nombre',models.CharField(max_length=180,blank=True)),
            ('notas_entrega',models.TextField(blank=True)),
        ],options={'ordering':('-pk',)}),
        migrations.RunPython(activar_existentes,migrations.RunPython.noop),
    ]
