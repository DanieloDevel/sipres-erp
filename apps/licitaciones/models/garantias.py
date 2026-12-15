"""Garantías documentadas; independientes del cumplimiento y cierre del contrato."""
from django.conf import settings
from django.db import models
from .cumplimiento import EvidenciaContractual

TIPOS = [('FUNCIONAMIENTO','Funcionamiento / producto'),('CUMPLIMIENTO','Cumplimiento contractual'),('ANTICIPO','Anticipo'),('OTRA','Otra garantía')]

class GarantiaLicitacion(EvidenciaContractual):
    contrato = models.ForeignKey('licitaciones.ContratoLicitacion',on_delete=models.PROTECT,related_name='garantias_historicas')
    nombre = models.CharField(max_length=220)
    tipo = models.CharField(max_length=20,choices=TIPOS)
    partida = models.CharField(max_length=64,blank=True)
    series = models.ManyToManyField('licitaciones.SerieRecepcionLicitacion',blank=True,related_name='garantias')
    emisor = models.CharField(max_length=180,blank=True)
    inicio = models.DateField(null=True,blank=True)
    fin = models.DateField(null=True,blank=True)
    notas = models.TextField(blank=True)
    obligacion = models.ForeignKey('licitaciones.ObligacionContractualLicitacion',on_delete=models.PROTECT,null=True,blank=True,related_name='garantias_historicas')
    fuente = models.CharField(max_length=15,choices=[('ARCHIVO','Archivo nuevo'),('DOCUMENTO','Documento del expediente'),('CONTRATO','Contrato oficial'),('OBLIGACION','Evidencia de obligación')])
    sustituye = models.OneToOneField('self',on_delete=models.PROTECT,null=True,blank=True,related_name='sustituida_por')
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    @property
    def expediente(self): return self.contrato.expediente
    class Meta:
        ordering = ('fin','pk')
        constraints = [models.CheckConstraint(condition=models.Q(inicio__isnull=True)|models.Q(fin__isnull=True)|models.Q(fin__gte=models.F('inicio')),name='lic31_fechas_garantia')]
