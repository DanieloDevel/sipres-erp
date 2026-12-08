from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AutorizacionFacturacionPostoperativa(models.Model):
    """Decisiones posteriores a la ejecucion para una version comercial exacta.

    La existencia de este registro no sustituye las validaciones operativas. Los
    servicios vuelven a evaluar la evidencia al decidir y Finanzas la valida de
    nuevo antes de crear una prefactura vinculada.
    """

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"

    cotizacion = models.OneToOneField(
        "ventas.Cotizacion",
        on_delete=models.PROTECT,
        related_name="autorizacion_facturacion_postoperativa",
    )
    consecutivo_cadena = models.PositiveIntegerField(editable=False, db_index=True)
    estado_proyectos = models.CharField(
        max_length=16, choices=Estado.choices, default=Estado.PENDIENTE
    )
    revisada_por_proyectos = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cierres_postoperativos_revisados",
    )
    revisada_en_proyectos = models.DateTimeField(null=True, blank=True)
    observaciones_proyectos = models.TextField(blank=True, max_length=2000)
    evidencia_proyectos = models.JSONField(default=dict, blank=True, editable=False)
    # Acto nuevo y exclusivo de Direccion: no reutiliza los campos historicos
    # de revision postoperativa registrados anteriormente por Proyectos.
    estado_cierre_tecnico = models.CharField(
        max_length=16, choices=Estado.choices, default=Estado.PENDIENTE
    )
    confirmado_por_direccion = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name="cierres_tecnicos_confirmados_direccion",
    )
    confirmado_en_direccion = models.DateTimeField(null=True, blank=True)
    observaciones_cierre_tecnico = models.TextField(blank=True, max_length=2000)
    evidencia_cierre_tecnico = models.JSONField(default=dict, blank=True, editable=False)
    estado_direccion = models.CharField(
        max_length=16, choices=Estado.choices, default=Estado.PENDIENTE
    )
    autorizada_por_direccion = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cierres_postoperativos_autorizados",
    )
    autorizada_en_direccion = models.DateTimeField(null=True, blank=True)
    observaciones_direccion = models.TextField(blank=True, max_length=2000)
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-actualizada_en", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("consecutivo_cadena",),
                name="proy_postop_cadena_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=("estado_proyectos", "estado_direccion", "-actualizada_en"),
                name="proy_postop_estados_idx",
            ),
        ]
        verbose_name = "Autorizacion de facturacion postoperativa"
        verbose_name_plural = "Autorizaciones de facturacion postoperativa"

    def __str__(self):
        return f"Cierre postoperativo {self.cotizacion.folio_presentacion}"

    @property
    def autorizada_para_prefactura(self):
        return (
            self.estado_cierre_tecnico == self.Estado.APROBADA
            and self.estado_direccion == self.Estado.APROBADA
        )

    def clean(self):
        super().clean()
        if self.cotizacion_id:
            if not self.cotizacion.consecutivo:
                raise ValidationError(
                    {"cotizacion": "La cotizacion requiere una cadena comercial estable."}
                )
            self.consecutivo_cadena = self.cotizacion.consecutivo
        # Las decisiones antiguas de Direccion pudieron registrarse antes de
        # existir el cierre tecnico. No se alteran ni se reinterpretan aqui.
        # Las decisiones nuevas se validan transaccionalmente en el servicio.

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

