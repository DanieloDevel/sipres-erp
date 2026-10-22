from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class EventoCalendarioPersonal(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="eventos_calendario_personal",
    )
    titulo = models.CharField(max_length=160)
    descripcion = models.TextField(blank=True)
    inicio = models.DateTimeField()
    fin = models.DateTimeField(blank=True, null=True)
    todo_el_dia = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("inicio", "pk")
        indexes = [models.Index(fields=("usuario", "inicio"), name="mi_ev_usuario_inicio_idx")]

    def clean(self):
        if self.fin and self.fin < self.inicio:
            raise ValidationError({"fin": "La fecha final no puede ser anterior al inicio."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.titulo
