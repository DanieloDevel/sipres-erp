from django.db import models

# Create your models here.


class LimiteAutenticacion(models.Model):
    """Contador temporal compartido; no almacena nombres, IP ni credenciales."""
    clave = models.CharField(max_length=64, primary_key=True)
    intentos = models.PositiveIntegerField(default=0)
    vence = models.DateTimeField(db_index=True)
