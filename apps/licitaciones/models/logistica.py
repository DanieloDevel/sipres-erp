from django.conf import settings
from django.db import models

class LogisticaLicitacion(models.Model):
    adquisicion = models.OneToOneField('licitaciones.AdquisicionLicitacion', on_delete=models.PROTECT, related_name='logistica')
    activada_en = models.DateTimeField()
    activada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='logisticas_licitacion_activadas')
    estado_envio = models.CharField(max_length=20, choices=[('ESPERADO','Envío esperado'),('EN_TRANSITO','En tránsito')], default='ESPERADO')
    transportista = models.CharField(max_length=180, blank=True)
    guia = models.CharField(max_length=500, blank=True)
    entrega_estimada = models.DateField(null=True, blank=True)
    notas = models.TextField(blank=True)
    no_fisicas = models.JSONField(default=dict, blank=True)
    historial = models.JSONField(default=list, blank=True)
    version = models.PositiveIntegerField(default=1)

class RecepcionLicitacion(models.Model):
    logistica = models.ForeignKey(LogisticaLicitacion, on_delete=models.PROTECT, related_name='recepciones')
    ubicacion = models.ForeignKey('almacen.UbicacionAlmacen', on_delete=models.PROTECT, related_name='resguardos_licitacion', null=True, blank=True)  # LIC-UX-LIC-19: conservar ubicaciones históricas; no exigirlas en nuevas recepciones.
    cantidades = models.JSONField(default=dict)
    observaciones = models.TextField(blank=True)
    recibido_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='recepciones_licitacion_registradas')
    recibido_en = models.DateTimeField(auto_now_add=True)
    solicitado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='entregas_licitacion_solicitadas')
    solicitado_en = models.DateTimeField(null=True,blank=True)
    entregado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='entregas_licitacion_registradas')
    entregado_en = models.DateTimeField(null=True,blank=True)
    recibido_nombre = models.CharField(max_length=180,blank=True)
    notas_entrega = models.TextField(blank=True)
    class Meta:
        ordering = ('-pk',)

# LIC-UX-LIC-30: identificación de equipos reservados para el expediente.
from pathlib import Path
from uuid import uuid4


def ruta_foto_recepcion(instance, filename):
    exp = instance.recepcion.logistica.adquisicion.fallo.expediente
    return f'licitaciones/{exp.uuid}/recepciones/{uuid4().hex}{Path(filename).suffix.lower()}'


class SerieRecepcionLicitacion(models.Model):
    recepcion = models.ForeignKey(RecepcionLicitacion,on_delete=models.PROTECT,related_name='series_equipos')
    partida = models.CharField(max_length=64)
    serie = models.CharField(max_length=180)
    normalizada = models.CharField(max_length=180)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    entrega_contractual = models.ForeignKey('licitaciones.EntregaContractualLicitacion',on_delete=models.PROTECT,null=True,blank=True,related_name='series_equipos')
    class Meta:
        ordering = ('partida','serie','pk')
        constraints = [models.UniqueConstraint(fields=('recepcion','partida','normalizada'),name='lic30_serie_recepcion_unica')]


class FotoRecepcionLicitacion(models.Model):
    recepcion = models.ForeignKey(RecepcionLicitacion,on_delete=models.PROTECT,related_name='fotos_equipos')
    archivo = models.FileField(upload_to=ruta_foto_recepcion,max_length=255)
    nombre_original = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ('pk',)
        constraints = [models.UniqueConstraint(fields=('recepcion','sha256'),name='lic30_foto_recepcion_unica')]
