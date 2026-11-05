from django.db.models import F
import uuid as uuid_lib
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.validadores_archivos import validar_archivo_privado


def validar_documento_cotizacion_proveedor(archivo):
    return validar_archivo_privado(archivo, permitir_pdf=True)


CENTAVO = Decimal("0.01")


def redondear_moneda(valor):
    return Decimal(valor).quantize(CENTAVO, rounding=ROUND_HALF_UP)


class SolicitudCompra(models.Model):
    class FlujoComercial(models.TextChoices):
        ALCANCE_V1 = "ALCANCE_V1", "Validación previa de alcance"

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

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, blank=True, null=True, editable=False)
    folio = models.CharField(max_length=32, unique=True, editable=False)
    origen = models.CharField(max_length=24, choices=Origen.choices)
    estado = models.CharField(max_length=24, choices=Estado.choices, default=Estado.RECIBIDA)
    prioridad = models.CharField(max_length=16, choices=Prioridad.choices, default=Prioridad.NORMAL)
    flujo_comercial_version = models.CharField(
        max_length=24, choices=FlujoComercial.choices, blank=True, null=True,
        help_text="Vacío identifica expedientes históricos anteriores a la validación previa de alcance.",
    )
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


class ValidacionAlcanceCompra(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de Dirección"
        AUTORIZADA = "AUTORIZADA", "Alcance autorizado"
        DEVUELTA = "DEVUELTA", "Devuelta para aclaración"
        SUSTITUIDA = "SUSTITUIDA", "Sustituida por una nueva versión"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    folio = models.CharField(max_length=36, unique=True, editable=False)
    solicitud = models.ForeignKey(
        SolicitudCompra, on_delete=models.PROTECT, related_name="validaciones_alcance",
    )
    version = models.PositiveIntegerField()
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)
    justificacion_revision = models.TextField()
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="validaciones_alcance_solicitadas",
    )
    solicitada_en = models.DateTimeField(auto_now_add=True)
    decidida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="validaciones_alcance_decididas",
    )
    decidida_en = models.DateTimeField(blank=True, null=True)
    clave_decision_idempotencia = models.UUIDField(
        unique=True, blank=True, null=True, editable=False,
    )
    decision_observaciones = models.TextField(blank=True)
    sustituye_a = models.ForeignKey(
        "self", on_delete=models.PROTECT, blank=True, null=True,
        related_name="versiones_sustitutas",
    )
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-solicitada_en", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["solicitud", "version"], name="compras_alcance_version_unica",
            ),
        ]

    def clean(self):
        super().clean()
        if self.version < 1:
            raise ValidationError({"version": "La versión debe ser mayor que cero."})
        if self.sustituye_a_id and self.sustituye_a.solicitud_id != self.solicitud_id:
            raise ValidationError({"sustituye_a": "La versión anterior pertenece a otra solicitud."})

    def save(self, *args, **kwargs):
        if not self.folio:
            self.folio = f"VA-{self.uuid.hex[:12].upper()}"
        self.full_clean()
        return super().save(*args, **kwargs)


class DecisionAlcancePartidaCompra(models.Model):
    class Resolucion(models.TextChoices):
        AUTORIZAR_TOTAL = "AUTORIZAR_TOTAL", "Autorizar cantidad completa"
        AUTORIZAR_PARCIAL = "AUTORIZAR_PARCIAL", "Autorizar cantidad parcial"
        EXCLUIR = "EXCLUIR", "Excluir de esta compra"

    class TratamientoExclusion(models.TextChoices):
        NO_ADQUIRIR = "NO_ADQUIRIR_EN_ESTA_SOLICITUD", "No adquirir en esta solicitud"
        DIFERIR = "DIFERIR_A_NUEVA_SOLICITUD", "Diferir a una nueva solicitud"

    validacion = models.ForeignKey(
        ValidacionAlcanceCompra, on_delete=models.PROTECT, related_name="decisiones",
    )
    partida = models.ForeignKey(
        PartidaSolicitudCompra, on_delete=models.PROTECT,
        related_name="decisiones_alcance",
    )
    resolucion = models.CharField(max_length=24, choices=Resolucion.choices)
    cantidad_solicitada_snapshot = models.DecimalField(max_digits=12, decimal_places=2)
    cantidad_autorizada = models.DecimalField(max_digits=12, decimal_places=2)
    cantidad_excluida = models.DecimalField(max_digits=12, decimal_places=2)
    tratamiento_exclusion = models.CharField(
        max_length=40, choices=TratamientoExclusion.choices, blank=True,
    )
    justificacion = models.TextField(blank=True)
    decidida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="decisiones_alcance_partida",
    )
    decidida_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["partida__orden", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["validacion", "partida"], name="compras_alcance_partida_unica",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_solicitada_snapshot__gt=0),
                name="compras_alcance_solicitada_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_autorizada__gte=0),
                name="compras_alcance_autorizada_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_excluida__gte=0),
                name="compras_alcance_excluida_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(
                    cantidad_solicitada_snapshot=F("cantidad_autorizada") + F("cantidad_excluida")
                ),
                name="compras_alcance_cantidades_concilian",
            ),
        ]

    def clean(self):
        super().clean()
        if self.validacion_id and self.partida_id:
            if self.partida.solicitud_id != self.validacion.solicitud_id:
                raise ValidationError("La partida no pertenece a la solicitud validada.")
            if self.cantidad_solicitada_snapshot != self.partida.cantidad_solicitada:
                raise ValidationError("La cantidad original no coincide con la partida de la solicitud.")
        if self.cantidad_autorizada < 0 or self.cantidad_excluida < 0:
            raise ValidationError("Las cantidades no pueden ser negativas.")
        if self.cantidad_autorizada + self.cantidad_excluida != self.cantidad_solicitada_snapshot:
            raise ValidationError("La cantidad autorizada y excluida deben conciliar con la solicitada.")
        if self.resolucion == self.Resolucion.AUTORIZAR_TOTAL:
            if self.cantidad_excluida != 0 or self.cantidad_autorizada != self.cantidad_solicitada_snapshot:
                raise ValidationError("La autorización total debe conservar toda la cantidad solicitada.")
            if self.tratamiento_exclusion:
                raise ValidationError("Una autorización total no requiere tratamiento de exclusión.")
        elif self.resolucion == self.Resolucion.AUTORIZAR_PARCIAL:
            if not (0 < self.cantidad_autorizada < self.cantidad_solicitada_snapshot):
                raise ValidationError("La autorización parcial debe ser mayor que cero y menor que la solicitada.")
        elif self.resolucion == self.Resolucion.EXCLUIR and self.cantidad_autorizada != 0:
            raise ValidationError("Una partida excluida debe tener cantidad autorizada igual a cero.")
        if self.cantidad_excluida:
            if not self.tratamiento_exclusion:
                raise ValidationError({"tratamiento_exclusion": "Indica el tratamiento de la cantidad excluida."})
            if not (self.justificacion or "").strip():
                raise ValidationError({"justificacion": "Justifica la reducción o exclusión."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class HistorialValidacionAlcanceCompra(models.Model):
    class Accion(models.TextChoices):
        ENVIADA = "ENVIADA", "Enviada a Dirección"
        AUTORIZADA = "AUTORIZADA", "Alcance autorizado"
        DEVUELTA = "DEVUELTA", "Devuelta para aclaración"
        SUSTITUIDA = "SUSTITUIDA", "Versión sustituida"

    validacion = models.ForeignKey(
        ValidacionAlcanceCompra, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=20, choices=Accion.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    observaciones = models.TextField(blank=True)
    metadatos = models.JSONField(default=dict)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class Proveedor(models.Model):
    nombre = models.CharField(max_length=180, unique=True)
    rfc = models.CharField(max_length=13, unique=True, blank=True, null=True)
    contacto = models.CharField(max_length=180, blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    correo = models.EmailField(blank=True)
    direccion = models.TextField(blank=True)
    sitio_web = models.URLField(blank=True)
    numero_cliente = models.CharField(max_length=80, blank=True)
    observaciones = models.TextField(blank=True)
    activo = models.BooleanField(default=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="proveedores_creados")
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="proveedores_actualizados")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]

    def clean(self):
        super().clean()
        self.nombre = " ".join((self.nombre or "").split())
        self.rfc = (self.rfc or "").strip().upper() or None
        duplicado = type(self).objects.exclude(pk=self.pk).filter(nombre__iexact=self.nombre).exists()
        if duplicado:
            raise ValidationError({"nombre": "Ya existe un proveedor con este nombre."})
        if self.rfc and type(self).objects.exclude(pk=self.pk).filter(rfc__iexact=self.rfc).exists():
            raise ValidationError({"rfc": "Ya existe un proveedor con este RFC."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre


class CotizacionProveedor(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        CAPTURADA = "CAPTURADA", "Capturada"
        CANCELADA = "CANCELADA", "Cancelada"

    class Modalidad(models.TextChoices):
        FISICA = "FISICA", "Compra física"
        EN_LINEA = "EN_LINEA", "Compra en línea"

    class TratamientoIVA(models.TextChoices):
        INCLUIDO = "INCLUIDO", "IVA incluido"
        ADICIONAL = "ADICIONAL", "IVA adicional"
        NO_ESPECIFICADO = "NO_ESPECIFICADO", "No especificado"

    class TratamientoIVACosto(models.TextChoices):
        INCLUIDO = "INCLUIDO", "IVA incluido"
        ADICIONAL = "ADICIONAL", "IVA adicional"
        NO_APLICA = "NO_APLICA", "No aplica IVA"
        NO_ESPECIFICADO = "NO_ESPECIFICADO", "No especificado"

    class ModalidadEntrega(models.TextChoices):
        DOMICILIO = "DOMICILIO", "Entrega en domicilio"
        PAQUETERIA = "PAQUETERIA", "Envío por paquetería"
        RECOLECCION = "RECOLECCION", "Recolección con proveedor"
        OTRA = "OTRA", "Otra modalidad"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    solicitud = models.ForeignKey(SolicitudCompra, on_delete=models.PROTECT, related_name="cotizaciones_proveedor")
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="cotizaciones")
    referencia = models.CharField(max_length=120, blank=True)
    fecha_cotizacion = models.DateField(default=timezone.localdate)
    vigencia_hasta = models.DateField(blank=True, null=True)
    modalidad = models.CharField(max_length=20, choices=Modalidad.choices)
    moneda = models.CharField(max_length=3, default="MXN")
    tratamiento_iva = models.CharField(max_length=24, choices=TratamientoIVA.choices, default=TratamientoIVA.NO_ESPECIFICADO)
    tasa_iva = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("16.00"))
    descuento = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    costo_envio = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    otros_costos = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    tratamiento_iva_envio = models.CharField(
        max_length=24, choices=TratamientoIVACosto.choices,
        default=TratamientoIVACosto.NO_ESPECIFICADO,
    )
    tratamiento_iva_otros = models.CharField(
        max_length=24, choices=TratamientoIVACosto.choices,
        default=TratamientoIVACosto.NO_ESPECIFICADO,
    )
    tiempo_entrega = models.CharField(max_length=180, blank=True)
    modalidad_entrega = models.CharField(max_length=20, choices=ModalidadEntrega.choices, blank=True)
    lugar_entrega = models.CharField(max_length=250, blank=True)
    costos_adicionales_confirmados = models.BooleanField(
        default=False,
        help_text="Confirma que envío y otros costos están registrados, incluso cuando sean cero.",
    )
    observaciones = models.TextField(blank=True)
    condiciones_comerciales = models.TextField(blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.CAPTURADA)
    capturada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cotizaciones_proveedor_capturadas")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    version_edicion = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        ordering = ["-creado_en", "-pk"]

    @property
    def subtotal(self):
        return redondear_moneda(sum((p.subtotal for p in self.partidas.all()), Decimal("0")))

    @property
    def base_comparable(self):
        return redondear_moneda(max(Decimal("0"), self.subtotal - self.descuento))

    def _iva_costo(self, importe, tratamiento):
        if not importe or tratamiento in {
            self.TratamientoIVACosto.NO_APLICA,
            self.TratamientoIVACosto.NO_ESPECIFICADO,
        }:
            return Decimal("0")
        if tratamiento == self.TratamientoIVACosto.ADICIONAL:
            return redondear_moneda(importe * self.tasa_iva / Decimal("100"))
        if self.tasa_iva:
            return redondear_moneda(importe * self.tasa_iva / (Decimal("100") + self.tasa_iva))
        return Decimal("0")

    @property
    def iva_productos(self):
        if self.tratamiento_iva == self.TratamientoIVA.ADICIONAL:
            return redondear_moneda(self.base_comparable * self.tasa_iva / Decimal("100"))
        if self.tratamiento_iva == self.TratamientoIVA.INCLUIDO and self.tasa_iva:
            return redondear_moneda(self.base_comparable * self.tasa_iva / (Decimal("100") + self.tasa_iva))
        return Decimal("0")

    @property
    def iva_envio(self):
        return self._iva_costo(self.costo_envio, self.tratamiento_iva_envio)

    @property
    def iva_otros(self):
        return self._iva_costo(self.otros_costos, self.tratamiento_iva_otros)

    @property
    def iva_calculado(self):
        return redondear_moneda(self.iva_productos + self.iva_envio + self.iva_otros)

    @property
    def total_comparable(self):
        total = self.base_comparable + self.costo_envio + self.otros_costos
        if self.tratamiento_iva == self.TratamientoIVA.ADICIONAL:
            total += self.iva_productos
        if self.tratamiento_iva_envio == self.TratamientoIVACosto.ADICIONAL:
            total += self.iva_envio
        if self.tratamiento_iva_otros == self.TratamientoIVACosto.ADICIONAL:
            total += self.iva_otros
        return redondear_moneda(total)

    @property
    def total_final(self):
        return self.total_comparable

    @property
    def comparabilidad_completa(self):
        return (
            len(self.moneda or "") == 3
            and self.tratamiento_iva != self.TratamientoIVA.NO_ESPECIFICADO
            and self.costos_adicionales_confirmados
            and (not self.costo_envio or self.tratamiento_iva_envio != self.TratamientoIVACosto.NO_ESPECIFICADO)
            and (not self.otros_costos or self.tratamiento_iva_otros != self.TratamientoIVACosto.NO_ESPECIFICADO)
        )

    @property
    def tiene_ajustes_globales(self):
        return any(valor != 0 for valor in (
            self.descuento, self.costo_envio, self.otros_costos,
        ))

    def clean(self):
        super().clean()
        for campo in ("descuento", "costo_envio", "otros_costos", "tasa_iva"):
            if getattr(self, campo) < 0:
                raise ValidationError({campo: "El importe no puede ser negativo."})
        if self.tasa_iva > 100:
            raise ValidationError({"tasa_iva": "La tasa de IVA no puede exceder 100%."})
        self.moneda = (self.moneda or "MXN").strip().upper()
        if len(self.moneda) != 3:
            raise ValidationError({"moneda": "Indica una clave de moneda de tres letras."})
        if self.vigencia_hasta and self.fecha_cotizacion and self.vigencia_hasta < self.fecha_cotizacion:
            raise ValidationError({"vigencia_hasta": "La vigencia no puede ser anterior a la fecha de cotización."})
        if self.modalidad_entrega in {
            self.ModalidadEntrega.DOMICILIO,
            self.ModalidadEntrega.PAQUETERIA,
        } and not (self.lugar_entrega or "").strip():
            raise ValidationError({"lugar_entrega": "Indica el lugar previsto para esta modalidad de entrega."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class PartidaCotizacionProveedor(models.Model):
    class EstadoTecnico(models.TextChoices):
        NO_REQUIERE = "NO_REQUIERE", "No requiere validación"
        PENDIENTE = "PENDIENTE", "Pendiente de Proyectos"
        APROBADA = "APROBADA", "Alternativa aprobada"
        RECHAZADA = "RECHAZADA", "Alternativa rechazada"

    cotizacion = models.ForeignKey(CotizacionProveedor, on_delete=models.PROTECT, related_name="partidas")
    partida_solicitud = models.ForeignKey(PartidaSolicitudCompra, on_delete=models.PROTECT, related_name="ofertas_proveedor")
    cantidad_ofertada = models.DecimalField(max_digits=12, decimal_places=2)
    precio_unitario = models.DecimalField(max_digits=14, decimal_places=4)
    descripcion_ofertada = models.CharField(max_length=500)
    producto_ofertado = models.ForeignKey("almacen.ProductoAlmacen", on_delete=models.PROTECT, blank=True, null=True, related_name="ofertas_compra")
    disponible = models.BooleanField(default=True)
    tiempo_entrega = models.CharField(max_length=180, blank=True)
    observaciones = models.TextField(blank=True)
    es_alternativa = models.BooleanField(default=False)
    estado_tecnico = models.CharField(max_length=20, choices=EstadoTecnico.choices, default=EstadoTecnico.NO_REQUIERE)
    validacion_tecnica_observaciones = models.TextField(blank=True)
    validada_tecnicamente_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="alternativas_compra_validadas")
    validada_tecnicamente_en = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["partida_solicitud__orden", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["cotizacion", "partida_solicitud"], name="compras_oferta_partida_unica"),
            models.CheckConstraint(condition=Q(cantidad_ofertada__gt=0), name="compras_oferta_cantidad_gt_0"),
            models.CheckConstraint(condition=Q(precio_unitario__gte=0), name="compras_oferta_precio_gte_0"),
        ]

    @property
    def subtotal(self):
        return redondear_moneda(self.cantidad_ofertada * self.precio_unitario)

    @property
    def iva_partida(self):
        """IVA de esta línea antes de ajustes globales, solo informativo."""
        tasa = self.cotizacion.tasa_iva
        if self.cotizacion.tratamiento_iva == CotizacionProveedor.TratamientoIVA.ADICIONAL:
            return redondear_moneda(self.subtotal * tasa / Decimal("100"))
        if (
            self.cotizacion.tratamiento_iva
            == CotizacionProveedor.TratamientoIVA.INCLUIDO
            and tasa
        ):
            return redondear_moneda(
                self.subtotal * tasa / (Decimal("100") + tasa)
            )
        return Decimal("0.00")

    def costo_final_comparable(self):
        """Costo final de línea solo cuando no exige un prorrateo arbitrario."""
        from .services.alcances import cantidad_objetivo_partida

        if not self.disponible:
            return None, "La oferta no está disponible."
        if not self.cotizacion.comparabilidad_completa:
            return None, "Faltan datos fiscales o confirmar costos adicionales."
        if self.cantidad_ofertada != cantidad_objetivo_partida(self.partida_solicitud):
            return None, "La cantidad ofertada es parcial o distinta del alcance autorizado."
        numero_partidas = getattr(
            self.cotizacion,
            "_numero_partidas_comparativo",
            None,
        )
        if numero_partidas is None:
            numero_partidas = self.cotizacion.partidas.count()
        if numero_partidas == 1:
            return self.cotizacion.total_final, "Total final de propuesta de una sola partida."
        if self.cotizacion.tiene_ajustes_globales:
            return None, (
                "La propuesta multiproducto contiene descuento, envío u otros "
                "costos globales sin prorrateo ni distribución autorizada."
            )
        total = self.subtotal
        if self.cotizacion.tratamiento_iva == CotizacionProveedor.TratamientoIVA.ADICIONAL:
            total += redondear_moneda(total * self.cotizacion.tasa_iva / Decimal("100"))
        return redondear_moneda(total), "Costo de línea; la propuesta no contiene ajustes globales."

    @property
    def seleccionable(self):
        return self.disponible and self.estado_tecnico in {
            self.EstadoTecnico.NO_REQUIERE,
            self.EstadoTecnico.APROBADA,
        }

    def clean(self):
        super().clean()
        if self.partida_solicitud_id and self.cotizacion_id:
            if self.partida_solicitud.solicitud_id != self.cotizacion.solicitud_id:
                raise ValidationError("La oferta no pertenece a la solicitud de la cotización.")
            if self.partida_solicitud.estado_revision != PartidaSolicitudCompra.EstadoRevision.PROCEDE:
                raise ValidationError("Solo pueden cotizarse partidas que proceden.")
            limite = self.partida_solicitud.cantidad_solicitada
            solicitud = self.partida_solicitud.solicitud
            if solicitud.flujo_comercial_version == SolicitudCompra.FlujoComercial.ALCANCE_V1:
                decision = self.partida_solicitud.decisiones_alcance.filter(
                    validacion__estado=ValidacionAlcanceCompra.Estado.AUTORIZADA,
                ).order_by("-validacion__version", "-pk").first()
                if not decision or decision.cantidad_autorizada <= 0:
                    raise ValidationError("La partida no está autorizada por Dirección para cotizarse.")
                limite = decision.cantidad_autorizada
            if self.cantidad_ofertada > limite:
                raise ValidationError({"cantidad_ofertada": "La cantidad ofertada excede el alcance autorizado."})
        requiere_validacion = (
            self.es_alternativa
            and self.cotizacion_id
            and self.cotizacion.solicitud.origen == SolicitudCompra.Origen.SERVICIO
        )
        if requiere_validacion and self.estado_tecnico == self.EstadoTecnico.NO_REQUIERE:
            self.estado_tecnico = self.EstadoTecnico.PENDIENTE
        elif self.es_alternativa and not requiere_validacion:
            self.estado_tecnico = self.EstadoTecnico.NO_REQUIERE
        if not self.es_alternativa:
            self.estado_tecnico = self.EstadoTecnico.NO_REQUIERE

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class DocumentoCotizacionProveedor(models.Model):
    cotizacion = models.ForeignKey(CotizacionProveedor, on_delete=models.PROTECT, related_name="documentos")
    archivo = models.FileField(upload_to="compras/cotizaciones_proveedor/", validators=[validar_documento_cotizacion_proveedor])
    nombre = models.CharField(max_length=180, blank=True)
    cargado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documentos_proveedor_cargados")
    creado_en = models.DateTimeField(auto_now_add=True)


class ComparativoCompra(models.Model):
    class Estado(models.TextChoices):
        EN_PREPARACION = "EN_PREPARACION", "En preparación"
        CANDIDATOS_PRESENTADOS = "CANDIDATOS_PRESENTADOS", "Candidatos presentados a Dirección"
        PREPARADO = "PREPARADO", "Preparado para autorización"

    solicitud = models.OneToOneField(SolicitudCompra, on_delete=models.PROTECT, related_name="comparativo")
    estado = models.CharField(max_length=24, choices=Estado.choices, default=Estado.EN_PREPARACION)
    preparado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="comparativos_preparados")
    preparado_en = models.DateTimeField(blank=True, null=True)
    actualizado_en = models.DateTimeField(auto_now=True)


class CandidatoOfertaCompra(models.Model):
    comparativo = models.ForeignKey(
        ComparativoCompra, on_delete=models.PROTECT, related_name="candidatos",
    )
    validacion_alcance = models.ForeignKey(
        ValidacionAlcanceCompra, on_delete=models.PROTECT, related_name="candidatos",
    )
    partida_solicitud = models.ForeignKey(
        PartidaSolicitudCompra, on_delete=models.PROTECT, related_name="candidatos_compra",
    )
    oferta = models.ForeignKey(
        PartidaCotizacionProveedor, on_delete=models.PROTECT, related_name="candidaturas",
    )
    justificacion = models.TextField()
    activo = models.BooleanField(default=True)
    propuesto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="candidatos_compra_propuestos",
    )
    propuesto_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["partida_solicitud__orden", "oferta__cotizacion__proveedor__nombre", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["comparativo", "validacion_alcance", "oferta"],
                name="compras_candidato_oferta_contexto_unico",
            ),
        ]

    def clean(self):
        super().clean()
        if self.comparativo_id and self.validacion_alcance_id:
            if self.comparativo.solicitud_id != self.validacion_alcance.solicitud_id:
                raise ValidationError("El comparativo y el alcance pertenecen a solicitudes diferentes.")
            if (
                self.activo
                and self.validacion_alcance.estado != ValidacionAlcanceCompra.Estado.AUTORIZADA
            ):
                raise ValidationError("La candidatura requiere una versión de alcance autorizada y vigente.")
        if self.partida_solicitud_id and self.comparativo_id:
            if self.partida_solicitud.solicitud_id != self.comparativo.solicitud_id:
                raise ValidationError("La partida no pertenece al comparativo.")
        if self.oferta_id and self.partida_solicitud_id:
            if self.oferta.partida_solicitud_id != self.partida_solicitud_id:
                raise ValidationError("La oferta candidata no corresponde a la partida.")
            if self.activo and not self.oferta.seleccionable:
                raise ValidationError("La oferta no es candidata mientras su validación técnica esté pendiente o rechazada.")
            if self.activo and not self.oferta.disponible:
                raise ValidationError("La oferta candidata debe estar disponible.")
            if self.activo and not self.oferta.cotizacion.comparabilidad_completa:
                raise ValidationError("La oferta candidata requiere costos completos y vigentes.")
            if (
                self.activo
                and
                self.oferta.cotizacion.vigencia_hasta
                and self.oferta.cotizacion.vigencia_hasta < timezone.localdate()
            ):
                raise ValidationError("La cotización candidata perdió vigencia comercial.")
        if self.activo and not (self.justificacion or "").strip():
            raise ValidationError({"justificacion": "Indica por qué se propone este candidato."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class HistorialCandidatoOfertaCompra(models.Model):
    class Accion(models.TextChoices):
        AGREGADO = "AGREGADO", "Agregado como candidato"
        ACTUALIZADO = "ACTUALIZADO", "Justificación actualizada"
        RETIRADO = "RETIRADO", "Retirado de candidatos"
        INVALIDADO = "INVALIDADO", "Invalidado por cambio de oferta o alcance"

    candidato = models.ForeignKey(
        CandidatoOfertaCompra, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=20, choices=Accion.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    justificacion = models.TextField(blank=True)
    metadatos = models.JSONField(default=dict)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class PresentacionCandidatosCompra(models.Model):
    class Estado(models.TextChoices):
        PRESENTADA = "PRESENTADA", "Presentada a Dirección"
        DEVUELTA = "DEVUELTA", "Devuelta para correcciones"
        RECHAZADA = "RECHAZADA", "Rechazada por Dirección"
        SUSTITUIDA = "SUSTITUIDA", "Sustituida por una nueva presentación"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    folio = models.CharField(max_length=36, unique=True, editable=False)
    comparativo = models.ForeignKey(
        ComparativoCompra, on_delete=models.PROTECT, related_name="presentaciones_candidatos",
    )
    validacion_alcance = models.ForeignKey(
        ValidacionAlcanceCompra, on_delete=models.PROTECT,
        related_name="presentaciones_candidatos",
    )
    version = models.PositiveIntegerField()
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PRESENTADA)
    snapshot_candidatos = models.JSONField()
    huella_snapshot = models.CharField(max_length=64, editable=False)
    observaciones_compras = models.TextField(blank=True)
    enviada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="presentaciones_candidatos_enviadas",
    )
    enviada_en = models.DateTimeField(auto_now_add=True)
    devuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="presentaciones_candidatos_devueltas",
    )
    devuelta_en = models.DateTimeField(blank=True, null=True)
    motivo_devolucion = models.TextField(blank=True)
    clave_devolucion_idempotencia = models.UUIDField(
        unique=True, blank=True, null=True, editable=False,
    )
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-enviada_en", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["comparativo", "version"],
                name="compras_presentacion_candidatos_version_unica",
            ),
        ]

    def clean(self):
        super().clean()
        if self.comparativo_id and self.validacion_alcance_id:
            if self.comparativo.solicitud_id != self.validacion_alcance.solicitud_id:
                raise ValidationError("La presentación y el alcance pertenecen a solicitudes distintas.")

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.only(
                "comparativo_id", "validacion_alcance_id", "version",
                "snapshot_candidatos", "huella_snapshot",
            ).get(pk=self.pk)
            if any((
                original.comparativo_id != self.comparativo_id,
                original.validacion_alcance_id != self.validacion_alcance_id,
                original.version != self.version,
                original.snapshot_candidatos != self.snapshot_candidatos,
                original.huella_snapshot != self.huella_snapshot,
            )):
                raise ValidationError("La presentación de candidatos es inmutable.")
        if not self.folio:
            self.folio = f"PC-{self.uuid.hex[:12].upper()}"
        self.full_clean()
        return super().save(*args, **kwargs)


class HistorialPresentacionCandidatosCompra(models.Model):
    class Accion(models.TextChoices):
        PRESENTADA = "PRESENTADA", "Presentada a Dirección"
        DEVUELTA = "DEVUELTA", "Devuelta para correcciones"
        SUSTITUIDA = "SUSTITUIDA", "Sustituida por una nueva versión"

    presentacion = models.ForeignKey(
        PresentacionCandidatosCompra, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=20, choices=Accion.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class EvidenciaPresentacionCandidatosCompra(models.Model):
    presentacion = models.ForeignKey(
        PresentacionCandidatosCompra, on_delete=models.PROTECT, related_name="evidencias",
    )
    documento = models.ForeignKey(
        DocumentoCotizacionProveedor, on_delete=models.PROTECT,
        related_name="presentaciones_candidatos",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["presentacion", "documento"],
                name="compras_presentacion_candidato_evidencia_unica",
            ),
        ]


class AdjudicacionCompra(models.Model):
    class Estado(models.TextChoices):
        EN_PREPARACION = "EN_PREPARACION", "En preparación"
        AUTORIZADA = "AUTORIZADA", "Adjudicación autorizada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        DEVUELTA = "DEVUELTA", "Devuelta a Compras"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    folio = models.CharField(max_length=36, unique=True, editable=False)
    presentacion = models.OneToOneField(
        PresentacionCandidatosCompra, on_delete=models.PROTECT,
        related_name="adjudicacion",
    )
    validacion_alcance = models.ForeignKey(
        ValidacionAlcanceCompra, on_delete=models.PROTECT,
        related_name="adjudicaciones",
    )
    version = models.PositiveIntegerField()
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.EN_PREPARACION,
    )
    snapshot_economico = models.JSONField(default=dict, blank=True)
    huella_snapshot = models.CharField(max_length=64, blank=True, editable=False)
    totales_por_moneda = models.JSONField(default=dict, blank=True)
    observaciones_direccion = models.TextField(blank=True)
    preparada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="adjudicaciones_compra_preparadas",
    )
    preparada_en = models.DateTimeField(auto_now_add=True)
    autorizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="adjudicaciones_compra_autorizadas",
    )
    autorizada_en = models.DateTimeField(blank=True, null=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-actualizado_en", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["validacion_alcance", "version"],
                name="compras_adjudicacion_alcance_version_unica",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.only(
                "presentacion_id", "validacion_alcance_id", "version",
                "snapshot_economico", "huella_snapshot", "totales_por_moneda",
                "estado",
            ).get(pk=self.pk)
            if original.estado == self.Estado.AUTORIZADA and any((
                original.presentacion_id != self.presentacion_id,
                original.validacion_alcance_id != self.validacion_alcance_id,
                original.version != self.version,
                original.snapshot_economico != self.snapshot_economico,
                original.huella_snapshot != self.huella_snapshot,
                original.totales_por_moneda != self.totales_por_moneda,
                original.estado != self.estado,
            )):
                raise ValidationError("La adjudicación autorizada es inmutable.")
        if not self.folio:
            self.folio = f"ADJ-{self.uuid.hex[:12].upper()}"
        self.full_clean()
        return super().save(*args, **kwargs)


class AdjudicacionOfertaCompra(models.Model):
    adjudicacion = models.ForeignKey(
        AdjudicacionCompra, on_delete=models.PROTECT, related_name="ganadores",
    )
    partida_solicitud = models.ForeignKey(
        PartidaSolicitudCompra, on_delete=models.PROTECT,
        related_name="adjudicaciones_compra",
    )
    candidato = models.ForeignKey(
        CandidatoOfertaCompra, on_delete=models.PROTECT,
        related_name="adjudicaciones_ganadoras",
    )
    oferta = models.ForeignKey(
        PartidaCotizacionProveedor, on_delete=models.PROTECT,
        related_name="adjudicaciones_ganadoras",
    )
    proveedor = models.ForeignKey(
        Proveedor, on_delete=models.PROTECT, related_name="adjudicaciones_compra",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    precio_unitario = models.DecimalField(max_digits=14, decimal_places=4)
    moneda = models.CharField(max_length=3)
    justificacion = models.TextField()
    decidida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="ofertas_compra_adjudicadas",
    )
    decidida_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["partida_solicitud__orden", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["adjudicacion", "partida_solicitud"],
                name="compras_adjudicacion_partida_unica",
            ),
            models.CheckConstraint(
                condition=Q(cantidad__gt=0), name="compras_adjudicacion_cantidad_gt_0",
            ),
        ]

    def clean(self):
        super().clean()
        if self.candidato_id:
            if self.candidato.partida_solicitud_id != self.partida_solicitud_id:
                raise ValidationError("El candidato no corresponde a la partida adjudicada.")
            if self.candidato.oferta_id != self.oferta_id:
                raise ValidationError("La oferta no corresponde al candidato presentado.")
            if self.candidato.validacion_alcance_id != self.adjudicacion.validacion_alcance_id:
                raise ValidationError("El candidato pertenece a otra versión de alcance.")

    def save(self, *args, **kwargs):
        if self.adjudicacion_id and self.adjudicacion.estado == AdjudicacionCompra.Estado.AUTORIZADA:
            raise ValidationError("No se puede modificar una adjudicación autorizada.")
        self.full_clean()
        return super().save(*args, **kwargs)


class HistorialAdjudicacionCompra(models.Model):
    class Accion(models.TextChoices):
        BORRADOR = "BORRADOR", "Decisión guardada"
        AUTORIZADA = "AUTORIZADA", "Adjudicación autorizada"
        DEVUELTA = "DEVUELTA", "Devuelta a Compras"
        RECHAZADA = "RECHAZADA", "Rechazada"
        DELEGADA = "DELEGADA", "Decisión delegada"
        DELEGACION_REVOCADA = "DELEGACION_REVOCADA", "Delegación revocada"

    adjudicacion = models.ForeignKey(
        AdjudicacionCompra, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=24, choices=Accion.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    observaciones = models.TextField(blank=True)
    clave_idempotencia = models.UUIDField(unique=True, blank=True, null=True)
    huella_operacion = models.CharField(max_length=64, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class DelegacionAdjudicacionCompra(models.Model):
    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Activa"
        REVOCADA = "REVOCADA", "Revocada"
        VENCIDA = "VENCIDA", "Vencida"
        UTILIZADA = "UTILIZADA", "Utilizada"

    adjudicacion = models.ForeignKey(
        AdjudicacionCompra, on_delete=models.PROTECT, related_name="delegaciones",
    )
    delegante = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="delegaciones_adjudicacion_otorgadas",
    )
    delegado = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="delegaciones_adjudicacion_recibidas",
    )
    alcance = models.TextField()
    vence_en = models.DateTimeField(blank=True, null=True)
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.ACTIVA)
    creada_en = models.DateTimeField(auto_now_add=True)
    revocada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="delegaciones_adjudicacion_revocadas",
    )
    revocada_en = models.DateTimeField(blank=True, null=True)

    @property
    def vigente(self):
        return self.estado == self.Estado.ACTIVA and (
            self.vence_en is None or self.vence_en > timezone.now()
        )


class SeleccionPropuestaCompra(models.Model):
    comparativo = models.ForeignKey(ComparativoCompra, on_delete=models.PROTECT, related_name="selecciones")
    partida_solicitud = models.OneToOneField(PartidaSolicitudCompra, on_delete=models.PROTECT, related_name="seleccion_compra")
    oferta = models.ForeignKey(PartidaCotizacionProveedor, on_delete=models.PROTECT, related_name="selecciones")
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    justificacion = models.TextField()
    seleccionada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="selecciones_compra")
    seleccionada_en = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        from .services.alcances import cantidad_objetivo_partida

        if self.partida_solicitud_id and self.comparativo_id and self.partida_solicitud.solicitud_id != self.comparativo.solicitud_id:
            raise ValidationError("La partida no pertenece al comparativo.")
        if self.oferta_id and self.partida_solicitud_id and self.oferta.partida_solicitud_id != self.partida_solicitud_id:
            raise ValidationError("La oferta no corresponde a la partida seleccionada.")
        if self.oferta_id and not self.oferta.seleccionable:
            raise ValidationError("La oferta no puede seleccionarse mientras su alternativa técnica no esté aprobada.")
        if self.cantidad <= 0 or (
            self.partida_solicitud_id
            and self.cantidad > cantidad_objetivo_partida(self.partida_solicitud)
        ):
            raise ValidationError({"cantidad": "La cantidad seleccionada debe ser positiva y no exceder el alcance autorizado."})
        if self.oferta_id and self.cantidad > self.oferta.cantidad_ofertada:
            raise ValidationError({"cantidad": "La cantidad seleccionada excede la ofertada."})
        if not (self.justificacion or "").strip():
            raise ValidationError({"justificacion": "Indica la justificación de la selección."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class HistorialSeleccionCompra(models.Model):
    seleccion = models.ForeignKey(SeleccionPropuestaCompra, on_delete=models.PROTECT, related_name="historial")
    oferta = models.ForeignKey(PartidaCotizacionProveedor, on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    justificacion = models.TextField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class HistorialCotizacionProveedor(models.Model):
    cotizacion = models.ForeignKey(
        CotizacionProveedor, on_delete=models.PROTECT, related_name="historial_cambios",
    )
    valores_anteriores = models.JSONField(default=dict)
    valores_nuevos = models.JSONField(default=dict)
    modificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="cotizaciones_proveedor_modificadas",
    )
    modificado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-modificado_en", "-pk"]


class SolicitudAutorizacionCompra(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de autorización"
        AUTORIZADA = "AUTORIZADA", "Autorizada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        DEVUELTA = "DEVUELTA", "Devuelta para ajustes"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    folio = models.CharField(max_length=36, unique=True, editable=False)
    comparativo = models.ForeignKey(
        ComparativoCompra, on_delete=models.PROTECT, related_name="autorizaciones",
    )
    version = models.PositiveIntegerField()
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)
    snapshot_economico = models.JSONField()
    huella_snapshot = models.CharField(max_length=64, editable=False)
    totales_por_moneda = models.JSONField(default=dict)
    observaciones_solicitud = models.TextField(blank=True)
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="autorizaciones_compra_solicitadas",
    )
    solicitada_en = models.DateTimeField(auto_now_add=True)
    decidida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="autorizaciones_compra_decididas",
    )
    decidida_en = models.DateTimeField(blank=True, null=True)
    decision_observaciones = models.TextField(blank=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-solicitada_en", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["comparativo", "version"], name="compras_aut_comp_version_unica",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.only(
                "comparativo_id", "version", "snapshot_economico",
                "huella_snapshot", "totales_por_moneda",
            ).get(pk=self.pk)
            if any((
                original.comparativo_id != self.comparativo_id,
                original.version != self.version,
                original.snapshot_economico != self.snapshot_economico,
                original.huella_snapshot != self.huella_snapshot,
                original.totales_por_moneda != self.totales_por_moneda,
            )):
                raise ValidationError("La versión económica presentada es inmutable.")
        if not self.folio:
            self.folio = f"AC-{self.uuid.hex[:12].upper()}"
        self.full_clean()
        return super().save(*args, **kwargs)


class EvidenciaAutorizacionCompra(models.Model):
    autorizacion = models.ForeignKey(
        SolicitudAutorizacionCompra, on_delete=models.PROTECT, related_name="evidencias",
    )
    documento = models.ForeignKey(
        DocumentoCotizacionProveedor, on_delete=models.PROTECT,
        related_name="presentaciones_autorizacion",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["autorizacion", "documento"], name="compras_aut_evidencia_unica",
            ),
        ]


class DelegacionAutorizacionCompra(models.Model):
    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Activa"
        REVOCADA = "REVOCADA", "Revocada"
        VENCIDA = "VENCIDA", "Vencida"
        UTILIZADA = "UTILIZADA", "Utilizada"

    autorizacion = models.ForeignKey(
        SolicitudAutorizacionCompra, on_delete=models.PROTECT, related_name="delegaciones",
    )
    delegante = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="delegaciones_compra_otorgadas",
    )
    delegado = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="delegaciones_compra_recibidas",
    )
    alcance = models.TextField()
    monto_limite = models.DecimalField(max_digits=16, decimal_places=2, blank=True, null=True)
    moneda_limite = models.CharField(max_length=3, blank=True)
    vence_en = models.DateTimeField(blank=True, null=True)
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.ACTIVA)
    creada_en = models.DateTimeField(auto_now_add=True)
    revocada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, blank=True, null=True,
        related_name="delegaciones_compra_revocadas",
    )
    revocada_en = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-creada_en", "-pk"]

    @property
    def vigente(self):
        return self.estado == self.Estado.ACTIVA and (
            self.vence_en is None or self.vence_en > timezone.now()
        )


class HistorialAutorizacionCompra(models.Model):
    class Accion(models.TextChoices):
        ENVIADA = "ENVIADA", "Enviada a Dirección"
        AUTORIZADA = "AUTORIZADA", "Autorizada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        DEVUELTA = "DEVUELTA", "Devuelta para ajustes"
        DELEGADA = "DELEGADA", "Delegada"
        DELEGACION_REVOCADA = "DELEGACION_REVOCADA", "Delegación revocada"
        INVALIDADA = "INVALIDADA", "Invalidada por cambio económico"

    autorizacion = models.ForeignKey(
        SolicitudAutorizacionCompra, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=32, choices=Accion.choices)
    estado_anterior = models.CharField(max_length=20, blank=True)
    estado_nuevo = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    observaciones = models.TextField(blank=True)
    huella_snapshot = models.CharField(max_length=64)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class OrdenCompra(models.Model):
    class Estado(models.TextChoices):
        PREPARACION = "PREPARACION", "En preparación"
        PAGO_SOLICITADO = "PAGO_SOLICITADO", "Pago solicitado"
        PAGO_REPORTADO = "PAGO_REPORTADO", "Pago reportado"
        PEDIDO_CONFIRMADO = "PEDIDO_CONFIRMADO", "Pedido confirmado"
        EN_SEGUIMIENTO = "EN_SEGUIMIENTO", "En seguimiento"
        CANCELADA = "CANCELADA", "Cancelada"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    folio = models.CharField(max_length=36, unique=True, editable=False)
    # Expedientes anteriores usan autorizacion; ALCANCE_V1 usa adjudicacion.
    autorizacion = models.ForeignKey(
        SolicitudAutorizacionCompra, on_delete=models.PROTECT, related_name="ordenes",
        null=True, blank=True,
    )
    adjudicacion = models.ForeignKey(
        AdjudicacionCompra, on_delete=models.PROTECT, related_name="ordenes",
        null=True, blank=True,
    )
    cotizacion_origen = models.ForeignKey(
        CotizacionProveedor, on_delete=models.PROTECT, related_name="ordenes_adjudicadas",
        null=True, blank=True,
    )
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="ordenes_compra")
    moneda = models.CharField(max_length=3)
    modalidad = models.CharField(max_length=20, choices=CotizacionProveedor.Modalidad.choices)
    referencia_proveedor = models.CharField(max_length=180, blank=True)
    enlace_checkout = models.URLField(blank=True)
    total_autorizado = models.DecimalField(max_digits=16, decimal_places=2)
    snapshot_autorizado = models.JSONField()
    estado = models.CharField(max_length=24, choices=Estado.choices, default=Estado.PREPARACION)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ordenes_compra_creadas")
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(autorizacion__isnull=False, adjudicacion__isnull=True)
                    | Q(autorizacion__isnull=True, adjudicacion__isnull=False)
                ),
                name="compras_oc_origen_exclusivo",
            ),
            models.UniqueConstraint(
                fields=["adjudicacion", "cotizacion_origen"],
                name="compras_oc_adjud_cotiz_unica",
            ),
        ]

    def clean(self):
        super().clean()
        if bool(self.autorizacion_id) == bool(self.adjudicacion_id):
            raise ValidationError("La orden requiere autorización histórica o adjudicación, no ambas.")
        if self.adjudicacion_id and not self.cotizacion_origen_id:
            raise ValidationError("La orden adjudicada requiere la cotización ganadora.")
        if self.autorizacion_id and self.cotizacion_origen_id:
            raise ValidationError("La cotización de origen nueva no corresponde al expediente histórico.")

    def save(self, *args, **kwargs):
        if not self.folio:
            self.folio = f"OC-{self.uuid.hex[:12].upper()}"
        self.full_clean()
        return super().save(*args, **kwargs)


class PartidaOrdenCompra(models.Model):
    orden = models.ForeignKey(OrdenCompra, on_delete=models.PROTECT, related_name="partidas")
    partida_solicitud = models.ForeignKey(PartidaSolicitudCompra, on_delete=models.PROTECT, related_name="partidas_orden_compra")
    producto = models.ForeignKey("almacen.ProductoAlmacen", on_delete=models.PROTECT, blank=True, null=True)
    descripcion = models.CharField(max_length=500)
    unidad = models.CharField(max_length=80)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    precio_unitario = models.DecimalField(max_digits=14, decimal_places=4)
    subtotal = models.DecimalField(max_digits=16, decimal_places=2)
    destino_snapshot = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["orden", "partida_solicitud"], name="compras_oc_partida_unica"),
            models.CheckConstraint(condition=Q(cantidad__gt=0), name="compras_oc_cantidad_gt_0"),
        ]


class SolicitudPagoCompra(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de pago"
        DEVUELTA = "DEVUELTA", "Devuelta a Compras"
        EN_VERIFICACION = "EN_VERIFICACION", "Pago en verificación"
        PAGADA = "PAGADA", "Transferencia reportada"
        RECHAZADA = "RECHAZADA", "Pago rechazado"

    uuid = models.UUIDField(default=uuid_lib.uuid4, unique=True, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    orden = models.ForeignKey(OrdenCompra, on_delete=models.PROTECT, related_name="solicitudes_pago")
    estado = models.CharField(max_length=24, choices=Estado.choices, default=Estado.PENDIENTE)
    importe = models.DecimalField(max_digits=16, decimal_places=2)
    moneda = models.CharField(max_length=3)
    beneficiario = models.CharField(max_length=200)
    datos_bancarios_enmascarados = models.CharField(max_length=250, blank=True)
    concepto_transferencia = models.CharField(max_length=250, blank=True)
    instrucciones_vencen_en = models.DateTimeField(blank=True, null=True)
    observaciones = models.TextField(blank=True)
    instrucciones_documento = models.FileField(
        upload_to="compras/instrucciones_pago/", blank=True,
        validators=[validar_documento_cotizacion_proveedor],
    )
    solicitada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="solicitudes_pago_compra")
    solicitada_en = models.DateTimeField(auto_now_add=True)
    resuelta_en = models.DateTimeField(blank=True, null=True)
    resolucion_observaciones = models.TextField(blank=True)


class PagoExternoCompra(models.Model):
    class Estado(models.TextChoices):
        REPORTADO = "REPORTADO", "Transferencia reportada"
        EN_VERIFICACION = "EN_VERIFICACION", "En verificación"
        RECHAZADO = "RECHAZADO", "Rechazado"

    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    solicitud_pago = models.ForeignKey(SolicitudPagoCompra, on_delete=models.PROTECT, related_name="pagos_reportados")
    estado = models.CharField(max_length=20, choices=Estado.choices)
    importe = models.DecimalField(max_digits=16, decimal_places=2)
    moneda = models.CharField(max_length=3)
    fecha_pago = models.DateTimeField()
    referencia_operacion = models.CharField(max_length=180)
    comprobante = models.FileField(upload_to="compras/pagos/", validators=[validar_documento_cotizacion_proveedor])
    observaciones = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pagos_compra_registrados")
    registrado_en = models.DateTimeField(auto_now_add=True)


class ConfirmacionProveedorCompra(models.Model):
    orden = models.OneToOneField(OrdenCompra, on_delete=models.PROTECT, related_name="confirmacion_proveedor")
    pago_reconocido = models.BooleanField(default=False)
    pedido_confirmado = models.BooleanField(default=False)
    numero_pedido_externo = models.CharField(max_length=180, blank=True)
    entrega_estimada = models.DateField(blank=True, null=True)
    incidencia = models.TextField(blank=True)
    evidencia = models.FileField(upload_to="compras/confirmaciones/", blank=True, validators=[validar_documento_cotizacion_proveedor])
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_en = models.DateTimeField(auto_now=True)


class EnvioOrdenCompra(models.Model):
    class Estado(models.TextChoices):
        PREPARACION = "PREPARACION", "Preparación"
        ENVIADO = "ENVIADO", "Enviado"
        ENTREGA_REPORTADA = "ENTREGA_REPORTADA", "Entrega reportada"
        INCIDENCIA = "INCIDENCIA", "Incidencia"
        CANCELADO = "CANCELADO", "Cancelado"

    orden = models.ForeignKey(OrdenCompra, on_delete=models.PROTECT, related_name="envios")
    estado = models.CharField(max_length=24, choices=Estado.choices)
    paqueteria = models.CharField(max_length=120, blank=True)
    guia = models.CharField(max_length=180, blank=True)
    enlace_rastreo = models.URLField(blank=True)
    entrega_estimada = models.DateField(blank=True, null=True)
    evidencia = models.FileField(upload_to="compras/envios/", blank=True, validators=[validar_documento_cotizacion_proveedor])
    observaciones = models.TextField(blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_en = models.DateTimeField(auto_now_add=True)


class PartidaEnvioOrdenCompra(models.Model):
    envio = models.ForeignKey(EnvioOrdenCompra, on_delete=models.PROTECT, related_name="partidas")
    partida_orden = models.ForeignKey(PartidaOrdenCompra, on_delete=models.PROTECT, related_name="partidas_envio")
    cantidad_enviada = models.DecimalField(max_digits=12, decimal_places=2)
    cantidad_entrega_reportada = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["envio", "partida_orden"], name="compras_envio_partida_unica"),
        ]


class HistorialAdquisicionCompra(models.Model):
    orden = models.ForeignKey(OrdenCompra, on_delete=models.PROTECT, related_name="historial")
    accion = models.CharField(max_length=60)
    descripcion = models.TextField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    metadatos = models.JSONField(default=dict)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]


class RecepcionCompra(models.Model):
    id = models.BigAutoField(primary_key=True)
    """Asocia una recepción física existente con un envío; nunca ingresa stock."""
    envio = models.ForeignKey(EnvioOrdenCompra, on_delete=models.PROTECT, related_name="recepciones_fisicas")
    paquete = models.OneToOneField("almacen.PaqueteAlmacen", on_delete=models.PROTECT, related_name="recepcion_compra")
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recepciones_compra_registradas")
    observaciones = models.TextField(blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada_en", "-pk"]


class PartidaRecepcionCompra(models.Model):
    id = models.BigAutoField(primary_key=True)
    recepcion = models.ForeignKey(RecepcionCompra, on_delete=models.PROTECT, related_name="partidas")
    partida_envio = models.ForeignKey(PartidaEnvioOrdenCompra, on_delete=models.PROTECT, related_name="recepciones_fisicas")
    cantidad_recibida = models.DecimalField(max_digits=12, decimal_places=2)
    cantidad_aceptada = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cantidad_rechazada = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["recepcion", "partida_envio"], name="compras_rec_partida_unica"),
            models.CheckConstraint(condition=Q(cantidad_recibida__gt=0), name="compras_rec_cant_positiva"),
            models.CheckConstraint(condition=Q(cantidad_aceptada__gte=0), name="compras_rec_aceptada_positiva"),
            models.CheckConstraint(condition=Q(cantidad_rechazada__gte=0), name="compras_rec_rechazada_positiva"),
            models.CheckConstraint(condition=Q(cantidad_aceptada__lte=models.F("cantidad_recibida")), name="compras_rec_aceptada_limite"),
            models.CheckConstraint(condition=Q(cantidad_rechazada__lte=models.F("cantidad_recibida")), name="compras_rec_rechazada_limite"),

            models.CheckConstraint(
                condition=Q(
                    cantidad_aceptada__lte=F("cantidad_recibida") - F("cantidad_rechazada")
                ),
                name="compras_rec_clasificacion_limite",
            ),
        ]


class ConciliacionContenidoCompra(models.Model):
    """Vincula contenido físico con una partida aceptada de Compras."""

    id = models.BigAutoField(primary_key=True)

    partida_recepcion = models.ForeignKey(
        PartidaRecepcionCompra,
        on_delete=models.PROTECT,
        related_name="conciliaciones",
    )

    contenido = models.OneToOneField(
        "almacen.ContenidoReabastecimientoPaquete",
        on_delete=models.PROTECT,
        related_name="conciliacion_compra",
    )

    cantidad_conciliada = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    ubicacion_destino_conciliada = models.ForeignKey(
        "almacen.UbicacionAlmacen",
        on_delete=models.PROTECT,
        related_name="conciliaciones_compra_ubicacion",
    )
    conciliada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="conciliaciones_compra_registradas",
    )

    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad_conciliada__gt=0),
                name="compras_conc_cantidad_positiva",
            ),
        ]


class AsignacionDestinoContenidoCompra(models.Model):
    """Distribución trazable de material conciliado hacia su destino autorizado."""

    id = models.BigAutoField(primary_key=True)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    conciliacion = models.ForeignKey(
        ConciliacionContenidoCompra,
        on_delete=models.PROTECT,
        related_name="asignaciones_destino",
    )
    destino = models.ForeignKey(
        DestinoSolicitudCompra,
        on_delete=models.PROTECT,
        related_name="asignaciones_contenido_compra",
    )
    cantidad_asignada = models.DecimalField(max_digits=12, decimal_places=2)
    asignada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="asignaciones_destino_compra_registradas",
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad_asignada__gt=0),
                name="compras_asig_dest_cantidad_positiva",
            ),
        ]
        indexes = [
            models.Index(
                fields=["conciliacion", "destino"],
                name="compras_asig_conc_dest_idx",
            ),
        ]


class IngresoProtegidoDestinoCompra(models.Model):
    """Traza la reserva creada al ingresar una asignación destinada a servicio."""

    id = models.BigAutoField(primary_key=True)
    asignacion = models.OneToOneField(
        AsignacionDestinoContenidoCompra,
        on_delete=models.PROTECT,
        related_name="ingreso_protegido",
    )
    entrada_inventario = models.ForeignKey(
        "almacen.EntradaInventarioPaquete",
        on_delete=models.PROTECT,
        related_name="destinos_servicio_protegidos",
    )
    reserva = models.OneToOneField(
        "almacen.ReservaMaterialAlmacen",
        on_delete=models.PROTECT,
        related_name="origen_compra_protegida",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ingresos_compra_protegidos_registrados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="compras_ing_prot_cantidad_positiva",
            ),
        ]
