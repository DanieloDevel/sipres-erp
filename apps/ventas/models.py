from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import F, Max
from django.utils import timezone

def condiciones_comerciales_predeterminadas():
    return (
        "Los precios anteriores son expresados en M.N.\n"
        "Los precios anteriores pueden variar sin previo aviso\n"
        "Se requiere el 70% de anticipo y el resto al finalizar instalación.\n"
        "Vigencia de cotización 10 días hábiles\n"
        "Pago de contado / Crédito\n"
        "Cotizó: I.S.C. Jaime Antonio Sánchez Andrade\n"
        "Tiempo de entrega de equipo / material: Programado"
    )

class Cliente(models.Model):

    class TipoCliente(models.TextChoices):
        NUEVO = "NUEVO", "Cliente nuevo"
        FRECUENTE = "FRECUENTE", "Cliente frecuente"
        GOBIERNO = "GOBIERNO", "Gobierno"

    nombre_comercial = models.CharField(max_length=180)
    tipo_cliente = models.CharField(
        max_length=20, choices=TipoCliente.choices, default=TipoCliente.NUEVO
    )

    telefono = models.CharField(max_length=30, blank=True, null=True)
    correo = models.EmailField(blank=True, null=True)

    observaciones = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Cliente"
        verbose_name_plural = "Clientes"
        ordering = ["nombre_comercial"]
        indexes = [
            models.Index(fields=["nombre_comercial"]),
            models.Index(fields=["tipo_cliente"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return self.nombre_comercial

    @property
    def es_gobierno(self):
        return self.tipo_cliente == self.TipoCliente.GOBIERNO

    @property
    def es_frecuente(self):
        return self.tipo_cliente == self.TipoCliente.FRECUENTE

    @property
    def requiere_anticipo_predeterminado(self):
        return self.tipo_cliente == self.TipoCliente.NUEVO


class ContactoCliente(models.Model):
    cliente = models.ForeignKey(
        Cliente, on_delete=models.CASCADE, related_name="contactos"
    )

    nombre = models.CharField(max_length=150)
    puesto = models.CharField(max_length=120, blank=True, null=True)
    telefono = models.CharField(max_length=30, blank=True, null=True)
    correo = models.EmailField(blank=True, null=True)

    principal = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Contacto de cliente"
        verbose_name_plural = "Contactos de cliente"
        ordering = ["cliente__nombre_comercial", "-principal", "nombre"]
        indexes = [
            models.Index(fields=["principal"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return f"{self.nombre} - {self.cliente.nombre_comercial}"


class DireccionCliente(models.Model):

    class TipoDireccion(models.TextChoices):
        SERVICIO = "SERVICIO", "Dirección de servicio"
        FISCAL = "FISCAL", "Dirección fiscal"
        OFICINA = "OFICINA", "Oficina"
        OTRO = "OTRO", "Otro"

    cliente = models.ForeignKey(
        Cliente, on_delete=models.CASCADE, related_name="direcciones"
    )

    tipo = models.CharField(
        max_length=20, choices=TipoDireccion.choices, default=TipoDireccion.SERVICIO
    )

    nombre_referencia = models.CharField(
        max_length=120,
        blank=True,
        null=True,
        help_text="Ej. Matriz, Sucursal Xalapa, Planta 1",
    )

    direccion = models.TextField()
    ciudad = models.CharField(max_length=100, blank=True, null=True)
    estado = models.CharField(max_length=100, blank=True, null=True)
    codigo_postal = models.CharField(max_length=10, blank=True, null=True)

    principal = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Dirección de cliente"
        verbose_name_plural = "Direcciones de cliente"
        ordering = ["cliente__nombre_comercial", "-principal", "tipo"]
        indexes = [
            models.Index(fields=["tipo"]),
            models.Index(fields=["principal"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        referencia = self.nombre_referencia or self.get_tipo_display()
        return f"{referencia} - {self.cliente.nombre_comercial}"


class ClienteFiscal(models.Model):

    class RegimenFiscal(models.TextChoices):
        REGIMEN_GENERAL_PM = "601", "601 - Régimen General de Ley Personas Morales"
        PERSONAS_MORALES_NO_LUCRATIVAS = (
            "603",
            "603 - Personas Morales con Fines no Lucrativos",
        )
        SUELDOS_SALARIOS = (
            "605",
            "605 - Sueldos y Salarios e Ingresos Asimilados a Salarios",
        )
        ARRENDAMIENTO = "606", "606 - Arrendamiento"
        ENAJENACION_BIENES = (
            "607",
            "607 - Régimen de Enajenación o Adquisición de Bienes",
        )
        DEMAS_INGRESOS = "608", "608 - Demás ingresos"
        RESIDENTES_EXTRANJERO = (
            "610",
            "610 - Residentes en el Extranjero sin Establecimiento Permanente en México",
        )
        DIVIDENDOS = "611", "611 - Ingresos por Dividendos"
        ACTIVIDADES_EMPRESARIALES = (
            "612",
            "612 - Personas Físicas con Actividades Empresariales y Profesionales",
        )
        INTERESES = "614", "614 - Ingresos por intereses"
        PREMIOS = "615", "615 - Ingresos por obtención de premios"
        SIN_OBLIGACIONES = "616", "616 - Sin obligaciones fiscales"
        COOPERATIVAS = (
            "620",
            "620 - Sociedades Cooperativas de Producción que optan por diferir sus ingresos",
        )
        INCORPORACION_FISCAL = "621", "621 - Incorporación Fiscal"
        AGRICOLAS_GANADERAS = (
            "622",
            "622 - Actividades Agrícolas, Ganaderas, Silvícolas y Pesqueras",
        )
        GRUPOS_SOCIEDADES = "623", "623 - Opcional para Grupos de Sociedades"
        COORDINADOS = "624", "624 - Coordinados"
        PLATAFORMAS_TECNOLOGICAS = (
            "625",
            "625 - Actividades Empresariales con ingresos a través de Plataformas Tecnológicas",
        )
        RESICO = "626", "626 - Régimen Simplificado de Confianza"

    cliente = models.OneToOneField(
        Cliente, on_delete=models.CASCADE, related_name="datos_fiscales"
    )

    rfc = models.CharField(max_length=13)
    razon_social = models.CharField(max_length=220)
    regimen_fiscal = models.CharField(max_length=120, choices=RegimenFiscal.choices)
    codigo_postal_fiscal = models.CharField(max_length=10)

    domicilio_fiscal = models.TextField(blank=True, null=True)
    correo_facturacion = models.EmailField(blank=True, null=True)

    constancia_situacion_fiscal = models.FileField(
        upload_to="ventas/clientes/constancias/", blank=True, null=True
    )

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Dato fiscal de cliente"
        verbose_name_plural = "Datos fiscales de clientes"
        ordering = ["razon_social"]
        indexes = [
            models.Index(fields=["rfc"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return f"{self.razon_social} - {self.rfc}"

    def save(self, *args, **kwargs):
        if self.rfc:
            self.rfc = self.rfc.upper().strip()

        super().save(*args, **kwargs)


class ClaveSAT(models.Model):
    clave = models.CharField(max_length=20, unique=True)
    descripcion = models.TextField()

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Clave SAT"
        verbose_name_plural = "Claves SAT"
        ordering = ["clave"]
        indexes = [
            models.Index(fields=["clave"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return f"{self.clave} - {self.descripcion}"

    def save(self, *args, **kwargs):
        if self.clave:
            self.clave = self.clave.strip()

        super().save(*args, **kwargs)

class CatalogoClaveSAT(models.Model):
    clave = models.CharField(
        max_length=8,
        unique=True,
        db_index=True,
    )

    descripcion = models.TextField()

    palabras_similares = models.TextField(
        blank=True,
        null=True,
    )

    fecha_inicio_vigencia = models.DateField(
        blank=True,
        null=True,
    )

    fecha_fin_vigencia = models.DateField(
        blank=True,
        null=True,
    )

    incluir_iva_trasladado = models.CharField(
        max_length=20,
        blank=True,
        null=True,
    )

    incluir_ieps_trasladado = models.CharField(
        max_length=20,
        blank=True,
        null=True,
    )

    complemento = models.TextField(
        blank=True,
        null=True,
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Clave SAT de catálogo"
        verbose_name_plural = "Catálogo oficial de claves SAT"
        ordering = ["clave"]
        indexes = [
            models.Index(fields=["clave"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return f"{self.clave} - {self.descripcion}"
    
class AprendizajeClaveSAT(models.Model):
    termino_busqueda = models.CharField(
        max_length=255,
        verbose_name="Término de búsqueda",
    )

    termino_normalizado = models.CharField(
        max_length=255,
        db_index=True,
        verbose_name="Término normalizado",
    )

    clave = models.CharField(
        max_length=8,
        db_index=True,
        verbose_name="Clave SAT confirmada",
    )

    descripcion = models.TextField(
        blank=True,
        verbose_name="Descripción SAT",
    )

    veces_confirmada = models.PositiveIntegerField(
        default=1,
        verbose_name="Veces confirmada",
    )

    producto_cotizable = models.ForeignKey(
        "ProductoCotizable",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="aprendizajes_clave_sat",
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    actualizado_en = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Aprendizaje de clave SAT"
        verbose_name_plural = "Aprendizajes de claves SAT"
        ordering = [
            "-veces_confirmada",
            "-actualizado_en",
        ]

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "termino_normalizado",
                    "clave",
                ],
                name="unique_aprendizaje_termino_clave_sat",
            )
        ]

    def __str__(self):
        return (
            f"{self.termino_busqueda} "
            f"→ {self.clave}"
        )

class UnidadSAT(models.Model):
    clave = models.CharField(max_length=20, unique=True)
    descripcion = models.CharField(max_length=180)

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Unidad SAT"
        verbose_name_plural = "Unidades SAT"
        ordering = ["clave"]
        indexes = [
            models.Index(fields=["clave"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return f"{self.clave} - {self.descripcion}"

    def save(self, *args, **kwargs):
        if self.clave:
            self.clave = self.clave.upper().strip()

        super().save(*args, **kwargs)


class ProductoCotizable(models.Model):

    class TipoConcepto(models.TextChoices):
        PRODUCTO = "PRODUCTO", "Producto"
        MATERIAL = "MATERIAL", "Material"
        EQUIPO = "EQUIPO", "Equipo"
        SERVICIO = "SERVICIO", "Servicio"
        MANO_OBRA = "MANO_OBRA", "Mano de obra"
        PAQUETE = "PAQUETE", "Paquete"
        MISCELANEO = "MISCELANEO", "Misceláneo"
        OTRO = "OTRO", "Otro"

    codigo_interno = models.CharField(
        max_length=50,
        unique=True,
        blank=True,
        null=True,
        help_text="Código interno para búsqueda rápida.",
    )

    nombre = models.CharField(
        max_length=180, help_text="Nombre corto del producto o servicio."
    )

    descripcion_cotizacion = models.TextField(
        help_text="Descripción formal que aparecerá en la cotización."
    )

    descripcion_interna = models.TextField(
        blank=True,
        null=True,
        help_text="Notas internas para ventas o dirección. No aparece al cliente.",
    )

    tipo = models.CharField(
        max_length=20, choices=TipoConcepto.choices, default=TipoConcepto.MATERIAL
    )

    unidad_cotizacion = models.CharField(
        max_length=30,
        default="PZA",
        help_text="Unidad visible en cotización: PZA, MTS, SERV, LOTE, ML, etc.",
    )

    clave_sat = models.ForeignKey(
        ClaveSAT,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="productos",
    )

    unidad_sat = models.ForeignKey(
        UnidadSAT,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="productos",
    )
    
    producto_almacen_relacionado = models.ForeignKey(
        "almacen.ProductoAlmacen",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="productos_cotizables_ventas",
        help_text=(
            "Producto real de almacén relacionado con este producto cotizable. "
            "Se usa para validar existencia automáticamente."
        ),
    )

    marca = models.CharField(max_length=120, blank=True, null=True)
    modelo = models.CharField(max_length=120, blank=True, null=True)
    medida = models.CharField(max_length=120, blank=True, null=True)
    peso = models.CharField(max_length=80, blank=True, null=True)

    especificaciones = models.TextField(
        blank=True,
        null=True,
        help_text="Características técnicas, capacidad, color, material, etc.",
    )

    imagen = models.ImageField(
        upload_to="ventas/catalogo/productos/", blank=True, null=True
    )

    mostrar_imagen_cotizacion = models.BooleanField(
        default=True,
        help_text="Permite mostrar la imagen en cotizaciones internas o para cliente.",
    )

    margen_predeterminado = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("35.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    requiere_actualizacion_precio = models.BooleanField(
        default=False,
        help_text="Marcar cuando el precio deba revisarse antes de cotizar.",
    )

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Producto o servicio cotizable"
        verbose_name_plural = "Productos y servicios cotizables"
        ordering = ["nombre"]
        indexes = [
            models.Index(fields=["nombre"]),
            models.Index(fields=["codigo_interno"]),
            models.Index(fields=["tipo"]),
            models.Index(fields=["unidad_cotizacion"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return self.nombre

    @property
    def imagen_url_protegida(self):
        from apps.ventas.services.media_cotizaciones import url_imagen_protegida

        return url_imagen_protegida(self.imagen)

    @property
    def es_servicio(self):
        return self.tipo in [
            self.TipoConcepto.SERVICIO,
            self.TipoConcepto.MANO_OBRA,
        ]

    @property
    def precio_vigente(self):
        return (
            self.precios.filter(activo=True, vigente=True)
            .order_by("-fecha_vigencia", "-creado_en")
            .first()
        )

    @property
    def costo_vigente(self):
        precio = self.precio_vigente

        if precio:
            return precio.costo

        return Decimal("0.00")

    @property
    def precio_unitario_vigente(self):
        precio = self.precio_vigente

        if precio:
            return precio.precio_unitario

        return Decimal("0.00")

    @property
    def moneda_vigente(self):
        precio = self.precio_vigente

        if precio:
            return precio.moneda

        return "MXN"

    @property
    def clave_sat_texto(self):
        if self.clave_sat:
            return self.clave_sat.clave

        return ""

    @property
    def unidad_sat_texto(self):
        if self.unidad_sat:
            return self.unidad_sat.clave

        return ""


class PrecioProductoCotizable(models.Model):

    class Moneda(models.TextChoices):
        MXN = "MXN", "MXN - Peso mexicano"
        USD = "USD", "USD - Dólar estadounidense"

    producto = models.ForeignKey(
        ProductoCotizable, on_delete=models.CASCADE, related_name="precios"
    )

    costo = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Costo interno estimado o costo de compra.",
    )

    precio_unitario = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Precio unitario de venta para cotización.",
    )

    moneda = models.CharField(max_length=5, choices=Moneda.choices, default=Moneda.MXN)

    proveedor_referencia = models.CharField(
        max_length=180,
        blank=True,
        null=True,
        help_text="Proveedor, marca, tienda o referencia de compra.",
    )

    url_referencia = models.URLField(
        blank=True, null=True, help_text="Liga de referencia del producto o proveedor."
    )

    fecha_vigencia = models.DateField(
        default=timezone.localdate,
        help_text="Fecha desde la cual se considera vigente este precio.",
    )

    vigente = models.BooleanField(default=True)

    observaciones = models.TextField(blank=True, null=True)

    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="precios_productos_actualizados",
    )

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Precio de producto cotizable"
        verbose_name_plural = "Precios de productos cotizables"
        ordering = ["producto__nombre", "-fecha_vigencia", "-creado_en"]
        indexes = [
            models.Index(fields=["vigente"]),
            models.Index(fields=["activo"]),
            models.Index(fields=["fecha_vigencia"]),
            models.Index(fields=["moneda"]),
        ]

    def __str__(self):
        return f"{self.producto.nombre} - {self.moneda} ${self.precio_unitario}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        if self.vigente:
            PrecioProductoCotizable.objects.filter(
                producto=self.producto, vigente=True
            ).exclude(pk=self.pk).update(vigente=False)


class ExpedienteServicio(models.Model):

    class OrigenSolicitud(models.TextChoices):
        CORREO = "CORREO", "Correo"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        LLAMADA = "LLAMADA", "Llamada"
        DOCUMENTO_FORMAL = "DOCUMENTO_FORMAL", "Documento formal"
        VISITA_CLIENTE_GDS = (
            "VISITA_CLIENTE_GDS",
            "Cliente visitó las oficinas de GDS",
        )
        VISITA_GDS_CLIENTE = (
            "VISITA_GDS_CLIENTE",
            "Personal de GDS visitó el sitio del cliente",
        )
        VISITA = "VISITA", "Visita (registro histórico sin especificar)"
        OTRO = "OTRO", "Otro"

    class EstadoExpediente(models.TextChoices):
        SOLICITUD_RECIBIDA = "SOLICITUD_RECIBIDA", "Solicitud recibida"
        REQUIERE_SITE_SURVEY = "REQUIERE_SITE_SURVEY", "Requiere Site Survey"
        SITE_SURVEY_EN_PROCESO = "SITE_SURVEY_EN_PROCESO", "Site Survey en proceso"
        SITE_SURVEY_VALIDADO = "SITE_SURVEY_VALIDADO", "Site Survey validado"
        LISTO_PARA_COTIZAR = "LISTO_PARA_COTIZAR", "Listo para cotizar"
        COTIZADO = "COTIZADO", "Cotizado"
        COTIZACION_ACEPTADA = "COTIZACION_ACEPTADA", "Cotización aceptada"
        CANCELADO = "CANCELADO", "Cancelado"
        CERRADO = "CERRADO", "Cerrado"
        PENDIENTE_ANTICIPO = (
            "PENDIENTE_ANTICIPO",
            "Pendiente de anticipo / condición de pago",
        )
        ANTICIPO_RECIBIDO = "ANTICIPO_RECIBIDO", "Anticipo recibido"
        LISTO_PARA_OPERACION = "LISTO_PARA_OPERACION", "Listo para operación"
        PENDIENTE_VALIDACION_MATERIAL = (
            "PENDIENTE_VALIDACION_MATERIAL",
            "Pendiente de validación de material",
        )

    folio = models.CharField(max_length=40, unique=True, blank=True, null=True)

    consecutivo = models.PositiveIntegerField(unique=True, blank=True, null=True)

    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name="expedientes"
    )

    contacto = models.ForeignKey(
        ContactoCliente,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="expedientes",
    )

    direccion_servicio = models.ForeignKey(
        DireccionCliente,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="expedientes",
    )

    telefono_contacto = models.CharField(max_length=30, blank=True, null=True)
    correo_contacto = models.EmailField(blank=True, null=True)

    origen_solicitud = models.CharField(
        max_length=30, choices=OrigenSolicitud.choices, default=OrigenSolicitud.WHATSAPP
    )

    descripcion_solicitud = models.TextField()

    documento_requerimientos = models.FileField(
        upload_to="ventas/expedientes/requerimientos/", blank=True, null=True
    )

    requiere_site_survey = models.BooleanField(default=True)

    site_survey_externo_id = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        help_text="ID del Site Survey generado en el sistema externo.",
    )

    site_survey_estado = models.CharField(max_length=80, blank=True, null=True)

    estado = models.CharField(
        max_length=40,
        choices=EstadoExpediente.choices,
        default=EstadoExpediente.SOLICITUD_RECIBIDA,
    )

    responsable_ventas = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="expedientes_ventas_responsable",
    )

    cotizador_responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="expedientes_como_cotizador",
    )

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="expedientes_ventas_creados",
    )

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Expediente de servicio"
        verbose_name_plural = "Expedientes de servicio"
        ordering = ["-creado_en", "-id"]
        indexes = [
            models.Index(fields=["folio"]),
            models.Index(fields=["estado"]),
            models.Index(fields=["activo"]),
            models.Index(fields=["creado_en"]),
        ]

    def __str__(self):
        return f"{self.folio} - {self.cliente.nombre_comercial}"

    @classmethod
    def obtener_siguiente_consecutivo(cls):
        maximo = (
            cls.objects.aggregate(max_consecutivo=Max("consecutivo"))["max_consecutivo"]
            or 0
        )

        return maximo + 1

    def generar_folio(self):
        anio = timezone.now().year
        return f"EXP-{anio}-{self.consecutivo:05d}"

    def save(self, *args, **kwargs):
        if not self.consecutivo:
            self.consecutivo = self.obtener_siguiente_consecutivo()

        if not self.folio:
            self.folio = self.generar_folio()

        super().save(*args, **kwargs)


class ReglaSugerenciaServicio(models.Model):
    nombre = models.CharField(
        max_length=180, help_text="Nombre interno de la regla de sugerencia."
    )

    descripcion = models.TextField(
        blank=True, null=True, help_text="Explicación de cuándo aplica esta sugerencia."
    )

    servicio_sugerido = models.ForeignKey(
        ProductoCotizable,
        on_delete=models.PROTECT,
        related_name="reglas_como_servicio_sugerido",
        help_text="Servicio que se sugerirá al detectar los productos configurados.",
    )

    productos_detonadores = models.ManyToManyField(
        ProductoCotizable,
        related_name="reglas_como_producto_detonador",
        help_text="Productos que activan la sugerencia del servicio.",
    )

    cantidad_minima_coincidencias = models.PositiveSmallIntegerField(
        default=1,
        help_text="Cantidad mínima de productos detonadores que deben aparecer en la cotización.",
    )

    prioridad = models.PositiveSmallIntegerField(
        default=1,
        help_text="Entre mayor sea el número, más arriba aparecerá la sugerencia.",
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Regla de sugerencia de servicio"
        verbose_name_plural = "Reglas de sugerencia de servicios"
        ordering = ["-prioridad", "nombre"]

    def __str__(self):
        return self.nombre


class SugerenciaServicioIgnorada(models.Model):
    cotizacion = models.ForeignKey(
        "Cotizacion", on_delete=models.CASCADE, related_name="sugerencias_ignoradas"
    )

    regla = models.ForeignKey(
        ReglaSugerenciaServicio,
        on_delete=models.CASCADE,
        related_name="sugerencias_ignoradas",
    )

    ignorada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="sugerencias_servicio_ignoradas",
    )

    motivo = models.CharField(max_length=255, blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Sugerencia de servicio ignorada"
        verbose_name_plural = "Sugerencias de servicios ignoradas"
        unique_together = ("cotizacion", "regla")
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.cotizacion} - {self.regla}"


class Cotizacion(models.Model):

    class TipoCotizacion(models.TextChoices):
        NORMAL = "NORMAL", "Normal"
        ADICIONAL = "ADICIONAL", "Adicional posterior al servicio"

    CONSECUTIVO_INICIAL = 9472
    
    CONDICIONES_COMERCIALES_PREDETERMINADAS = (
        "Los precios anteriores son expresados en M.N.\n"
        "Los precios anteriores pueden variar sin previo aviso.\n"
        "Se requiere el 70% de anticipo y el resto al finalizar instalación.\n"
        "Vigencia de cotización {vigencia} días hábiles\n"
        "Pago de contado / Crédito\n"
        "Cotizó: I.S.C. Jaime Antonio Sánchez Andrade\n"
        "Tiempo de entrega de equipo / material: {tiempo_entrega}"
    )

    class TipoFormato(models.TextChoices):
        PUBLICO_GENERAL = "PUBLICO_GENERAL", "Público general"
        PUBLICO_GENERAL_NOTA = "PUBLICO_GENERAL_NOTA", "Público general - Nota"
        GOBIERNO = "GOBIERNO", "Gobierno"
        GOBIERNO_NOTA = "GOBIERNO_NOTA", "Gobierno - Nota"

    class EstadoCotizacion(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        EN_REVISION_VENTAS = "EN_REVISION_VENTAS", "En revisión de Ventas"
        EN_REVISION_PROYECTOS = "EN_REVISION_PROYECTOS", "En revisión de Proyectos"
        EN_REVISION_DIRECCION = "EN_REVISION_DIRECCION", "En revisión de Dirección"
        CORRECCION_SOLICITADA = "CORRECCION_SOLICITADA", "Corrección solicitada"
        APROBADA = "APROBADA", "Aprobada"
        ENVIADA_CLIENTE = "ENVIADA_CLIENTE", "Enviada al cliente"
        ACEPTADA = "ACEPTADA", "Aceptada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        CANCELADA = "CANCELADA", "Cancelada"

    class CondicionPago(models.TextChoices):
        ANTICIPO_70 = "ANTICIPO_70", "70% anticipo y resto al finalizar"
        CONTADO = "CONTADO", "Contado"
        CREDITO_30_DIAS = "CREDITO_30_DIAS", "Crédito 30 días"
        OTRO = "OTRO", "Otro"

    class EstadoEnvio(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Listo para enviar"
        PREPARADO_WHATSAPP = "PREPARADO_WHATSAPP", "WhatsApp preparado"
        PREPARADO_CORREO = "PREPARADO_CORREO", "Correo preparado"
        ENVIADA_WHATSAPP = "ENVIADA_WHATSAPP", "Enviada por WhatsApp"
        ENVIADA_CORREO = "ENVIADA_CORREO", "Enviada por correo"
        IMPRESA = "IMPRESA", "Impresa"
        REENVIADA = "REENVIADA", "Reenviada"
        ERROR_ENVIO = "ERROR_ENVIO", "Error de envío"

    class MedioEnvio(models.TextChoices):
        SIN_MEDIO = "SIN_MEDIO", "Sin medio"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        CORREO = "CORREO", "Correo"
        IMPRESO = "IMPRESO", "Impreso"

    class Membrete(models.TextChoices):
        GDS = "GDS", "GDS"
        OSFRA = "OSFRA", "OSFRA"

    folio = models.CharField(max_length=60, unique=True, blank=True, null=True)

    consecutivo = models.PositiveIntegerField(blank=True, null=True)

    version = models.PositiveIntegerField(default=1)

    tipo_cotizacion = models.CharField(
        max_length=20, choices=TipoCotizacion.choices, default=TipoCotizacion.NORMAL
    )
    cotizacion_original = models.ForeignKey(
        "self", on_delete=models.PROTECT, related_name="cotizaciones_adicionales",
        blank=True, null=True,
    )

    expediente = models.ForeignKey(
        ExpedienteServicio, on_delete=models.PROTECT, related_name="cotizaciones"
    )

    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name="cotizaciones"
    )

    tipo_formato = models.CharField(
        max_length=30, choices=TipoFormato.choices, default=TipoFormato.PUBLICO_GENERAL
    )

    membrete = models.CharField(
        max_length=10,
        choices=Membrete.choices,
        default=Membrete.GDS,
        help_text="Identidad gráfica utilizada al generar esta cotización.",
    )

    condicion_pago = models.CharField(
        max_length=30, choices=CondicionPago.choices, default=CondicionPago.ANTICIPO_70
    )

    asunto = models.CharField(max_length=250)
    fecha = models.DateField(default=timezone.now)

    porcentaje_ganancia = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("35.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    iva_porcentaje = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("16.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    costo_total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )

    subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )

    iva = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))

    total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )

    ganancia_total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )

    vigencia_dias_habiles = models.PositiveIntegerField(default=10)
    tiempo_entrega = models.CharField(max_length=150, blank=True, null=True)
    
    condiciones_comerciales = models.TextField(
        blank=True,
        default=condiciones_comerciales_predeterminadas,
        help_text=(
            "Condiciones comerciales impresas en la cotización. "
            "Se cargan automáticamente y pueden personalizarse para esta cotización."
        ),
    )

    observaciones_internas = models.TextField(blank=True, null=True)
    observaciones_direccion = models.TextField(blank=True, null=True)
    
        # Control de validación previa al envío a Dirección
    validada = models.BooleanField(
        default=False,
        help_text=(
            "Indica que la cotización pasó la validación comercial "
            "antes de enviarse a Dirección."
        ),
    )

    validada_en = models.DateTimeField(
        blank=True,
        null=True,
    )

    validada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cotizaciones_validadas",
    )

    resultado_validacion = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Último resultado generado por el motor de validación "
            "de la cotización."
        ),
    )

    duplicados_aceptados = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            "Firmas de grupos de partidas duplicadas que fueron "
            "revisados y aceptados por el cotizador."
        ),
    )

    estado = models.CharField(
        max_length=40,
        choices=EstadoCotizacion.choices,
        default=EstadoCotizacion.BORRADOR,
    )
    estado_envio = models.CharField(
        max_length=30, choices=EstadoEnvio.choices, default=EstadoEnvio.PENDIENTE
    )

    medio_envio = models.CharField(
        max_length=20, choices=MedioEnvio.choices, default=MedioEnvio.SIN_MEDIO
    )

    enviada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cotizaciones_enviadas",
    )

    fecha_envio = models.DateTimeField(blank=True, null=True)

    enviada_proyectos_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cotizaciones_entregadas_proyectos",
    )
    fecha_envio_proyectos = models.DateTimeField(blank=True, null=True)

    observaciones_envio = models.TextField(blank=True, null=True)

    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cotizaciones_creadas",
    )

    aprobada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cotizaciones_aprobadas",
    )

    fecha_aprobacion = models.DateTimeField(blank=True, null=True)

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Cotización"
        verbose_name_plural = "Cotizaciones"
        ordering = ["-creado_en", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["consecutivo", "version"],
                name="unique_cotizacion_consecutivo_version",
            )
        ]
        indexes = [
            models.Index(fields=["folio"]),
            models.Index(fields=["estado"]),
            models.Index(fields=["tipo_formato"]),
            models.Index(fields=["activo"]),
            models.Index(fields=["creado_en"]),
        ]

    def __str__(self):
        return self.folio or f"Cotización {self.id}"

    @classmethod
    def obtener_siguiente_consecutivo(cls):
        from .services.folios_cotizacion import asignar_consecutivo_nuevo

        return asignar_consecutivo_nuevo(cls)

    def generar_folio(self):
        folio_base = self._folio_base_desde_registro() or (
            f"GDS/XAL-{self.consecutivo:05d}"
        )

        if self.version and self.version > 1:
            return f"{folio_base}-V{self.version}"

        return folio_base

    @property
    def folio_base(self):
        if not self.consecutivo:
            return ""

        return self._folio_base_desde_registro() or f"GDS/XAL-{self.consecutivo:05d}"

    @property
    def folio_presentacion(self):
        """Folio visible; conserva el legado cuando no existe registro central."""
        if not self.consecutivo:
            return self.folio or ""
        return self.generar_folio()

    def _folio_base_desde_registro(self):
        if not self.consecutivo:
            return ""

        registro = None
        if (self.version or 1) == 1:
            try:
                registro = self.registro_folio
            except RegistroFolioCotizacion.DoesNotExist:
                registro = None
        else:
            registro = getattr(self, "_registro_folio_base_presentacion", None)
            if registro is None and not getattr(self, "_folio_base_precargado_selector", False):
                registro = (
                    RegistroFolioCotizacion.objects.select_related("serie_folio")
                    .filter(
                        cotizacion__consecutivo=self.consecutivo,
                        cotizacion__version=1,
                    )
                    .first()
                )
                self._registro_folio_base_presentacion = registro

        if not registro:
            return ""
        return registro.serie_folio.formar_folio(self.consecutivo)

    @property
    def incluye_instalacion(self):
        return self.tipo_formato in [
            self.TipoFormato.PUBLICO_GENERAL,
            self.TipoFormato.GOBIERNO,
        ]

    @property
    def es_gobierno(self):
        return self.tipo_formato in [
            self.TipoFormato.GOBIERNO,
            self.TipoFormato.GOBIERNO_NOTA,
        ]

    @property
    def es_nota(self):
        return self.tipo_formato in [
            self.TipoFormato.PUBLICO_GENERAL_NOTA,
            self.TipoFormato.GOBIERNO_NOTA,
        ]

    def recalcular_totales(self, guardar=True):
        detalles = self.detalles.filter(activo=True)

        costo_total = Decimal("0.00")
        subtotal = Decimal("0.00")

        for detalle in detalles:
            cantidad = detalle.cantidad or Decimal("0.00")
            costo_unitario = detalle.costo_unitario or Decimal("0.00")
            importe = detalle.importe or Decimal("0.00")

            costo_total += cantidad * costo_unitario
            subtotal += importe

        costo_total = costo_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal = subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        iva = (subtotal * (self.iva_porcentaje / Decimal("100.00"))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total = (subtotal + iva).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # La utilidad comercial se mide antes de impuestos. El IVA cobrado al
        # cliente no es ingreso ni el IVA hipotético del costo es costo directo.
        ganancia_total = (subtotal - costo_total).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        self.costo_total = costo_total
        self.subtotal = subtotal
        self.iva = iva
        self.total = total
        self.ganancia_total = ganancia_total

        if guardar:
            self.save(
                update_fields=[
                    "costo_total",
                    "subtotal",
                    "iva",
                    "total",
                    "ganancia_total",
                    "actualizado_en",
                ]
            )
            
    def reenumerar_partidas(self):
        """
        Reasigna números consecutivos a las partidas activas:
        1, 2, 3, 4...
        """
        detalles = list(
            self.detalles.filter(activo=True).order_by(
                "partida",
                "id",
            )
        )

        detalles_modificados = []

        for nuevo_numero, detalle in enumerate(detalles, start=1):
            if detalle.partida != nuevo_numero:
                detalle.partida = nuevo_numero
                detalles_modificados.append(detalle)

        if detalles_modificados:
            self.detalles.model.objects.bulk_update(
                detalles_modificados,
                ["partida"],
            )

        return len(detalles_modificados)

    @property
    def iva_costo_total(self):
        costo = self.costo_total or Decimal("0.00")
        iva_porcentaje = self.iva_porcentaje or Decimal("16.00")

        return costo * (iva_porcentaje / Decimal("100.00"))

    @property
    def total_costo_con_iva(self):
        costo = self.costo_total or Decimal("0.00")

        return costo + self.iva_costo_total

    @property
    def ganancia_total_con_iva(self):
        # Alias conservado para plantillas/integraciones antiguas. Ya no mezcla
        # IVA de venta con costos: la utilidad estimada siempre es antes de IVA.
        return self.ganancia_total or Decimal("0.00")

    @property
    def recargo_sobre_costo(self):
        costo = self.costo_total or Decimal("0.00")
        if costo <= 0:
            return None
        return ((self.ganancia_total or Decimal("0.00")) / costo * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    @property
    def margen_bruto_sobre_venta(self):
        subtotal = self.subtotal or Decimal("0.00")
        if subtotal <= 0:
            return None
        return ((self.ganancia_total or Decimal("0.00")) / subtotal * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    @property
    def costos_directos_incompletos(self):
        return self.detalles.filter(
            activo=True,
            tipo__in=[
                CotizacionDetalle.TipoConcepto.SERVICIO,
                CotizacionDetalle.TipoConcepto.MANO_OBRA,
            ],
            costo_unitario=Decimal("0.00"),
            precio_unitario__gt=Decimal("0.00"),
        ).exists()
    
    @property
    def condiciones_comerciales_documento(self):
        plantilla = (
            self.condiciones_comerciales
            or self.CONDICIONES_COMERCIALES_PREDETERMINADAS
        )

        vigencia = self.vigencia_dias_habiles or 10
        tiempo_entrega = (
            (self.tiempo_entrega or "").strip()
            or "Programado"
        )

        try:
            return plantilla.format(
                vigencia=vigencia,
                tiempo_entrega=tiempo_entrega,
            )
        except (KeyError, ValueError):
            # Si en el futuro alguien edita las condiciones desde
            # el engrane y elimina/modifica los placeholders,
            # se respeta el texto personalizado.
            return plantilla
        
    
    def invalidar_validacion(self):
        """
        Invalida el resultado de validación cuando cambia información
        comercial o alguna partida de la cotización.

        Se usa QuerySet.update() para evitar ejecutar save() de Cotizacion
        y no interferir con el proceso que marca una cotización como validada.
        """
        if not self.pk:
            return

        self.__class__.objects.filter(
            pk=self.pk
        ).update(
            validada=False,
            validada_en=None,
            validada_por=None,
            resultado_validacion={},
        )

        # Mantener sincronizada también la instancia en memoria.
        self.validada = False
        self.validada_en = None
        self.validada_por = None
        self.resultado_validacion = {}
    
    def save(self, *args, **kwargs):
        es_nueva = self._state.adding
        if not self.consecutivo:
            self.consecutivo = self.obtener_siguiente_consecutivo()

        if not self.version:
            self.version = 1

        if es_nueva:
            from .services.folios_cotizacion import validar_cotizacion_nueva

            validar_cotizacion_nueva(self)

        self.folio = self.generar_folio()

        if self.cliente and self.cliente.es_gobierno:
            self.condicion_pago = self.CondicionPago.CREDITO_30_DIAS

        super().save(*args, **kwargs)


class SerieFolioCotizacion(models.Model):
    """Secuencia conciliada y bloqueable para una serie comercial."""

    clave = models.CharField(max_length=40, unique=True)
    serie = models.CharField(max_length=20)
    sucursal = models.CharField(max_length=20)
    prefijo = models.CharField(max_length=40)
    ancho_numerico = models.PositiveSmallIntegerField(default=5)
    siguiente_consecutivo = models.PositiveIntegerField()
    ultimo_consecutivo_protegido = models.PositiveIntegerField(
        blank=True,
        null=True,
        help_text=(
            "Último número cubierto por la conciliación física. El rango no "
            "crea registros históricos ni puede volver a asignarse."
        ),
    )
    conciliada = models.BooleanField(default=False)
    confirmacion_administrativa = models.BooleanField(default=False)
    observaciones_conciliacion = models.TextField(blank=True)
    conciliada_en = models.DateTimeField(blank=True, null=True)
    conciliada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="series_folio_cotizacion_conciliadas",
    )
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Serie de folios de cotización"
        verbose_name_plural = "Series de folios de cotización"
        constraints = [
            models.UniqueConstraint(
                fields=["serie", "sucursal"],
                name="unique_serie_sucursal_folio_cotizacion",
            ),
            models.CheckConstraint(
                condition=models.Q(siguiente_consecutivo__gt=0),
                name="serie_folio_siguiente_positivo",
            ),
            models.CheckConstraint(
                condition=models.Q(ancho_numerico__gt=0),
                name="serie_folio_ancho_positivo",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(ultimo_consecutivo_protegido__isnull=True)
                    | models.Q(ultimo_consecutivo_protegido__gt=0)
                ),
                name="serie_folio_corte_positivo",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(ultimo_consecutivo_protegido__isnull=True)
                    | models.Q(
                        siguiente_consecutivo__gt=F("ultimo_consecutivo_protegido")
                    )
                ),
                name="serie_folio_siguiente_mayor_corte",
            ),
        ]

    def __str__(self):
        return self.clave

    def formar_folio(self, consecutivo):
        return f"{self.prefijo}{int(consecutivo):0{self.ancho_numerico}d}"

    def save(self, *args, **kwargs):
        if self.pk:
            anterior = type(self).objects.get(pk=self.pk)
            if (
                anterior.ultimo_consecutivo_protegido is not None
                and (
                    self.ultimo_consecutivo_protegido is None
                    or self.ultimo_consecutivo_protegido
                    < anterior.ultimo_consecutivo_protegido
                )
            ):
                raise ValidationError("El punto de corte histórico no puede reducirse.")
            if anterior.confirmacion_administrativa:
                if not self.confirmacion_administrativa or not self.conciliada:
                    raise ValidationError(
                        "Una conciliación confirmada no puede deshabilitarse con una escritura ordinaria."
                    )
                identidad = ("clave", "serie", "sucursal", "prefijo", "ancho_numerico")
                if any(getattr(anterior, campo) != getattr(self, campo) for campo in identidad):
                    raise ValidationError("La identidad de una serie conciliada es inmutable.")
        if self.confirmacion_administrativa:
            if not self.conciliada or self.ultimo_consecutivo_protegido is None:
                raise ValidationError("La confirmación requiere un corte conciliado explícito.")
            if self.siguiente_consecutivo <= self.ultimo_consecutivo_protegido:
                raise ValidationError("El siguiente consecutivo debe ser posterior al corte.")
        return super().save(*args, **kwargs)


class RegistroFolioCotizacionQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError(
            "Los folios no pueden modificarse con QuerySet.update(); usa el servicio central."
        )


class RegistroFolioCotizacionManager(models.Manager.from_queryset(
    RegistroFolioCotizacionQuerySet
)):
    def bulk_create(self, *args, **kwargs):
        raise ValidationError(
            "Los folios no pueden crearse con bulk_create(); usa el servicio central."
        )

    def bulk_update(self, *args, **kwargs):
        raise ValidationError(
            "Los folios no pueden modificarse con bulk_update(); usa el servicio central."
        )


class RegistroFolioCotizacion(models.Model):
    class Origen(models.TextChoices):
        EXCEL_MANUAL = "EXCEL_MANUAL", "Excel / manual"
        SIPRES = "SIPRES", "SiPREs"

    class Estado(models.TextChoices):
        RESERVADO = "RESERVADO", "Reservado"
        UTILIZADO = "UTILIZADO", "Utilizado"
        CANCELADO = "CANCELADO", "Cancelado"

    serie_folio = models.ForeignKey(
        SerieFolioCotizacion,
        on_delete=models.PROTECT,
        related_name="registros",
    )
    serie = models.CharField(max_length=20)
    sucursal = models.CharField(max_length=20)
    consecutivo = models.PositiveIntegerField()
    folio = models.CharField(max_length=80, unique=True)
    descripcion = models.CharField(max_length=250)
    origen = models.CharField(max_length=20, choices=Origen.choices)
    estado = models.CharField(max_length=20, choices=Estado.choices)
    es_historico = models.BooleanField(default=False)
    cotizador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="folios_cotizacion_asignados",
    )
    asignado_en = models.DateTimeField(default=timezone.now)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="folios_cotizacion_registrados",
    )
    expediente = models.ForeignKey(
        "ExpedienteServicio",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="registros_folio_cotizacion",
    )
    cotizacion = models.OneToOneField(
        "Cotizacion",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="registro_folio",
    )
    utilizado_en = models.DateTimeField(blank=True, null=True)
    cancelado_en = models.DateTimeField(blank=True, null=True)
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    objects = RegistroFolioCotizacionManager()

    class Meta:
        verbose_name = "Registro de folio de cotización"
        verbose_name_plural = "Registro de folios de cotización"
        ordering = ["-consecutivo", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["serie", "sucursal", "consecutivo"],
                name="unique_registro_serie_sucursal_consecutivo",
            ),
            models.CheckConstraint(
                condition=models.Q(consecutivo__gt=0),
                name="registro_folio_consecutivo_positivo",
            ),
        ]
        indexes = [
            models.Index(fields=["origen", "estado"]),
            models.Index(fields=["asignado_en"]),
            models.Index(fields=["es_historico"]),
        ]

    def __str__(self):
        return self.folio

    def save(self, *args, **kwargs):
        if self.serie_folio_id:
            serie = self.serie_folio
            if self.serie != serie.serie or self.sucursal != serie.sucursal:
                raise ValidationError("La serie y sucursal no corresponden al registro.")
            if self.consecutivo and self.folio != serie.formar_folio(self.consecutivo):
                raise ValidationError("El folio no corresponde a su consecutivo y serie.")
        if self.pk:
            anterior = type(self).objects.get(pk=self.pk)
            inmutables = (
                "serie_folio_id", "serie", "sucursal", "consecutivo", "folio",
                "origen", "es_historico", "registrado_por_id", "asignado_en",
            )
            if any(getattr(anterior, campo) != getattr(self, campo) for campo in inmutables):
                raise ValidationError(
                    "La identidad y procedencia de un folio registrado son inmutables."
                )
        return super().save(*args, **kwargs)


class HistorialFolioCotizacion(models.Model):
    registro = models.ForeignKey(
        RegistroFolioCotizacion,
        on_delete=models.PROTECT,
        related_name="historial",
    )
    accion = models.CharField(max_length=60)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="historial_folios_cotizacion",
    )
    ocurrido_en = models.DateTimeField(default=timezone.now)
    estado_anterior = models.CharField(max_length=20, blank=True)
    estado_nuevo = models.CharField(max_length=20, blank=True)
    antes = models.JSONField(default=dict, blank=True)
    despues = models.JSONField(default=dict, blank=True)
    observaciones = models.TextField(blank=True)

    class Meta:
        verbose_name = "Historial de folio de cotización"
        verbose_name_plural = "Historial de folios de cotización"
        ordering = ["-ocurrido_en", "-pk"]
        indexes = [models.Index(fields=["accion", "-ocurrido_en"])]

    def __str__(self):
        return f"{self.registro.folio} · {self.accion}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("El historial de folios es inmutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("El historial de folios no puede eliminarse.")


class RevisionCotizacion(models.Model):
    class Etapa(models.TextChoices):
        VENTAS = "VENTAS", "Ventas"
        PROYECTOS = "PROYECTOS", "Proyectos"
        DIRECCION = "DIRECCION", "Dirección"

    class Decision(models.TextChoices):
        APROBADA = "APROBADA", "Aprobada"
        CORRECCION_SOLICITADA = "CORRECCION_SOLICITADA", "Corrección solicitada"

    cotizacion = models.ForeignKey(
        Cotizacion, on_delete=models.CASCADE, related_name="revisiones_autorizacion"
    )
    etapa = models.CharField(max_length=20, choices=Etapa.choices)
    decision = models.CharField(max_length=30, choices=Decision.choices)
    ciclo = models.PositiveIntegerField(default=1)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="revisiones_cotizacion_realizadas",
    )
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]
        indexes = [
            models.Index(fields=["cotizacion", "etapa", "decision"]),
        ]


class CorreccionCotizacion(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ATENDIDA = "ATENDIDA", "Atendida"

    cotizacion = models.ForeignKey(
        Cotizacion, on_delete=models.CASCADE, related_name="correcciones"
    )
    numero = models.PositiveIntegerField()
    ciclo = models.PositiveIntegerField(default=1)
    etapa_origen = models.CharField(
        max_length=20, choices=RevisionCotizacion.Etapa.choices
    )
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="correcciones_cotizacion_solicitadas",
    )
    solicitada_en = models.DateTimeField(auto_now_add=True)
    motivo = models.TextField()
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE
    )
    snapshot_antes = models.JSONField(default=dict)
    snapshot_despues = models.JSONField(default=dict, blank=True)
    atendida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="correcciones_cotizacion_atendidas",
        blank=True,
        null=True,
    )
    atendida_en = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["numero"]
        constraints = [
            models.UniqueConstraint(
                fields=["cotizacion", "numero"],
                name="ventas_correccion_numero_unico",
            ),
        ]
        indexes = [
            models.Index(fields=["cotizacion", "estado"]),
        ]


class CotizacionDetalle(models.Model):

    class TipoConcepto(models.TextChoices):
        MATERIAL = "MATERIAL", "Material"
        EQUIPO = "EQUIPO", "Equipo"
        SERVICIO = "SERVICIO", "Servicio"
        MANO_OBRA = "MANO_OBRA", "Mano de obra"
        OTRO = "OTRO", "Otro"

    cotizacion = models.ForeignKey(
        Cotizacion, on_delete=models.CASCADE, related_name="detalles"
    )
    producto_cotizable = models.ForeignKey(
        ProductoCotizable,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="detalles_cotizacion",
    )

    nombre_concepto = models.CharField(
        max_length=180,
        blank=True,
        null=True,
        help_text="Nombre del producto o servicio usado en la cotización.",
    )

    descripcion_original_site_survey = models.TextField(
        blank=True,
        null=True,
        help_text="Texto original detectado desde el Site Survey.",
    )

    clave_sat = models.CharField(max_length=20, blank=True, null=True)

    unidad_sat = models.CharField(max_length=20, blank=True, null=True)

    mostrar_imagen = models.BooleanField(default=True)
    
    
    imagen_manual = models.ImageField(
        upload_to="ventas/cotizaciones/conceptos/",
        blank=True,
        null=True,
        verbose_name="Imagen del concepto manual",
        help_text=(
            "Imagen temporal utilizada cuando la partida "
            "no pertenece al catálogo de productos."
        ),
    )

    partida = models.PositiveIntegerField(default=1)

    tipo = models.CharField(
        max_length=20, choices=TipoConcepto.choices, default=TipoConcepto.MATERIAL
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    descripcion = models.TextField()
    unidad = models.CharField(max_length=30, default="PZA")

    costo_unitario = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    porcentaje_ganancia = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        null=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    precio_unitario = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    sin_costo_adicional = models.BooleanField(
        default=False,
        help_text=(
            "Indica que este servicio se presta sin cargo al cliente. "
            "No aplica a materiales, equipos u otros conceptos."
        ),
    )

    importe = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00")
    )

    observaciones = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Detalle de cotización"
        verbose_name_plural = "Detalles de cotización"
        ordering = ["cotizacion", "partida", "id"]
        indexes = [
            models.Index(fields=["partida"]),
            models.Index(fields=["tipo"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self):
        return f"{self.cotizacion.folio} - Partida {self.partida}"

    @property
    def es_servicio(self):
        return self.tipo in [
            self.TipoConcepto.SERVICIO,
            self.TipoConcepto.MANO_OBRA,
        ]
        
    @property
    def imagen_cotizacion(self):
        """
        Devuelve la imagen que corresponde mostrar
        para esta partida.

        Producto de catálogo:
            ProductoCotizable.imagen

        Concepto manual:
            CotizacionDetalle.imagen_manual

        Servicio / mano de obra:
            None
        """

        if self.es_servicio:
            return None

        if not self.mostrar_imagen:
            return None

        if (
            self.producto_cotizable
            and self.producto_cotizable.imagen
        ):
            return self.producto_cotizable.imagen

        if self.imagen_manual:
            return self.imagen_manual

        return None

    @property
    def imagen_cotizacion_url_protegida(self):
        from apps.ventas.services.media_cotizaciones import url_imagen_protegida

        return url_imagen_protegida(self.imagen_cotizacion)

    @property
    def imagen_cotizacion_uri_pdf(self):
        from apps.ventas.services.media_cotizaciones import uri_imagen_local_pdf

        return uri_imagen_local_pdf(self.imagen_cotizacion)

    @property
    def imagen_manual_url_protegida(self):
        from apps.ventas.services.media_cotizaciones import url_imagen_protegida

        return url_imagen_protegida(self.imagen_manual)

    @property
    def importe_base(self):
        cantidad = self.cantidad or Decimal("0.00")
        costo = self.costo_unitario or Decimal("0.00")
        return cantidad * costo

    def calcular_precio_unitario(self):
        if self.es_servicio and self.sin_costo_adicional:
            return Decimal("0.00")
        if self.es_servicio:
            # En servicios el precio capturado es un precio de venta directo.
            # Nunca se deriva del costo interno ni del margen de materiales.
            return (self.precio_unitario or Decimal("0.00")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        costo = self.costo_unitario or Decimal("0.00")
        porcentaje = self.porcentaje_ganancia or Decimal("0.00")

        ganancia = costo * (porcentaje / Decimal("100.00"))

        return (costo + ganancia).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    def save(self, *args, **kwargs):
        if self.es_servicio:
            # El recargo porcentual no forma parte de la regla de precio de
            # servicios. El costo interno, si existe, permanece independiente.
            self.porcentaje_ganancia = Decimal("0.00")

        if self.producto_cotizable:

            if not self.nombre_concepto:
                self.nombre_concepto = self.producto_cotizable.nombre

            if not self.descripcion:
                self.descripcion = self.producto_cotizable.descripcion_cotizacion

            if not self.unidad:
                self.unidad = self.producto_cotizable.unidad_cotizacion

            if not self.clave_sat and self.producto_cotizable.clave_sat:
                self.clave_sat = self.producto_cotizable.clave_sat.clave

            if not self.unidad_sat and self.producto_cotizable.unidad_sat:
                self.unidad_sat = self.producto_cotizable.unidad_sat.clave

            if not self.costo_unitario or self.costo_unitario == Decimal("0.00"):
                self.costo_unitario = self.producto_cotizable.costo_vigente

            if (
                self.es_servicio
                and not self.sin_costo_adicional
                and (not self.precio_unitario or self.precio_unitario == Decimal("0.00"))
            ):
                # El catálogo conserva por separado el costo estimado y el
                # precio de venta directo del servicio.
                self.precio_unitario = self.producto_cotizable.precio_unitario_vigente

            self.mostrar_imagen = self.producto_cotizable.mostrar_imagen_cotizacion

        self.precio_unitario = self.calcular_precio_unitario()
        self.importe = (self.cantidad * self.precio_unitario).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        super().save(*args, **kwargs)
        
        self.cotizacion.invalidar_validacion()
        self.cotizacion.recalcular_totales()

    def delete(self, *args, **kwargs):
        cotizacion = self.cotizacion

        imagen_nombre = None
        imagen_storage = None

        if self.imagen_manual:
            imagen_nombre = (
                self.imagen_manual.name
            )

            imagen_storage = (
                self.imagen_manual.storage
            )

        with transaction.atomic():

            resultado = super().delete(
                *args,
                **kwargs
            )

            cotizacion.reenumerar_partidas()
            cotizacion.invalidar_validacion()
            cotizacion.recalcular_totales()

            if (
                imagen_nombre
                and imagen_storage
            ):
                transaction.on_commit(
                    lambda storage=imagen_storage,
                        nombre=imagen_nombre:
                        storage.delete(nombre)
                )

        return resultado


class ConfiguracionEnvioCotizaciones(models.Model):
    class ModoCorreo(models.TextChoices):
        PREPARAR = "PREPARAR", "Preparar correo"
        SMTP = "SMTP", "Enviar por SMTP"

    nombre = models.CharField(
        max_length=120, default="Configuración principal de Ventas"
    )

    activo = models.BooleanField(default=True)

    modo_correo = models.CharField(
        max_length=20, choices=ModoCorreo.choices, default=ModoCorreo.PREPARAR
    )

    nombre_remitente = models.CharField(max_length=120, default="Ventas GDS")

    correo_remitente = models.EmailField(default="ventas@gdsmx.com")

    correo_respuesta = models.EmailField(
        blank=True,
        null=True,
        help_text="Correo Reply-To. Si se deja vacío, se usará el correo remitente.",
    )

    asunto_correo = models.CharField(max_length=180, default="Cotización {folio}")

    mensaje_correo = models.TextField(
        default=(
            "Buen día, le compartimos la cotización {folio} "
            "correspondiente a {asunto}.\n\n"
            "Cliente: {cliente}\n"
            "Total: ${total}\n\n"
            "Quedamos atentos a sus comentarios.\n\n"
            "Saludos."
        )
    )

    adjuntar_pdf_cliente = models.BooleanField(
        default=True,
        help_text="Adjuntar el PDF de cliente cuando el envío sea por SMTP.",
    )

    codigo_pais_whatsapp = models.CharField(max_length=5, default="52")

    mensaje_whatsapp = models.TextField(
        default=(
            "Buen día, le compartimos la cotización {folio} "
            "correspondiente a {asunto}.\n\n"
            "Cliente: {cliente}\n"
            "Total: ${total}\n\n"
            "Quedamos atentos a sus comentarios.\n\n"
            "Saludos."
        )
    )

    observaciones = models.TextField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configuración de envío de cotizaciones"
        verbose_name_plural = "Configuraciones de envío de cotizaciones"
        ordering = ["-activo", "nombre"]

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        if self.activo:
            ConfiguracionEnvioCotizaciones.objects.exclude(pk=self.pk).update(
                activo=False
            )


class ControlAnticipoCotizacion(models.Model):
    class EstadoAnticipo(models.TextChoices):
        PENDIENTE_CONFIGURAR = "PENDIENTE_CONFIGURAR", "Pendiente de configurar"
        SOLICITADO = "SOLICITADO", "Anticipo solicitado"
        PARCIAL = "PARCIAL", "Pago parcial recibido"
        RECIBIDO = "RECIBIDO", "Anticipo recibido"
        NO_REQUIERE = "NO_REQUIERE", "No requiere anticipo"
        CANCELADO = "CANCELADO", "Cancelado"

    cotizacion = models.OneToOneField(
        "Cotizacion", on_delete=models.CASCADE, related_name="control_anticipo"
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoAnticipo.choices,
        default=EstadoAnticipo.PENDIENTE_CONFIGURAR,
    )

    porcentaje_requerido = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("70.00")
    )

    monto_requerido = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    monto_recibido = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    fecha_solicitud = models.DateField(blank=True, null=True)
    fecha_pago = models.DateField(blank=True, null=True)

    forma_pago = models.CharField(max_length=80, blank=True, null=True)
    referencia_pago = models.CharField(max_length=120, blank=True, null=True)

    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="anticipos_cotizacion_solicitados",
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="anticipos_cotizacion_registrados",
    )

    observaciones = models.TextField(blank=True, null=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Control de anticipo de cotización"
        verbose_name_plural = "Controles de anticipos de cotizaciones"
        ordering = ["-actualizado_en"]

    def __str__(self):
        return f"Anticipo {self.cotizacion.folio}"

    @property
    def saldo_pendiente(self):
        """Monto pendiente para completar solamente el anticipo requerido."""
        saldo = (self.monto_requerido or Decimal("0.00")) - (
            self.monto_recibido or Decimal("0.00")
        )

        if saldo < Decimal("0.00"):
            return Decimal("0.00")

        return saldo

    @property
    def saldo_total_pendiente(self):
        """Saldo comercial pendiente respecto del total de la cotización."""
        total = self.cotizacion.total or Decimal("0.00")
        recibido = self.monto_recibido or Decimal("0.00")
        saldo = total - recibido

        if saldo < Decimal("0.00"):
            return Decimal("0.00")

        return saldo

    @property
    def porcentaje_recibido(self):
        if not self.monto_requerido or self.monto_requerido <= Decimal("0.00"):
            return Decimal("0.00")

        porcentaje = (self.monto_recibido / self.monto_requerido) * Decimal("100.00")

        return porcentaje.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def calcular_monto_requerido(self):
        total = self.cotizacion.total or Decimal("0.00")
        porcentaje = self.porcentaje_requerido or Decimal("0.00")

        monto = total * (porcentaje / Decimal("100.00"))

        return monto.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PagoCotizacion(models.Model):
    cotizacion = models.ForeignKey(
        "Cotizacion",
        on_delete=models.PROTECT,
        related_name="pagos",
    )
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    fecha_pago = models.DateField()
    forma_pago = models.CharField(max_length=80)
    referencia_pago = models.CharField(max_length=120, blank=True, null=True)
    observaciones = models.TextField(blank=True, null=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pagos_cotizacion_registrados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Pago de cotización"
        verbose_name_plural = "Pagos de cotizaciones"
        ordering = ["-fecha_pago", "-creado_en", "-pk"]

    def __str__(self):
        return f"Pago {self.cotizacion.folio} - ${self.monto}"


class SolicitudInicioOperacion(models.Model):
    """Excepción auditable para iniciar un servicio sin cubrir el anticipo."""

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de Dirección"
        AUTORIZADA = "AUTORIZADA", "Autorizada excepcionalmente"
        RECHAZADA = "RECHAZADA", "Rechazada"
        SUPERADA = "SUPERADA", "Anticipo cubierto posteriormente"

    cotizacion = models.OneToOneField(
        "Cotizacion",
        on_delete=models.PROTECT,
        related_name="solicitud_inicio_operacion",
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    monto_requerido = models.DecimalField(max_digits=12, decimal_places=2)
    monto_pagado_solicitud = models.DecimalField(max_digits=12, decimal_places=2)
    solicitada_en = models.DateTimeField(default=timezone.now)
    decidida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="solicitudes_inicio_operacion_decididas",
    )
    decidida_en = models.DateTimeField(blank=True, null=True)
    motivo_decision = models.TextField(blank=True, null=True)
    monto_pagado_decision = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )
    activada_en = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Solicitud excepcional de inicio operativo"
        verbose_name_plural = "Solicitudes excepcionales de inicio operativo"
        ordering = ["-solicitada_en", "-pk"]
        indexes = [
            models.Index(
                fields=["estado", "solicitada_en"],
                name="ventas_soli_estado_a6ce4f_idx",
            )
        ]

    def __str__(self):
        return f"Inicio operativo {self.cotizacion.folio} - {self.get_estado_display()}"


class RequisicionMaterialVenta(models.Model):
    class EstadoRequisicion(models.TextChoices):
        GENERADA = 'GENERADA', 'Generada'
        ENVIADA_ALMACEN = 'ENVIADA_ALMACEN', 'Enviada a almacén'
        VALIDADA_ALMACEN = 'VALIDADA_ALMACEN', 'Validada por almacén'
        CON_FALTANTES = 'CON_FALTANTES', 'Con faltantes'
        CON_ALTERNATIVAS_PENDIENTES = 'CON_ALTERNATIVAS_PENDIENTES', 'Con alternativas pendientes'
        LISTA_PARA_COMPRAS = 'LISTA_PARA_COMPRAS', 'Lista para compras'
        COMPLETA = 'COMPLETA', 'Material completo'
        CANCELADA = 'CANCELADA', 'Cancelada'

    folio = models.CharField(max_length=30, unique=True, blank=True, null=True)

    cotizacion = models.OneToOneField(
        "Cotizacion", on_delete=models.PROTECT, related_name="requisicion_material"
    )

    expediente = models.ForeignKey(
        "ExpedienteServicio",
        on_delete=models.PROTECT,
        related_name="requisiciones_material",
        blank=True,
        null=True,
    )

    cliente = models.ForeignKey(
        "Cliente", on_delete=models.PROTECT, related_name="requisiciones_material"
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoRequisicion.choices,
        default=EstadoRequisicion.GENERADA,
    )

    generada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="requisiciones_material_generadas",
    )

    fecha_generacion = models.DateTimeField(auto_now_add=True)
    fecha_envio_almacen = models.DateTimeField(blank=True, null=True)
    
    resultado_almacen_enviado = models.BooleanField(default=False)

    fecha_resultado_almacen_enviado = models.DateTimeField(blank=True, null=True)

    resultado_almacen_enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='resultados_almacen_enviados_proyectos'
    )

    proyectos_reviso_resultado_almacen = models.BooleanField(default=False)

    fecha_revision_resultado_proyectos = models.DateTimeField(blank=True, null=True)

    resultado_proyectos_revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='resultados_almacen_revisados_proyectos'
    )

    observaciones = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Requisición de material de venta"
        verbose_name_plural = "Requisiciones de material de ventas"
        ordering = ["-creado_en"]

    def __str__(self):
        return self.folio or f"Requisición {self.pk}"

    def generar_folio(self):
        anio = timezone.now().year

        ultimo = (
            RequisicionMaterialVenta.objects.filter(folio__startswith=f"RMV-{anio}-")
            .order_by("-id")
            .first()
        )

        consecutivo = 1

        if ultimo and ultimo.folio:
            try:
                consecutivo = int(ultimo.folio.split("-")[-1]) + 1
            except (ValueError, IndexError):
                consecutivo = self.pk or 1

        return f"RMV-{anio}-{consecutivo:05d}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        if not self.folio:
            self.folio = self.generar_folio()
            RequisicionMaterialVenta.objects.filter(pk=self.pk).update(folio=self.folio)


class RequisicionMaterialVentaDetalle(models.Model):
    requisicion = models.ForeignKey(
        RequisicionMaterialVenta, on_delete=models.CASCADE, related_name="detalles"
    )

    cotizacion_detalle = models.ForeignKey(
        "CotizacionDetalle",
        on_delete=models.PROTECT,
        related_name="requisiciones_material",
        blank=True,
        null=True,
    )

    producto_cotizable = models.ForeignKey(
        "ProductoCotizable",
        on_delete=models.PROTECT,
        related_name="requisiciones_material",
        blank=True,
        null=True,
    )

    partida = models.PositiveIntegerField(default=1)
    tipo = models.CharField(max_length=30)
    descripcion = models.TextField()
    cantidad_requerida = models.DecimalField(max_digits=12, decimal_places=2)
    unidad = models.CharField(max_length=50, blank=True, null=True)

    observaciones = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Detalle de requisición de material"
        verbose_name_plural = "Detalles de requisiciones de material"
        ordering = ["partida", "id"]

    def __str__(self):
        return f'{self.descripcion} - {self.cantidad_requerida} {self.unidad or ""}'


class SiteSurveyEntrada(models.Model):

    class Origen(models.TextChoices):
        API = "API", "API"
        WORD = "WORD", "Word"
        PDF = "PDF", "PDF"
        MANUAL = "MANUAL", "Manual"

    class Estado(models.TextChoices):
        RECIBIDO = "RECIBIDO", "Recibido"
        REQUIERE_REVISION = "REQUIERE_REVISION", "Requiere revisión"
        DATOS_REVISADOS = "DATOS_REVISADOS", "Datos revisados"
        CLIENTE_VINCULADO = "CLIENTE_VINCULADO", "Cliente vinculado"
        EXPEDIENTE_CREADO = "EXPEDIENTE_CREADO", "Expediente creado"
        COTIZACION_GENERADA = "COTIZACION_GENERADA", "Cotización generada"
        DESCARTADO = "DESCARTADO", "Descartado"

    origen = models.CharField(
        max_length=20,
        choices=Origen.choices,
        default=Origen.API,
    )

    sistema_origen = models.CharField(
        max_length=120,
        default="site_survey_externo",
    )

    folio_externo = models.CharField(max_length=80)

    titulo_proyecto = models.CharField(max_length=255)

    cliente_nombre = models.CharField(max_length=180)
    cliente_direccion = models.TextField()
    cliente_telefono = models.CharField(max_length=50, blank=True, null=True)
    cliente_contacto = models.CharField(max_length=180, blank=True, null=True)
    ciudad = models.CharField(max_length=120, blank=True, null=True)

    fecha = models.DateField(blank=True, null=True)
    hora_inicio = models.TimeField(blank=True, null=True)
    hora_fin = models.TimeField(blank=True, null=True)

    lat = models.DecimalField(
        max_digits=11,
        decimal_places=8,
        blank=True,
        null=True,
    )

    lng = models.DecimalField(
        max_digits=11,
        decimal_places=8,
        blank=True,
        null=True,
    )

    proyectista = models.CharField(max_length=180, blank=True, null=True)
    tecnico_nombre = models.CharField(max_length=180, blank=True, null=True)
    cotizador_nombre = models.CharField(max_length=180, blank=True, null=True)

    cotizador_asignado = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="site_surveys_asignados",
    )
    asignado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="site_surveys_distribuidos",
    )
    asignado_en = models.DateTimeField(blank=True, null=True)
    comentario_asignacion = models.TextField(blank=True)

    lluvia_ideas = models.TextField(blank=True, null=True)
    descripcion = models.TextField(blank=True, null=True)

    materiales_sugeridos = models.TextField(blank=True, null=True)
    servicios_propuestos = models.TextField(blank=True, null=True)

    elaboro_proyectista = models.CharField(max_length=180, blank=True, null=True)
    elaboro_nombre = models.CharField(max_length=180, blank=True, null=True)

    fotos_json = models.JSONField(default=list, blank=True)
    propuestas_json = models.JSONField(default=list, blank=True)
    datos_originales_json = models.JSONField(default=dict, blank=True)

    archivo_original = models.FileField(
        upload_to="ventas/site_surveys/originales/",
        blank=True,
        null=True,
    )

    cliente_vinculado = models.ForeignKey(
        "Cliente",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="site_surveys_entrada",
    )

    expediente = models.ForeignKey(
        "ExpedienteServicio",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="site_surveys_entrada",
    )

    cotizacion = models.ForeignKey(
        "Cotizacion",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="site_surveys_entrada",
    )

    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.RECIBIDO,
    )

    recibido_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="site_surveys_revisados",
    )

    fecha_revision = models.DateTimeField(blank=True, null=True)

    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Site Survey recibido"
        verbose_name_plural = "Site Surveys recibidos"
        ordering = ["-recibido_en"]
        permissions = [("gestionar_site_surveys", "Puede importar y asignar Site Surveys")]
        constraints = [
            models.UniqueConstraint(
                fields=["sistema_origen", "folio_externo"],
                name="unique_site_survey_sistema_folio",
            )
        ]
        indexes = [
            models.Index(fields=["folio_externo"]),
            models.Index(fields=["sistema_origen"]),
            models.Index(fields=["cliente_nombre"]),
            models.Index(fields=["estado"]),
            models.Index(fields=["cotizador_asignado", "-recibido_en"], name="ventas_site_cotizad_68b06d_idx"),
            models.Index(fields=["recibido_en"]),
        ]

    def __str__(self):
        return f"{self.folio_externo} - {self.cliente_nombre}"


class RevisionPropuestaSiteSurvey(models.Model):
    """Estado auditable de una propuesta para una versión de cotización."""

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        INCORPORADA = "INCORPORADA", "Incorporada"
        DESCARTADA = "DESCARTADA", "Descartada"

    site_survey = models.ForeignKey(
        SiteSurveyEntrada,
        on_delete=models.PROTECT,
        related_name="revisiones_propuestas",
    )
    cotizacion = models.ForeignKey(
        "Cotizacion",
        on_delete=models.CASCADE,
        related_name="revisiones_propuestas_site_survey",
    )
    clave = models.CharField(max_length=64)
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    propuesta_snapshot = models.JSONField(default=dict, blank=True)
    detalle = models.ForeignKey(
        "CotizacionDetalle",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="revisiones_site_survey",
    )
    revisada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="propuestas_site_survey_revisadas",
    )
    revisada_en = models.DateTimeField(blank=True, null=True)
    recuperada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="propuestas_site_survey_recuperadas",
    )
    recuperada_en = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["creado_en", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["site_survey", "cotizacion", "clave"],
                name="ventas_revision_propuesta_ss_unica",
            )
        ]

    def __str__(self):
        return f"{self.site_survey.folio_externo} - {self.clave[:10]} - {self.estado}"


class ConceptoAdicionalServicio(models.Model):
    class Tipo(models.TextChoices):
        MATERIAL_EXTRA = "MATERIAL_EXTRA", "Material extra consumido"
        COMPRA_EXTERNA = "COMPRA_EXTERNA", "Compra externa utilizada"
        SERVICIO = "SERVICIO", "Servicio adicional"

    class EstadoProyecto(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de revisión"
        ENVIAR_VENTAS = "ENVIAR_VENTAS", "Enviar a Ventas"
        NO_FACTURABLE = "NO_FACTURABLE", "No facturable"

    expediente = models.ForeignKey(
        ExpedienteServicio, on_delete=models.PROTECT, related_name="conceptos_adicionales"
    )
    cotizacion_original = models.ForeignKey(
        Cotizacion, on_delete=models.PROTECT, related_name="conceptos_adicionales_origen"
    )
    preparacion = models.ForeignKey(
        "almacen.PreparacionServicioAlmacen", on_delete=models.PROTECT,
        related_name="conceptos_adicionales_comerciales",
    )
    detalle_vale = models.OneToOneField(
        "almacen.ValeSalidaAlmacenDetalle", on_delete=models.PROTECT,
        related_name="concepto_adicional_comercial", blank=True, null=True,
    )
    compra_externa = models.OneToOneField(
        "almacen.CompraExternaServicio", on_delete=models.PROTECT,
        related_name="concepto_adicional_comercial", blank=True, null=True,
    )
    tipo = models.CharField(max_length=25, choices=Tipo.choices)
    producto_almacen = models.ForeignKey(
        "almacen.ProductoAlmacen", on_delete=models.PROTECT,
        related_name="conceptos_adicionales_comerciales", blank=True, null=True,
    )
    descripcion = models.CharField(max_length=255)
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    unidad = models.CharField(max_length=50)
    costo_unitario_referencia = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True
    )
    responsable_reporte = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="adicionales_servicio_reportados",
    )
    estado_proyectos = models.CharField(
        max_length=20, choices=EstadoProyecto.choices,
        default=EstadoProyecto.PENDIENTE,
    )
    justificacion_proyectos = models.TextField(blank=True)
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="adicionales_servicio_revisados",
    )
    revisado_en = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["creado_en", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cantidad__gt=0), name="ventas_adicional_cantidad_gt_0"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(tipo="SERVICIO", detalle_vale__isnull=True, compra_externa__isnull=True)
                    | models.Q(tipo="MATERIAL_EXTRA", detalle_vale__isnull=False, compra_externa__isnull=True)
                    | models.Q(tipo="COMPRA_EXTERNA", detalle_vale__isnull=True, compra_externa__isnull=False)
                ), name="ventas_adicional_fuente_coherente",
            ),
        ]


class ImportacionAdicionalCotizacion(models.Model):
    class Estado(models.TextChoices):
        INCORPORADA = "INCORPORADA", "Incorporada"
        CANCELADA = "CANCELADA", "Cancelada"

    concepto = models.ForeignKey(
        ConceptoAdicionalServicio, on_delete=models.PROTECT, related_name="importaciones"
    )
    cotizacion = models.ForeignKey(
        Cotizacion, on_delete=models.PROTECT, related_name="importaciones_adicionales"
    )
    detalle = models.ForeignKey(
        CotizacionDetalle, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="importaciones_adicionales",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.INCORPORADA)
    importada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="adicionales_importados",
    )
    importada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["importada_en", "pk"]
        constraints = [models.CheckConstraint(
            condition=models.Q(cantidad__gt=0), name="ventas_importacion_adicional_gt_0"
        )]


class SiteSurveyInstaladorAsignado(models.Model):
    site_survey = models.ForeignKey(
        SiteSurveyEntrada,
        on_delete=models.CASCADE,
        related_name="instaladores_asignados",
    )
    trabajador = models.ForeignKey(
        "recursos_humanos.Trabajador",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="asignaciones_site_survey",
    )
    persona_operativa = models.ForeignKey(
        "recursos_humanos.PersonaOperativa",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="asignaciones_site_survey",
    )
    identificador_externo = models.CharField(max_length=100, blank=True, null=True)
    nombre_snapshot = models.CharField(max_length=255)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Instalador asignado al Site Survey"
        verbose_name_plural = "Instaladores asignados a Site Surveys"
        ordering = ["pk"]

    @property
    def esta_vinculado(self):
        return self.persona_operativa_id is not None or self.trabajador_id is not None

    @property
    def persona_asignada(self):
        return self.persona_operativa or self.trabajador

    def __str__(self):
        return f"{self.site_survey.folio_externo} - {self.nombre_snapshot}"

    @property
    def tiene_cliente_vinculado(self):
        return self.cliente_vinculado_id is not None

    @property
    def tiene_expediente(self):
        return self.expediente_id is not None

    @property
    def tiene_cotizacion(self):
        return self.cotizacion_id is not None
