from django.conf import settings
from django.db import models


class RevisionFinalLicitacion(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente de revisión'
        AUTORIZADA = 'AUTORIZADA', 'Autorizada para presentar'
        DEVUELTA = 'DEVUELTA', 'Devuelta a preparación'

    expediente = models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='revisiones_finales')
    economia = models.ForeignKey('licitaciones.VersionEconomicaLicitacion', on_delete=models.PROTECT, related_name='revisiones_finales')
    version = models.PositiveIntegerField()
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.PENDIENTE)
    snapshot = models.JSONField(default=dict)
    huella = models.CharField(max_length=64)
    solicitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='revisiones_licitacion_solicitadas')
    solicitado_en = models.DateTimeField(auto_now_add=True)
    resuelto_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='revisiones_licitacion_resueltas', null=True, blank=True)
    resuelto_en = models.DateTimeField(null=True, blank=True)
    motivo = models.TextField(blank=True)

    class Meta:
        ordering = ('-version',)
        constraints = [
            models.UniqueConstraint(fields=('expediente','version'), name='lic_rev_version_unica'),
            models.CheckConstraint(condition=models.Q(version__gte=1), name='lic_rev_version_positiva'),
            models.CheckConstraint(condition=(models.Q(estado='PENDIENTE', resuelto_por__isnull=True, resuelto_en__isnull=True, motivo='') | models.Q(estado__in=['AUTORIZADA','DEVUELTA'], resuelto_por__isnull=False, resuelto_en__isnull=False)), name='lic_rev_resolucion_coherente'),
        ]
