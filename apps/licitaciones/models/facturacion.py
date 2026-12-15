from django.conf import settings
from django.db import models
from .cumplimiento import EvidenciaContractual


class SolicitudFacturacionLicitacion(models.Model):
    expediente = models.OneToOneField('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='solicitud_facturacion')
    contrato = models.ForeignKey('licitaciones.ContratoLicitacion', on_delete=models.PROTECT, related_name='solicitudes_facturacion')
    prefactura = models.OneToOneField('finanzas.Prefactura', on_delete=models.PROTECT, null=True, blank=True, related_name='solicitud_licitacion')
    partidas = models.JSONField(default=list)
    subtotal = models.DecimalField(max_digits=18, decimal_places=2)
    impuesto = models.DecimalField(max_digits=18, decimal_places=2)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    rfc_receptor = models.CharField(max_length=13)
    fecha_limite = models.DateField()
    notas = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)


class FacturaExternaLicitacion(EvidenciaContractual):
    solicitud = models.OneToOneField(SolicitudFacturacionLicitacion, on_delete=models.PROTECT, related_name='factura')
    uuid_cfdi = models.UUIDField(unique=True)
    folio = models.CharField(max_length=180, blank=True)
    fecha = models.DateField()
    total = models.DecimalField(max_digits=18, decimal_places=2)
    version_prefactura = models.PositiveIntegerField()
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    @property
    def expediente(self): return self.solicitud.expediente


class CobroLicitacion(EvidenciaContractual):
    factura = models.ForeignKey(FacturaExternaLicitacion, on_delete=models.PROTECT, related_name='cobros')
    fecha = models.DateField()
    importe = models.DecimalField(max_digits=18, decimal_places=2)
    forma = models.CharField(max_length=20, choices=[('TRANSFERENCIA','Transferencia'),('CHEQUE','Cheque'),('EFECTIVO','Efectivo'),('OTRA','Otra')])
    referencia = models.CharField(max_length=180)
    notas = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(importe__gt=0), name='lic_cobro_positivo'), models.UniqueConstraint(fields=['factura','referencia'],name='lic_cobro_ref_unica')]
    @property
    def expediente(self): return self.factura.solicitud.expediente


class ComplementoCobroLicitacion(EvidenciaContractual):
    cobro = models.OneToOneField(CobroLicitacion,on_delete=models.PROTECT,related_name='complemento')
    factura = models.ForeignKey(FacturaExternaLicitacion,on_delete=models.PROTECT,related_name='complementos')
    uuid_cfdi = models.UUIDField()
    parcialidad = models.PositiveIntegerField()
    fecha = models.DateField()
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['factura','parcialidad'],name='lic_rep_parcialidad_unica')]
    @property
    def expediente(self):return self.factura.solicitud.expediente
