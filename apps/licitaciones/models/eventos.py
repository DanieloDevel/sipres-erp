from django.conf import settings
from django.db import models
from django.db.models import Q


class EventoLicitacion(models.Model):
    class Tipo(models.TextChoices):
        JUNTA = 'JUNTA', 'Junta de aclaraciones'
        VISITA = 'VISITA', 'Visita al sitio'
        PRESENTACION = 'PRESENTACION', 'Presentación de propuestas'
        APERTURA = 'APERTURA', 'Apertura de propuestas'
        FALLO = 'FALLO', 'Fallo'
        FIRMA = 'FIRMA', 'Firma de contrato'
        OTRO = 'OTRO', 'Otro'

    class Estado(models.TextChoices):
        PROGRAMADO = 'PROGRAMADO', 'Programado'
        REALIZADO = 'REALIZADO', 'Realizado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    expediente = models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='eventos')
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    titulo = models.CharField(max_length=180, blank=True)
    fecha = models.DateTimeField()
    lugar = models.CharField(max_length=255, blank=True)
    enlace = models.URLField(max_length=1000, blank=True)
    notas = models.TextField(blank=True)
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.PROGRAMADO)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='eventos_licitacion_creados')
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='eventos_licitacion_actualizados')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('fecha', 'pk')
        indexes = [models.Index(fields=['fecha', 'estado'], name='lic_evento_fecha_estado')]
        constraints = [models.CheckConstraint(condition=Q(tipo__in=['JUNTA','VISITA','PRESENTACION','APERTURA','FALLO','FIRMA','OTRO']), name='lic_evento_tipo_valido'), models.CheckConstraint(condition=Q(estado__in=['PROGRAMADO','REALIZADO','CANCELADO']), name='lic_evento_estado_valido'), models.CheckConstraint(condition=~Q(tipo='OTRO') | ~Q(titulo=''), name='lic_evento_otro_titulo')]

    def __str__(self):
        return self.titulo or self.get_tipo_display()
