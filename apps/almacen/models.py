from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from decimal import Decimal
from django.utils import timezone


class CategoriaAlmacen(models.Model):
    nombre = models.CharField(max_length=120, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Categoría de almacén"
        verbose_name_plural = "Categorías de almacén"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class UnidadMedidaAlmacen(models.Model):
    nombre = models.CharField(max_length=80)
    clave = models.CharField(max_length=20, unique=True)
    descripcion = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Unidad de medida de almacén"
        verbose_name_plural = "Unidades de medida de almacén"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.clave})"


class AlmacenFisico(models.Model):
    class Empresa(models.TextChoices):
        GDS = "GDS", "GDS"
        OSFRA = "OSFRA", "OSFRA"

    empresa = models.CharField(max_length=20, choices=Empresa.choices)

    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Almacén físico"
        verbose_name_plural = "Almacenes físicos"
        ordering = ["empresa", "nombre"]
        unique_together = ("empresa", "nombre")

    def __str__(self):
        return f"{self.empresa} - {self.nombre}"


class UbicacionAlmacen(models.Model):
    class TipoUbicacion(models.TextChoices):
        RACK = "RACK", "Rack"
        BOBINERO = "BOBINERO", "Bobinero"
        PERCHERO = "PERCHERO", "Perchero"
        ESCRITORIO = "ESCRITORIO", "Escritorio"
        AREA = "AREA", "Área"
        OFICINA = "OFICINA", "Oficina"
        ESTACIONAMIENTO = "ESTACIONAMIENTO", "Estacionamiento"
        GABETA = "GABETA", "Gabeta"
        JAULA = "JAULA", "Jaula"
        OTRO = "OTRO", "Otro"

    almacen = models.ForeignKey(
        AlmacenFisico,
        on_delete=models.PROTECT,
        related_name="ubicaciones",
        blank=True,
        null=True,
    )

    nombre = models.CharField(max_length=150)

    codigo = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        help_text="Código interno o etiqueta física de la ubicación.",
    )

    descripcion = models.TextField(blank=True, null=True)

    tipo_ubicacion = models.CharField(
        max_length=30, choices=TipoUbicacion.choices, default=TipoUbicacion.OTRO
    )

    rack = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        help_text="Ejemplo: Rack A, Rack B, Bobinero C.",
    )

    espacio = models.PositiveIntegerField(
        blank=True, null=True, help_text="Ejemplo: Espacio 1, Espacio 2, etc."
    )

    nivel = models.PositiveIntegerField(
        blank=True, null=True, help_text="Nivel físico dentro del rack o ubicación."
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Ubicación de almacén"
        verbose_name_plural = "Ubicaciones de almacén"
        ordering = ["almacen__empresa", "almacen__nombre", "nombre"]
        unique_together = ("almacen", "nombre")

    def __str__(self):
        if self.almacen:
            return f"{self.almacen} / {self.nombre}"
        return self.nombre


class ProductoAlmacen(models.Model):
    class EstadoUso(models.TextChoices):
        NUEVO = "NUEVO", "Nuevo"
        USADO = "USADO", "Usado"
        REACONDICIONADO = "REACONDICIONADO", "Reacondicionado"
        OBSOLETO = "OBSOLETO", "Obsoleto"
        DANADO = "DANADO", "Dañado"

    codigo = models.CharField(
        max_length=50, unique=True, help_text="Código interno del producto en almacén."
    )

    sku = models.CharField(max_length=80, blank=True, null=True)
    codigo_barras = models.CharField(max_length=80, blank=True, null=True)

    nombre = models.CharField(max_length=180)
    descripcion = models.TextField(blank=True, null=True)

    marca = models.CharField(max_length=120, blank=True, null=True)
    modelo = models.CharField(max_length=120, blank=True, null=True)
    numero_parte = models.CharField(max_length=120, blank=True, null=True)

    categoria = models.ForeignKey(
        CategoriaAlmacen, on_delete=models.PROTECT, related_name="productos"
    )

    unidad = models.ForeignKey(
        UnidadMedidaAlmacen, on_delete=models.PROTECT, related_name="productos"
    )

    ubicacion_predeterminada = models.ForeignKey(
        UbicacionAlmacen,
        on_delete=models.SET_NULL,
        related_name="productos_predeterminados",
        blank=True,
        null=True,
    )

    imagen = models.ImageField(
        upload_to="almacen/productos/",
        blank=True,
        null=True,
        help_text="Imagen de referencia para identificar el material.",
    )

    stock_minimo = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    maneja_caducidad = models.BooleanField(default=False)
    maneja_obsolescencia = models.BooleanField(default=False)

    dias_alerta_caducidad = models.PositiveIntegerField(default=30)
    meses_alerta_obsolescencia = models.PositiveIntegerField(default=12)

    estado_uso = models.CharField(
        max_length=30, choices=EstadoUso.choices, default=EstadoUso.NUEVO
    )

    activo = models.BooleanField(default=True)

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="productos_almacen_creados",
    )

    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="productos_almacen_actualizados",
    )

    fecha_ultimo_movimiento = models.DateTimeField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Producto de almacén"
        verbose_name_plural = "Productos de almacén"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

    @property
    def stock_total(self):
        total = self.existencias.filter(activo=True).aggregate(
            total=Sum("cantidad_total")
        )["total"]

        return total or Decimal("0.00")

    @property
    def stock_reservado(self):
        total = self.existencias.filter(activo=True).aggregate(
            total=Sum("cantidad_reservada")
        )["total"]

        return total or Decimal("0.00")

    @property
    def stock_disponible(self):
        total = self.existencias.filter(activo=True).aggregate(
            total=Sum("cantidad_disponible")
        )["total"]

        return total or Decimal("0.00")

    @property
    def esta_bajo_minimo(self):
        return self.stock_disponible <= self.stock_minimo


class ExistenciaAlmacen(models.Model):
    producto = models.ForeignKey(
        ProductoAlmacen, on_delete=models.CASCADE, related_name="existencias"
    )

    ubicacion = models.ForeignKey(
        UbicacionAlmacen, on_delete=models.PROTECT, related_name="existencias"
    )

    cantidad_total = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_reservada = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_disponible = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    observaciones = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Existencia de almacén"
        verbose_name_plural = "Existencias de almacén"
        ordering = ["producto__nombre", "ubicacion__nombre"]
        unique_together = ("producto", "ubicacion")

    def __str__(self):
        return f"{self.producto} - {self.ubicacion}"

    def save(self, *args, **kwargs):
        self.cantidad_disponible = self.cantidad_total - self.cantidad_reservada

        if self.cantidad_disponible < Decimal("0.00"):
            self.cantidad_disponible = Decimal("0.00")

        super().save(*args, **kwargs)


class ValidacionRequisicionAlmacen(models.Model):
    class EstadoValidacion(models.TextChoices):
        PENDIENTE_VALIDAR = "PENDIENTE_VALIDAR", "Pendiente de validar"
        DISPONIBLE_EXACTO = "DISPONIBLE_EXACTO", "Disponible exacto"
        DISPONIBLE_PARCIAL = "DISPONIBLE_PARCIAL", "Disponible parcial"
        NO_DISPONIBLE = "NO_DISPONIBLE", "No disponible"
        NO_REGISTRADO = "NO_REGISTRADO", "No existe en almacén"
        ALTERNATIVA_PROPUESTA = "ALTERNATIVA_PROPUESTA", "Alternativa propuesta"
        ENVIAR_A_COMPRAS = "ENVIAR_A_COMPRAS", "Enviar a compras"
    
    class DecisionVentas(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente de decisión'
        SIN_ACCION = 'SIN_ACCION', 'Sin acción requerida'
        ACEPTAR_ALTERNATIVA = 'ACEPTAR_ALTERNATIVA', 'Aceptar alternativa'
        RECHAZAR_ALTERNATIVA = 'RECHAZAR_ALTERNATIVA', 'Rechazar alternativa'
        ENVIAR_A_COMPRAS = 'ENVIAR_A_COMPRAS', 'Enviar a compras'
        CONTINUAR = 'CONTINUAR', 'Continuar operación'

    requisicion = models.ForeignKey(
        "ventas.RequisicionMaterialVenta",
        on_delete=models.CASCADE,
        related_name="validaciones_almacen",
    )

    detalle_requisicion = models.OneToOneField(
        "ventas.RequisicionMaterialVentaDetalle",
        on_delete=models.CASCADE,
        related_name="validacion_almacen",
    )

    estado = models.CharField(
        max_length=40,
        choices=EstadoValidacion.choices,
        default=EstadoValidacion.PENDIENTE_VALIDAR,
    )

    producto_exacto = models.ForeignKey(
        ProductoAlmacen,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="validaciones_como_producto_exacto",
    )

    cantidad_disponible_exacta = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_faltante = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    producto_alternativo = models.ForeignKey(
        ProductoAlmacen,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="validaciones_como_producto_alternativo",
    )

    cantidad_disponible_alternativa = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    cantidad_requerida = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_cubierta = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_a_comprar = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    requiere_abastecimiento = models.BooleanField(default=False)

    producto_requiere_alta = models.BooleanField(
        default=False,
        help_text="Indica que el producto solicitado no está dado de alta en almacén.",
    )

    mensaje_autovalidacion = models.TextField(blank=True, null=True)

    prevalidado_automaticamente = models.BooleanField(default=False)
    
    decision_ventas = models.CharField(
        max_length=40,
        choices=DecisionVentas.choices,
        default=DecisionVentas.PENDIENTE
    )

    decision_ventas_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='decisiones_validacion_almacen_ventas'
    )

    fecha_decision_ventas = models.DateTimeField(blank=True, null=True)

    observaciones_ventas = models.TextField(blank=True, null=True)

    requiere_decision_ventas = models.BooleanField(default=False)

    observaciones_almacen = models.TextField(blank=True, null=True)

    validado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="validaciones_requisicion_almacen",
    )

    fecha_validacion = models.DateTimeField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Validación de requisición de almacén"
        verbose_name_plural = "Validaciones de requisiciones de almacén"
        ordering = ["detalle_requisicion__partida"]

    def __str__(self):
        return f"Validación {self.requisicion.folio} - Partida {self.detalle_requisicion.partida}"

    def calcular_faltante(self):
        requerido = self.detalle_requisicion.cantidad_requerida or Decimal("0.00")
        disponible = self.cantidad_disponible_exacta or Decimal("0.00")

        faltante = requerido - disponible

        if faltante < Decimal("0.00"):
            return Decimal("0.00")

        return faltante

    def save(self, *args, **kwargs):
        self.cantidad_faltante = self.calcular_faltante()

        requerida = self.detalle_requisicion.cantidad_requerida or Decimal("0.00")

        if not self.cantidad_requerida:
            self.cantidad_requerida = requerida

        cubierta = self.cantidad_cubierta or Decimal("0.00")

        faltante_compra = requerida - cubierta

        if faltante_compra < Decimal("0.00"):
            faltante_compra = Decimal("0.00")

        self.cantidad_a_comprar = faltante_compra
        self.requiere_abastecimiento = faltante_compra > Decimal("0.00")

        if self.estado == self.EstadoValidacion.ALTERNATIVA_PROPUESTA:
            self.requiere_decision_ventas = True

        if self.estado == self.EstadoValidacion.NO_REGISTRADO:
            self.producto_requiere_alta = True

        if (
            self.estado
            in [
                self.EstadoValidacion.DISPONIBLE_EXACTO,
                self.EstadoValidacion.DISPONIBLE_PARCIAL,
                self.EstadoValidacion.NO_DISPONIBLE,
                self.EstadoValidacion.NO_REGISTRADO,
                self.EstadoValidacion.ALTERNATIVA_PROPUESTA,
                self.EstadoValidacion.ENVIAR_A_COMPRAS,
            ]
            and not self.fecha_validacion
        ):
            self.fecha_validacion = timezone.now()
            
        if self.estado == self.EstadoValidacion.ALTERNATIVA_PROPUESTA:
            if self.decision_ventas == self.DecisionVentas.PENDIENTE:
                self.requiere_decision_ventas = True

        if self.estado == self.EstadoValidacion.DISPONIBLE_EXACTO:
            if self.cantidad_a_comprar <= Decimal('0.00'):
                if self.decision_ventas == self.DecisionVentas.PENDIENTE:
                    self.decision_ventas = self.DecisionVentas.SIN_ACCION
        
        

        super().save(*args, **kwargs)


class SugerenciaTomaExistenciaRequisicion(models.Model):
    class TipoSugerencia(models.TextChoices):
        EXACTO = "EXACTO", "Producto exacto"
        ALTERNATIVA = "ALTERNATIVA", "Producto alternativo"

    validacion = models.ForeignKey(
        ValidacionRequisicionAlmacen,
        on_delete=models.CASCADE,
        related_name="sugerencias_toma",
    )

    existencia = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.CASCADE,
        related_name="sugerencias_toma_requisicion",
    )

    tipo_sugerencia = models.CharField(
        max_length=20, choices=TipoSugerencia.choices, default=TipoSugerencia.EXACTO
    )

    cantidad_disponible_antes = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_sugerida_tomar = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    cantidad_disponible_despues = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Sugerencia de toma de existencia"
        verbose_name_plural = "Sugerencias de toma de existencias"
        ordering = [
            "validacion",
            "tipo_sugerencia",
            "existencia__ubicacion__almacen__empresa",
            "existencia__ubicacion__nombre",
        ]

    def __str__(self):
        return (
            f"{self.validacion.requisicion.folio} - "
            f"{self.existencia.producto.nombre} - "
            f"{self.cantidad_sugerida_tomar}"
        )
