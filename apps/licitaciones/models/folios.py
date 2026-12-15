"""Contador institucional anual, independiente de la empresa participante."""
from django.db import models
from django.db.models import Q


class SerieFolioLicitacion(models.Model):
    ejercicio = models.PositiveIntegerField(unique=True)
    ultimo_consecutivo = models.PositiveBigIntegerField(default=0)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(ejercicio__gte=1, ejercicio__lte=9999),
                                   name="lic_serie_ejercicio_valido"),
        ]

    def __str__(self):
        return f"LIC-{self.ejercicio}: {self.ultimo_consecutivo}"
