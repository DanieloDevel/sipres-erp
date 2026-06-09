from django.db import models

class Empresa(models.Model):
    nombre_comercial = models.CharField(
        max_length=120,
        verbose_name='Nombre comercial'
    )

    razon_social = models.CharField(
        max_length=255,
        verbose_name='Razón social'
    )

    rfc = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name='RFC'
    )

    domicilio_fiscal = models.TextField(
        blank=True,
        null=True,
        verbose_name='Domicilio fiscal'
    )

    representante_legal = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name='Representante legal'
    )

    lugar_firma = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name='Lugar de firma'
    )

    activa = models.BooleanField(
        default=True,
        verbose_name='Activa'
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Empresa'
        verbose_name_plural = 'Empresas'
        ordering = ['nombre_comercial']

    def __str__(self):
        return self.nombre_comercial