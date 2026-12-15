from django.conf import settings
from django.db import models


class VersionEconomicaLicitacion(models.Model):
    expediente = models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='versiones_economicas')
    version = models.PositiveIntegerField()
    parametros = models.JSONField(default=dict)
    snapshot = models.JSONField(default=dict)
    huella_mercado = models.CharField(max_length=64)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='versiones_economicas_licitacion')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-version',)
        constraints = [models.UniqueConstraint(fields=('expediente', 'version'), name='lic_econ_version_unica')]


class SolicitudEconomicaLicitacion(models.Model):
    expediente = models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='solicitudes_economicas')
    huella_mercado = models.CharField(max_length=64)
    snapshot = models.JSONField(default=dict)
    solicitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    solicitado_en = models.DateTimeField(auto_now_add=True)
    borrador = models.ForeignKey(VersionEconomicaLicitacion, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    liberada = models.ForeignKey(VersionEconomicaLicitacion, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    liberado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    liberado_en = models.DateTimeField(null=True, blank=True)
    invalidada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-pk',)
