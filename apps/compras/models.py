import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class SolicitudCompra(models.Model):
    class Origen(models.TextChoices):
        SERVICIO = "SERVICIO", "Material para servicio"
        REABASTECIMIENTO = "REABASTECIMIENTO", "Reabastecimiento"

    class Estado(models.TextChoices):
        RECIBIDA = "RECIBIDA", "Recibida por Compras"
        REVISION_PARCIAL = "REVISION_PARCIAL", "Revisión parcial"
        REVISADA = "REVISADA", "Revisada"
        NO_PROCEDE = "NO_PROCEDE", "No procede"
        CANCELADA = "CANCELADA", "Cancelada"

    class Prioridad(models.TextChoices):
        NORMAL = "NORMAL", "Normal"
        ALTA = "ALTA", "Alta"
        URGENTE = "URGENTE", "Urgente"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, blank=True, null=True, editable=False)
    folio = models.CharField(max_length=32, unique=True, editable=False)
    origen = models.CharField(max_length=24, choices=Origen.choices)
    estado = models.CharField(max_length=24, choices=Estado.choices, default=Estado.RECIBIDA)
    prioridad = models.CharField(max_length=16, choices=Prioridad.choices, default=Prioridad.NORMAL)
    requisicion_origen = models.OneToOneField(
        "ventas.RequisicionMaterialVenta", on_delete=models.PROTECT,
        related_name="solicitud_compra", blank=True, null=True,
    )
    almacen_solicitante = models.ForeignKey(
        "almacen.AlmacenFisico", on_delete=models.PROTECT,
        related_name="solicitudes_compra_reabastecimiento", blank=True, null=True,
    )
    motivo = models.TextField()
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="solicitudes_compra_creadas",
    )
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]
        indexes = [
            models.Index(fields=["origen", "estado"], name="compras_sol_orig_est_idx"),
            models.Index(fields=["creado_en"], name="compras_sol_fecha_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(origen="SERVICIO", requisicion_origen__isnull=False, almacen_solicitante__isnull=True)
                    | Q(origen="REABASTECIMIENTO", requisicion_origen__isnull=True, almacen_solicitante__isnull=False)
                ), name="compras_sol_origen_coherente",
            ),
        ]

    def clean(self):
        super().clean()
        if self.origen == self.Origen.SERVICIO:
            if not self.requisicion_origen_id or self.almacen_solicitante_id:
                raise ValidationError("Una solicitud de servicio requiere únicamente la requisición de origen.")
        elif self.origen == self.Origen.REABASTECIMIENTO:
            if not self.almacen_solicitante_id or self.requisicion_origen_id:
                raise ValidationError("Un reabastecimiento requiere únicamente el almacén solicitante.")

    def save(self, *args, **kwargs):
        if not self.folio:
            self.folio = f"SC-{self.uuid.hex[:12].upper()}"
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.folio


class PartidaSolicitudCompra(models.Model):
    class EstadoRevision(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de revisión"
        PROCEDE = "PROCEDE", "Procede"
        NO_PROCEDE = "NO_PROCEDE", "No procede"

    solicitud = models.ForeignKey(SolicitudCompra, on_delete=models.CASCADE, related_name="partidas")
    validacion_origen = models.OneToOneField(
        "almacen.ValidacionRequisicionAlmacen", on_delete=models.PROTECT,
        related_name="partida_solicitud_compra", blank=True, null=True,
    )
    producto = models.ForeignKey(
        "almacen.ProductoAlmacen", on_delete=models.PROTECT,
        related_name="partidas_solicitud_compra", blank=True, null=True,
    )
    unidad = models.ForeignKey(
        "almacen.UnidadMedidaAlmacen", on_delete=models.PROTECT,
        related_name="partidas_solicitud_compra", blank=True, null=True,
    )
    descripcion_snapshot = models.CharField(max_length=500)
    unidad_snapshot = models.CharField(max_length=80)
    cantidad_solicitada = models.DecimalField(max_digits=12, decimal_places=2)
    orden = models.PositiveIntegerField(default=1)
    existencia_disponible_snapshot = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True,
        help_text="Existencia disponible observada en el almacén al solicitar.",
    )
    producto_requiere_alta = models.BooleanField(default=False)
    observaciones = models.TextField(blank=True)
    estado_revision = models.CharField(
        max_length=20, choices=EstadoRevision.choices, default=EstadoRevision.PENDIENTE,
    )
    revision_observaciones = models.TextField(blank=True)
    revisada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="partidas_compra_revisadas",
    )
    fecha_revision = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["orden", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(cantidad_solicitada__gt=Decimal("0")), name="compras_partida_cantidad_gt_0"),
        ]

    def clean(self):
        super().clean()
        if self.solicitud_id and self.solicitud.origen == SolicitudCompra.Origen.SERVICIO and not self.validacion_origen_id:
            raise ValidationError("La partida de servicio requiere una validación de Almacén.")
        if self.validacion_origen_id and self.solicitud_id:
            if self.validacion_origen.requisicion_id != self.solicitud.requisicion_origen_id:
                raise ValidationError("La validación no pertenece a la requisición de la solicitud.")
        if not self.producto_id and not self.descripcion_snapshot.strip():
            raise ValidationError("Indica un producto o una descripción del material.")

    def __str__(self):
        return self.descripcion_snapshot


class DestinoSolicitudCompra(models.Model):
    class Tipo(models.TextChoices):
        SERVICIO = "SERVICIO", "Servicio"
        STOCK = "STOCK", "Stock"

    partida = models.ForeignKey(PartidaSolicitudCompra, on_delete=models.CASCADE, related_name="destinos")
    tipo = models.CharField(max_length=16, choices=Tipo.choices)
    detalle_requisicion = models.ForeignKey(
        "ventas.RequisicionMaterialVentaDetalle", on_delete=models.PROTECT,
        related_name="destinos_compra", blank=True, null=True,
    )
    almacen_destino = models.ForeignKey(
        "almacen.AlmacenFisico", on_delete=models.PROTECT,
        related_name="destinos_solicitud_compra", blank=True, null=True,
    )
    cantidad_asignada = models.DecimalField(max_digits=12, decimal_places=2)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(condition=Q(cantidad_asignada__gt=Decimal("0")), name="compras_destino_cantidad_gt_0"),
            models.CheckConstraint(
                condition=(
                    Q(tipo="SERVICIO", detalle_requisicion__isnull=False, almacen_destino__isnull=True)
                    | Q(tipo="STOCK", detalle_requisicion__isnull=True, almacen_destino__isnull=False)
                ), name="compras_destino_tipo_coherente",
            ),
            models.UniqueConstraint(fields=["partida", "detalle_requisicion"], name="compras_destino_servicio_unico"),
            models.UniqueConstraint(fields=["partida", "almacen_destino"], name="compras_destino_stock_unico"),
        ]

    def clean(self):
        super().clean()
        if self.tipo == self.Tipo.SERVICIO:
            if not self.detalle_requisicion_id or self.almacen_destino_id:
                raise ValidationError("El destino de servicio requiere únicamente una partida de requisición.")
        elif self.tipo == self.Tipo.STOCK:
            if not self.almacen_destino_id or self.detalle_requisicion_id:
                raise ValidationError("El destino de stock requiere únicamente un almacén.")
        if self.partida_id and self.cantidad_asignada > self.partida.cantidad_solicitada:
            raise ValidationError("La cantidad del destino no puede exceder la solicitada.")

    def __str__(self):
        return f"{self.partida} → {self.get_tipo_display()}"
