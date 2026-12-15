from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.db import models


def ruta_evidencia(instance, filename):
    return f'licitaciones/{instance.expediente.uuid}/seguimiento/{uuid4().hex}{Path(filename).suffix.lower()}'


class PresentacionLicitacion(models.Model):
    expediente = models.OneToOneField('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='presentacion_oficial')
    revision = models.OneToOneField('licitaciones.RevisionFinalLicitacion', on_delete=models.PROTECT, related_name='presentacion_oficial')
    fecha = models.DateTimeField()
    modalidad = models.CharField(max_length=100)
    referencia = models.CharField(max_length=255, blank=True)
    notas = models.TextField(blank=True)
    archivo = models.FileField(upload_to=ruta_evidencia, max_length=255)
    nombre_original = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='presentaciones_licitacion_registradas')
    registrado_en = models.DateTimeField(auto_now_add=True)


class FalloLicitacion(models.Model):
    expediente = models.OneToOneField('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='fallo_oficial')
    presentacion = models.OneToOneField(PresentacionLicitacion, on_delete=models.PROTECT, related_name='fallo')
    fecha = models.DateTimeField()
    alcance = models.CharField(max_length=12, choices=[('TOTAL','Procedimiento completo'),('PARTIDA','Por partida'),('LOTE','Por lote')])
    resultado = models.CharField(max_length=24, choices=[('ADJUDICADA_TOTAL','Adjudicación total'),('ADJUDICADA_PARCIAL','Adjudicación parcial'),('NO_ADJUDICADA','No adjudicada'),('DESIERTA','Desierta'),('CANCELADA','Cancelada')])
    partidas = models.JSONField(default=list)
    moneda = models.CharField(max_length=3)
    subtotal = models.DecimalField(max_digits=20, decimal_places=2)
    impuesto = models.DecimalField(max_digits=20, decimal_places=2)
    total = models.DecimalField(max_digits=20, decimal_places=2)
    notas = models.TextField(blank=True)
    archivo = models.FileField(upload_to=ruta_evidencia, max_length=255)
    nombre_original = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='fallos_licitacion_registrados')
    registrado_en = models.DateTimeField(auto_now_add=True)
