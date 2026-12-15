from django.conf import settings
from django.db import models


class AdquisicionLicitacion(models.Model):
    fallo = models.ForeignKey('licitaciones.FalloLicitacion', on_delete=models.PROTECT, related_name='adquisiciones')
    cotizacion = models.ForeignKey('licitaciones.CotizacionMercadoLicitacion', on_delete=models.PROTECT, related_name='adquisiciones')
    proveedor_nombre = models.CharField(max_length=180)
    moneda = models.CharField(max_length=3)
    origen = models.JSONField(default=dict)
    partidas = models.JSONField(default=list)
    envio = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    otros_costos = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    subtotal = models.DecimalField(max_digits=20, decimal_places=2, default=0)
    impuesto = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    referencia = models.CharField(max_length=120, blank=True)
    fecha_cotizacion = models.DateField(null=True, blank=True)
    entrega = models.CharField(max_length=180, blank=True)
    condiciones = models.TextField(blank=True)
    notas = models.TextField(blank=True)
    evidencia = models.ForeignKey('licitaciones.VersionDocumentoLicitacion', on_delete=models.PROTECT, null=True, blank=True, related_name='adquisiciones_licitacion')
    estado = models.CharField(max_length=24, choices=[('BORRADOR','Borrador'),('PENDIENTE_PAGO','Pendiente de autorización de pago'),('PAGO_AUTORIZADO','Pago autorizado'),('PAGO_PARCIAL','Transferencia parcial reportada'),('PAGO_REPORTADO','Transferencia completa reportada'),('SIN_PAGO','Autorizada sin importe a pagar')], default='BORRADOR')
    version = models.PositiveIntegerField(default=1)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='adquisiciones_licitacion_creadas')
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='adquisiciones_licitacion_actualizadas')
    solicitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='pagos_licitacion_solicitados')
    solicitado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('proveedor_nombre','pk')
        constraints = [models.UniqueConstraint(fields=('fallo','cotizacion'), name='lic_adq_fallo_cot_unica')]


from pathlib import Path
from uuid import uuid4


def ruta_comprobante_pago(instance, filename):
    return f'licitaciones/{instance.adquisicion.fallo.expediente.uuid}/pagos/{uuid4().hex}{Path(filename).suffix.lower()}'


class MovimientoPagoLicitacion(models.Model):
    adquisicion = models.ForeignKey(AdquisicionLicitacion, on_delete=models.PROTECT, related_name='movimientos_pago')
    accion = models.CharField(max_length=20, choices=[('AUTORIZAR','Autorización'),('DEVOLVER','Devolución'),('REPORTAR','Transferencia reportada')])
    version_solicitud = models.PositiveIntegerField()
    snapshot = models.JSONField(default=dict)
    motivo = models.TextField(blank=True)
    importe = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    fecha_pago = models.DateField(null=True, blank=True)
    referencia = models.CharField(max_length=180, blank=True)
    comprobante = models.FileField(upload_to=ruta_comprobante_pago, max_length=255, blank=True)
    nombre_original = models.CharField(max_length=255, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='movimientos_pago_licitacion')
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-pk',)
