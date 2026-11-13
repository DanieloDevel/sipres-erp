import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


RFC_FISICA_RE = re.compile(r"^[A-ZÑ&]{4}\d{6}[A-Z0-9]{3}$")
RFC_MORAL_RE = re.compile(r"^[A-ZÑ&]{3}\d{6}[A-Z0-9]{3}$")


def normalizar_rfc(valor):
    return re.sub(r"\s+", "", str(valor or "")).upper()


def normalizar_texto_fiscal(valor):
    return " ".join(str(valor or "").split()).strip()


class EmisorFiscal(models.Model):
    class TipoPersona(models.TextChoices):
        FISICA = "FISICA", "Persona física"
        MORAL = "MORAL", "Persona moral"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    empresa = models.ForeignKey(
        "direccion.Empresa", on_delete=models.PROTECT,
        related_name="emisores_fiscales", blank=True, null=True,
        help_text="Relación organizacional opcional; no sustituye la identidad fiscal.",
    )
    rfc = models.CharField(max_length=13, unique=True)
    alias = models.CharField(
        max_length=120,
        help_text="Nombre breve para identificar al emisor dentro de SiPREs.",
    )
    tipo_persona = models.CharField(max_length=10, choices=TipoPersona.choices)
    activo = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="emisores_fiscales_creados",
    )
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="emisores_fiscales_actualizados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("orden", "alias", "rfc")
        indexes = [
            models.Index(fields=("activo", "orden"), name="fin_emisor_act_orden_idx"),
        ]
        verbose_name = "Emisor fiscal"
        verbose_name_plural = "Emisores fiscales"

    def __str__(self):
        return f"{self.alias} · {self.rfc}"

    def clean(self):
        super().clean()
        self.rfc = normalizar_rfc(self.rfc)
        self.alias = normalizar_texto_fiscal(self.alias)
        patron = (
            RFC_FISICA_RE if self.tipo_persona == self.TipoPersona.FISICA
            else RFC_MORAL_RE if self.tipo_persona == self.TipoPersona.MORAL
            else None
        )
        if patron is None or not patron.fullmatch(self.rfc):
            raise ValidationError({
                "rfc": "El RFC no corresponde al tipo de persona seleccionado."
            })
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values("rfc").first()
            if anterior and anterior["rfc"] != self.rfc and self.configuraciones.exists():
                raise ValidationError({
                    "rfc": "El RFC no puede cambiar después de crear una configuración fiscal."
                })

    def save(self, *args, **kwargs):
        self.rfc = normalizar_rfc(self.rfc)
        self.alias = normalizar_texto_fiscal(self.alias)
        self.full_clean()
        return super().save(*args, **kwargs)


class ConfiguracionFiscalEmisor(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        VIGENTE = "VIGENTE", "Vigente"
        RETIRADA = "RETIRADA", "Retirada"

    SLOT_VIGENTE = "VIGENTE"

    emisor = models.ForeignKey(
        EmisorFiscal, on_delete=models.PROTECT, related_name="configuraciones",
    )
    version = models.PositiveIntegerField()
    estado = models.CharField(
        max_length=12, choices=Estado.choices, default=Estado.BORRADOR,
    )
    vigencia_slot = models.CharField(
        max_length=12, null=True, blank=True, editable=False,
        help_text="Candado técnico para garantizar una sola versión vigente por emisor.",
    )
    razon_social = models.CharField(max_length=254)
    regimen_fiscal = models.CharField(
        max_length=3, help_text="Clave SAT de tres dígitos, validada documentalmente.",
    )
    codigo_postal_expedicion = models.CharField(max_length=5)
    observaciones = models.TextField(blank=True, max_length=2000)
    vigente_desde = models.DateTimeField(null=True, blank=True, editable=False)
    vigente_hasta = models.DateTimeField(null=True, blank=True, editable=False)
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="configuraciones_fiscales_creadas",
    )
    actualizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="configuraciones_fiscales_actualizadas",
    )
    activada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="configuraciones_fiscales_activadas",
    )
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)
    activada_en = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ("emisor", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("emisor", "version"), name="fin_config_emisor_version_uniq",
            ),
            # MariaDB permite múltiples NULL en un índice UNIQUE; solamente la
            # configuración VIGENTE ocupa el slot constante.
            models.UniqueConstraint(
                fields=("emisor", "vigencia_slot"), name="fin_config_emisor_vigente_uniq",
            ),
            models.CheckConstraint(
                condition=Q(version__gt=0), name="fin_config_version_gt_0",
            ),
            models.CheckConstraint(
                condition=(
                    Q(estado="VIGENTE", vigencia_slot="VIGENTE")
                    | ((Q(estado="BORRADOR") | Q(estado="RETIRADA"))
                       & Q(vigencia_slot__isnull=True))
                ),
                name="fin_config_slot_estado_ck",
            ),
        ]
        indexes = [
            models.Index(fields=("emisor", "estado"), name="fin_config_emisor_est_idx"),
        ]
        verbose_name = "Configuración fiscal de emisor"
        verbose_name_plural = "Configuraciones fiscales de emisores"

    def __str__(self):
        return f"{self.emisor.alias} · v{self.version} · {self.get_estado_display()}"

    def clean(self):
        super().clean()
        self.razon_social = normalizar_texto_fiscal(self.razon_social)
        self.regimen_fiscal = str(self.regimen_fiscal or "").strip()
        self.codigo_postal_expedicion = str(self.codigo_postal_expedicion or "").strip()
        self.observaciones = str(self.observaciones or "").strip()
        if not re.fullmatch(r"\d{3}", self.regimen_fiscal):
            raise ValidationError({
                "regimen_fiscal": "Captura una clave SAT de tres dígitos."
            })
        if not re.fullmatch(r"\d{5}", self.codigo_postal_expedicion):
            raise ValidationError({
                "codigo_postal_expedicion": "Captura un código postal de cinco dígitos."
            })
        if self.vigente_desde and self.vigente_hasta and self.vigente_hasta < self.vigente_desde:
            raise ValidationError({
                "vigente_hasta": "El fin de vigencia no puede preceder al inicio."
            })

    def save(self, *args, **kwargs):
        anterior = None
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values("estado").first()
        if anterior and anterior["estado"] != self.Estado.BORRADOR:
            retiro_controlado = (
                anterior["estado"] == self.Estado.VIGENTE
                and self.estado == self.Estado.RETIRADA
                and getattr(self, "_permitir_retiro_controlado", False)
            )
            if not retiro_controlado:
                raise ValidationError("Una configuración activada es inmutable.")
        if anterior and anterior["estado"] == self.Estado.BORRADOR and self.estado != self.Estado.BORRADOR:
            activacion_controlada = (
                self.estado == self.Estado.VIGENTE
                and getattr(self, "_permitir_activacion_controlada", False)
            )
            if not activacion_controlada:
                raise ValidationError("La activación debe realizarse mediante el servicio fiscal.")
        self.vigencia_slot = self.SLOT_VIGENTE if self.estado == self.Estado.VIGENTE else None
        self.full_clean()
        return super().save(*args, **kwargs)


class HistorialConfiguracionFiscalEmisor(models.Model):
    class Accion(models.TextChoices):
        CREADA = "CREADA", "Creada"
        EDITADA = "EDITADA", "Editada"
        ACTIVADA = "ACTIVADA", "Activada"
        RETIRADA = "RETIRADA", "Retirada"

    configuracion = models.ForeignKey(
        ConfiguracionFiscalEmisor, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=12, choices=Accion.choices)
    estado_anterior = models.CharField(max_length=12, blank=True)
    estado_nuevo = models.CharField(max_length=12)
    snapshot = models.JSONField(default=dict)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="historial_configuracion_fiscal",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-creado_en", "-pk")
        indexes = [
            models.Index(
                fields=("configuracion", "-creado_en"), name="fin_hist_config_fecha_idx",
            )
        ]
        verbose_name = "Historial de configuración fiscal"
        verbose_name_plural = "Historial de configuraciones fiscales"

    def save(self, *args, **kwargs):
        if self.pk or not kwargs.get("force_insert", False):
            raise ValidationError("El historial fiscal es inmutable y solo admite inserciones.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("El historial fiscal no puede eliminarse.")
