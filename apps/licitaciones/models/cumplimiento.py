from django.conf import settings
from django.db import models
from .seguimiento import ruta_evidencia


class EvidenciaContractual(models.Model):
    archivo = models.FileField(upload_to=ruta_evidencia,max_length=255,blank=True)
    nombre_original = models.CharField(max_length=255,blank=True)
    sha256 = models.CharField(max_length=64,blank=True)
    documento = models.ForeignKey('licitaciones.VersionDocumentoLicitacion',on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    class Meta:
        abstract=True


class ContratoLicitacion(EvidenciaContractual):
    expediente = models.OneToOneField('licitaciones.ExpedienteLicitacion',on_delete=models.PROTECT,related_name='contrato_licitacion')
    # LIC-UX-LIC-29: confirmación expresa, sin asumir que no hay obligaciones.
    obligaciones_revisadas_en = models.DateTimeField(null=True,blank=True)
    obligaciones_revisadas_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    numero = models.CharField(max_length=180)
    firma = models.DateField()
    fecha_limite = models.DateField()
    lugar = models.CharField(max_length=255,blank=True)
    notas = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)


class EntregaContractualLicitacion(EvidenciaContractual):
    contrato = models.ForeignKey(ContratoLicitacion,on_delete=models.PROTECT,related_name='entregas')
    fecha = models.DateField()
    referencia = models.CharField(max_length=180,blank=True)
    recibido_por = models.CharField(max_length=180)
    cantidades = models.JSONField(default=dict)
    notas = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    @property
    def expediente(self): return self.contrato.expediente


class ObligacionContractualLicitacion(EvidenciaContractual):
    contrato = models.ForeignKey(ContratoLicitacion,on_delete=models.PROTECT,related_name='obligaciones')
    nombre = models.CharField(max_length=220)
    fecha_limite = models.DateField()
    notas = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    cumplida_en = models.DateField(null=True,blank=True)
    cumplida_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='+')
    @property
    def expediente(self): return self.contrato.expediente
