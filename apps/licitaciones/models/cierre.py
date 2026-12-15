from django.conf import settings
from django.db import models


class CierreLicitacion(models.Model):
    expediente = models.OneToOneField('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='cierre_contractual')
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    registrado_en = models.DateTimeField(auto_now_add=True)
    version_expediente = models.PositiveIntegerField()
    observaciones = models.TextField()
    snapshot = models.JSONField(default=dict)
