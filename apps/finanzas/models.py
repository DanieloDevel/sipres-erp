import hashlib
import json
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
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


class VersionDatosFiscalesClienteQuerySet(models.QuerySet):
    def update(self, **kwargs):
        # Django usa QuerySet.update() al ejecutar el SET_NULL de creada_por
        # durante la baja de una cuenta. Esa desvinculación técnica no altera
        # el contenido fiscal ni la trazabilidad temporal de la versión.
        if set(kwargs) in ({"creada_por"}, {"creada_por_id"}) and all(
            valor is None for valor in kwargs.values()
        ):
            return super().update(**kwargs)
        raise ValidationError(
            "Las versiones fiscales históricas no admiten actualización masiva."
        )

    def delete(self):
        raise ValidationError("Las versiones fiscales históricas no pueden eliminarse.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError(
            "Las versiones fiscales históricas no admiten actualización masiva."
        )

    def bulk_create(self, objs, **kwargs):
        raise ValidationError("Las versiones fiscales deben crearse mediante el servicio de dominio.")


class VersionDatosFiscalesCliente(models.Model):
    """Instantánea fiscal inmutable del receptor comercial existente."""

    class Procedencia(models.TextChoices):
        FINANZAS = "FINANZAS", "Captura desde Finanzas"
        VENTAS = "VENTAS", "Captura desde Ventas"
        MIGRACION = "MIGRACION", "Migración controlada"

    SLOT_VIGENTE = "VIGENTE"
    objects = VersionDatosFiscalesClienteQuerySet.as_manager()

    cliente = models.ForeignKey(
        "ventas.Cliente",
        on_delete=models.PROTECT,
        related_name="versiones_datos_fiscales", null=True, blank=True,
    )
    cliente_fiscal = models.ForeignKey(
        "ventas.ClienteFiscal",
        on_delete=models.PROTECT,
        related_name="versiones_historicas", null=True, blank=True,
    )
    # LIC-UX-LIC-23: receptor propio de una dependencia, sin alta comercial.
    dependencia = models.ForeignKey("licitaciones.DependenciaLicitacion", on_delete=models.PROTECT, related_name="versiones_fiscales", null=True, blank=True)
    version = models.PositiveIntegerField()
    vigencia_slot = models.CharField(
        max_length=12,
        null=True,
        blank=True,
        editable=False,
        help_text="Candado técnico para una sola versión fiscal vigente por cliente.",
    )
    rfc = models.CharField(max_length=13)
    razon_social = models.CharField(max_length=220)
    regimen_fiscal = models.CharField(max_length=3)
    codigo_postal_fiscal = models.CharField(max_length=5)
    domicilio_fiscal = models.TextField(blank=True)
    correo_facturacion = models.EmailField(blank=True)
    procedencia = models.CharField(
        max_length=12,
        choices=Procedencia.choices,
        default=Procedencia.FINANZAS,
    )
    motivo = models.CharField(max_length=500, blank=True)
    huella_contenido = models.CharField(max_length=64, editable=False, db_index=True)
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="versiones_fiscales_receptor_creadas",
    )
    vigente_desde = models.DateTimeField(auto_now_add=True)
    vigente_hasta = models.DateTimeField(null=True, blank=True, editable=False)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("cliente", "-version")
        constraints = [
            models.CheckConstraint(condition=(Q(dependencia__isnull=True,cliente__isnull=False,cliente_fiscal__isnull=False)|Q(dependencia__isnull=False,cliente__isnull=True,cliente_fiscal__isnull=True)),name='fin_rec_origen_ck'),
            models.UniqueConstraint(fields=('dependencia','version'),name='fin_rec_dep_ver_uniq'),
            models.UniqueConstraint(fields=('dependencia','vigencia_slot'),name='fin_rec_dep_vig_uniq'),
            models.UniqueConstraint(
                fields=("cliente", "version"),
                name="fin_receptor_cliente_version_uniq",
            ),
            # MariaDB permite múltiples NULL en índices UNIQUE. La versión
            # vigente ocupa el único slot no nulo de cada cliente.
            models.UniqueConstraint(
                fields=("cliente", "vigencia_slot"),
                name="fin_receptor_cliente_vigente_uniq",
            ),
            models.CheckConstraint(
                condition=Q(version__gt=0),
                name="fin_receptor_version_gt_0",
            ),
            models.CheckConstraint(
                condition=(
                    Q(vigencia_slot="VIGENTE", vigente_hasta__isnull=True)
                    | Q(vigencia_slot__isnull=True, vigente_hasta__isnull=False)
                ),
                name="fin_receptor_vigencia_estado_ck",
            ),
            models.CheckConstraint(
                condition=(
                    Q(vigente_hasta__isnull=True)
                    | Q(vigente_hasta__gte=models.F("vigente_desde"))
                ),
                name="fin_receptor_vigencia_fechas_ck",
            ),
        ]
        indexes = [
            models.Index(
                fields=("cliente", "-version"),
                name="fin_receptor_cliente_ver_idx",
            ),
        ]
        verbose_name = "Versión de datos fiscales del cliente"
        verbose_name_plural = "Versiones de datos fiscales de clientes"

    def __str__(self):
        return f"Dependencia {self.dependencia_id} · versión fiscal {self.version}" if self.dependencia_id else f"Cliente {self.cliente_id} · versión fiscal {self.version}"

    @staticmethod
    def calcular_huella(datos):
        campos = (
            "rfc",
            "razon_social",
            "regimen_fiscal",
            "codigo_postal_fiscal",
            "domicilio_fiscal",
            "correo_facturacion",
        )
        contenido = {campo: str(datos.get(campo) or "") for campo in campos}
        serializado = json.dumps(
            contenido,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(serializado.encode("utf-8")).hexdigest()

    def datos_snapshot(self):
        return {
            "rfc": self.rfc,
            "razon_social": self.razon_social,
            "regimen_fiscal": self.regimen_fiscal,
            "codigo_postal_fiscal": self.codigo_postal_fiscal,
            "domicilio_fiscal": self.domicilio_fiscal,
            "correo_facturacion": self.correo_facturacion,
        }

    def clean(self):
        super().clean()
        self.rfc = normalizar_rfc(self.rfc)
        self.razon_social = normalizar_texto_fiscal(self.razon_social)
        self.regimen_fiscal = str(self.regimen_fiscal or "").strip()
        self.codigo_postal_fiscal = str(self.codigo_postal_fiscal or "").strip()
        self.domicilio_fiscal = str(self.domicilio_fiscal or "").strip()
        self.correo_facturacion = str(self.correo_facturacion or "").strip().lower()
        self.motivo = str(self.motivo or "").strip()

        if not (RFC_FISICA_RE.fullmatch(self.rfc) or RFC_MORAL_RE.fullmatch(self.rfc)):
            raise ValidationError({"rfc": "Captura un RFC válido para el receptor."})
        if not self.razon_social:
            raise ValidationError({"razon_social": "La razón social es obligatoria."})
        if not re.fullmatch(r"\d{3}", self.regimen_fiscal):
            raise ValidationError({
                "regimen_fiscal": "Captura una clave SAT de tres dígitos."
            })
        if not re.fullmatch(r"\d{5}", self.codigo_postal_fiscal):
            raise ValidationError({
                "codigo_postal_fiscal": "Captura un código postal de cinco dígitos."
            })
        if self.cliente_fiscal_id and self.cliente_id:
            if self.cliente_fiscal.cliente_id != self.cliente_id:
                raise ValidationError(
                    "El registro fiscal de origen no pertenece al cliente indicado."
                )
        if (
            self.vigente_desde
            and self.vigente_hasta
            and self.vigente_hasta < self.vigente_desde
        ):
            raise ValidationError(
                {"vigente_hasta": "El cierre no puede ser anterior al inicio de vigencia."}
            )
        self.huella_contenido = self.calcular_huella(self.datos_snapshot())

    def save(self, *args, **kwargs):
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values(
                "cliente_id",
                "cliente_fiscal_id",
                "dependencia_id",
                "version",
                "rfc",
                "razon_social",
                "regimen_fiscal",
                "codigo_postal_fiscal",
                "domicilio_fiscal",
                "correo_facturacion",
                "procedencia",
                "motivo",
                "huella_contenido",
                "creada_por_id",
                "vigente_desde",
                "creada_en",
                "vigencia_slot",
                "vigente_hasta",
            ).get()
            campos_inmutables = (
                "cliente_id",
                "cliente_fiscal_id",
                "dependencia_id",
                "version",
                "rfc",
                "razon_social",
                "regimen_fiscal",
                "codigo_postal_fiscal",
                "domicilio_fiscal",
                "correo_facturacion",
                "procedencia",
                "motivo",
                "huella_contenido",
                "creada_por_id",
                "vigente_desde",
                "creada_en",
            )
            cierre_controlado = (
                getattr(self, "_permitir_cierre_vigencia", False)
                and anterior["vigencia_slot"] == self.SLOT_VIGENTE
                and anterior["vigente_hasta"] is None
                and self.vigencia_slot is None
                and self.vigente_hasta is not None
                and all(
                    anterior[campo] == getattr(self, campo)
                    for campo in campos_inmutables
                )
            )
            if not cierre_controlado:
                raise ValidationError("Las versiones fiscales históricas son inmutables.")
        else:
            self.vigencia_slot = self.SLOT_VIGENTE
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las versiones fiscales históricas no pueden eliminarse.")


class LoteCatalogoSAT(models.Model):
    """Archivo oficial en staging; aprobarlo nunca activa catálogos operativos."""

    class Tipo(models.TextChoices):
        CLAVE_PROD_SERV = "CLAVE_PROD_SERV", "c_ClaveProdServ"
        CLAVE_UNIDAD = "CLAVE_UNIDAD", "c_ClaveUnidad"

    class Estado(models.TextChoices):
        CARGADO = "CARGADO", "Cargado"
        VALIDADO = "VALIDADO", "Validado"
        APROBADO = "APROBADO", "Aprobado para promoción"
        PROMOVIDO = "PROMOVIDO", "Promovido sin activación"
        RECHAZADO = "RECHAZADO", "Rechazado"

    tipo = models.CharField(max_length=24, choices=Tipo.choices)
    estado = models.CharField(
        max_length=16, choices=Estado.choices, default=Estado.CARGADO, editable=False
    )
    archivo = models.FileField(upload_to="finanzas/catalogos_sat/%Y/%m/")
    nombre_archivo = models.CharField(max_length=255, editable=False)
    sha256 = models.CharField(max_length=64, editable=False, db_index=True)
    origen_url = models.URLField(max_length=500)
    version_fuente = models.CharField(max_length=120)
    fecha_publicacion = models.DateField()
    reporte = models.JSONField(default=dict, blank=True, editable=False)
    cargado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="lotes_sat_cargados",
    )
    validado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="lotes_sat_validados",
    )
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="lotes_sat_aprobados",
    )
    promovido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="lotes_sat_promovidos",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    validado_en = models.DateTimeField(null=True, blank=True, editable=False)
    aprobado_en = models.DateTimeField(null=True, blank=True, editable=False)
    promovido_en = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ("-creado_en", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("tipo", "sha256"), name="fin_lote_sat_tipo_sha_uniq"
            ),
        ]
        indexes = [
            models.Index(fields=("tipo", "estado"), name="fin_lote_sat_tipo_est_idx"),
        ]
        verbose_name = "Lote de catálogo SAT"
        verbose_name_plural = "Lotes de catálogos SAT"

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.version_fuente} · {self.sha256[:12]}"


class RegistroCatalogoSATStaging(models.Model):
    """Fila normalizada e inmutable de un archivo fiscal en staging."""

    lote = models.ForeignKey(
        LoteCatalogoSAT, on_delete=models.CASCADE, related_name="registros"
    )
    numero_fila = models.PositiveIntegerField()
    clave = models.CharField(max_length=20, db_index=True)
    descripcion = models.TextField()
    fecha_inicio_vigencia = models.DateField(null=True, blank=True)
    fecha_fin_vigencia = models.DateField(null=True, blank=True)
    valido = models.BooleanField(default=True, editable=False)
    errores = models.JSONField(default=list, blank=True, editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("numero_fila", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("lote", "numero_fila"), name="fin_sat_staging_lote_fila_uniq"
            ),
        ]
        indexes = [
            models.Index(fields=("lote", "clave"), name="fin_sat_stage_lote_clave_idx"),
            models.Index(fields=("lote", "valido"), name="fin_sat_stage_lote_val_idx"),
        ]
        verbose_name = "Registro SAT en staging"
        verbose_name_plural = "Registros SAT en staging"

    def __str__(self):
        return f"{self.lote_id}:{self.numero_fila} · {self.clave}"


class ClasificacionFiscalCotizacion(models.Model):
    """Clasificación fiscal separada de la versión comercial aceptada."""

    class Estado(models.TextChoices):
        EN_PREPARACION = "EN_PREPARACION", "En preparación"
        APROBADA = "APROBADA", "Aprobada"

    cotizacion = models.OneToOneField(
        "ventas.Cotizacion", on_delete=models.PROTECT,
        related_name="clasificacion_fiscal",
    )
    cotizacion_consecutivo = models.PositiveIntegerField(editable=False)
    cotizacion_version = models.PositiveIntegerField(editable=False)
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.EN_PREPARACION,
        editable=False,
    )
    preparada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="clasificaciones_fiscales_preparadas",
    )
    aprobada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="clasificaciones_fiscales_aprobadas",
    )
    aprobada_en = models.DateTimeField(null=True, blank=True, editable=False)
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-actualizada_en", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("cotizacion_consecutivo", "cotizacion_version"),
                name="fin_clasif_cadena_version_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=("estado", "-actualizada_en"), name="fin_clasif_estado_fecha_idx"),
        ]
        verbose_name = "Clasificación fiscal de cotización"
        verbose_name_plural = "Clasificaciones fiscales de cotizaciones"

    def __str__(self):
        return f"Cotización {self.cotizacion_id} · v{self.cotizacion_version} · {self.estado}"


class AsignacionFiscalPartida(models.Model):
    """Asignación versionada sin escribir en CotizacionDetalle."""

    clasificacion = models.ForeignKey(
        ClasificacionFiscalCotizacion, on_delete=models.CASCADE,
        related_name="asignaciones",
    )
    detalle = models.OneToOneField(
        "ventas.CotizacionDetalle", on_delete=models.PROTECT,
        related_name="asignacion_fiscal",
    )
    clave_sat = models.ForeignKey(
        "ventas.ClaveSAT", on_delete=models.PROTECT,
        related_name="asignaciones_fiscales_partida",
    )
    unidad_sat = models.ForeignKey(
        "ventas.UnidadSAT", on_delete=models.PROTECT,
        related_name="asignaciones_fiscales_partida",
    )
    lote_clave = models.ForeignKey(
        LoteCatalogoSAT, on_delete=models.PROTECT,
        related_name="asignaciones_clave", null=True, blank=True,
    )
    lote_unidad = models.ForeignKey(
        LoteCatalogoSAT, on_delete=models.PROTECT,
        related_name="asignaciones_unidad", null=True, blank=True,
    )
    clave_snapshot = models.CharField(max_length=20, editable=False)
    clave_descripcion_snapshot = models.TextField(editable=False)
    unidad_snapshot = models.CharField(max_length=20, editable=False)
    unidad_descripcion_snapshot = models.CharField(max_length=180, editable=False)
    asignada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="asignaciones_fiscales_partida_realizadas",
    )
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("detalle__partida", "detalle_id")
        constraints = [
            models.UniqueConstraint(
                fields=("clasificacion", "detalle"), name="fin_asig_fiscal_clasif_det_uniq"
            ),
        ]
        verbose_name = "Asignación fiscal de partida"
        verbose_name_plural = "Asignaciones fiscales de partidas"

    def __str__(self):
        return f"Partida {self.detalle_id} · {self.clave_snapshot}/{self.unidad_snapshot}"


DINERO_CENTAVOS = Decimal("0.01")
PRECISION_IMPUESTO = Decimal("0.000001")
TASA_IVA_GENERAL = Decimal("0.160000")


class ExpedienteFacturacion(models.Model):
    """Agregado fiscal; puede ser independiente o provenir de una cotizacion."""

    class Origen(models.TextChoices):
        INDEPENDIENTE = "INDEPENDIENTE", "Facturación independiente"
        COTIZACION = "COTIZACION", "Cotización autorizada"
        LICITACION = "LICITACION", "Licitación adjudicada"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    origen = models.CharField(
        max_length=20,
        choices=Origen.choices,
        default=Origen.INDEPENDIENTE,
        editable=False,
    )
    cliente = models.ForeignKey(
        "ventas.Cliente",
        on_delete=models.PROTECT,
        related_name="expedientes_facturacion", null=True, blank=True,
    )
    cotizacion = models.ForeignKey(
        "ventas.Cotizacion",
        on_delete=models.PROTECT,
        related_name="expedientes_facturacion_vinculados",
        null=True,
        blank=True,
        editable=False,
    )
    cotizacion_consecutivo = models.PositiveIntegerField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        help_text="Identificador estable de la cadena comercial vinculada.",
    )
    area = models.ForeignKey(
        "recursos_humanos.Area",
        on_delete=models.PROTECT,
        related_name="expedientes_facturacion",
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expedientes_facturacion_creados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-creado_en", "-pk")
        indexes = [
            models.Index(
                fields=("cliente", "-creado_en"),
                name="fin_expediente_cliente_idx",
            ),
            models.Index(
                fields=("area", "-creado_en"),
                name="fin_expediente_area_idx",
            ),
            models.Index(
                fields=("origen", "-creado_en"),
                name="fin_expediente_origen_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(origen="LICITACION")|Q(cliente__isnull=False),name="fin_exp_cliente_origen_ck"),
            models.CheckConstraint(
                condition=(
                    Q(
                        origen__in=["INDEPENDIENTE", "LICITACION"],
                        cotizacion__isnull=True,
                        cotizacion_consecutivo__isnull=True,
                    )
                    | Q(
                        origen="COTIZACION",
                        cotizacion__isnull=False,
                        cotizacion_consecutivo__isnull=False,
                    )
                ),
                name="fin_expediente_origen_vinculo_ck",
            )
        ]
        verbose_name = "Expediente de facturación"
        verbose_name_plural = "Expedientes de facturación"

    def __str__(self):
        return f"Expediente fiscal {self.uuid}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("La identidad del expediente fiscal es inmutable.")
        if getattr(self, "_permitir_origen_cotizacion", False):
            self.origen = self.Origen.COTIZACION
            if not self.cotizacion_id or not self.cotizacion.consecutivo:
                raise ValidationError("La vinculacion requiere una cotizacion con cadena estable.")
            self.cotizacion_consecutivo = self.cotizacion.consecutivo
            if self.cliente_id != self.cotizacion.cliente_id:
                raise ValidationError("El cliente fiscal no coincide con la cotizacion vinculada.")
        else:
            self.origen = self.Origen.LICITACION if getattr(self, "_permitir_origen_licitacion", False) else self.Origen.INDEPENDIENTE
            self.cotizacion = None
            self.cotizacion_consecutivo = None
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("El expediente fiscal no puede eliminarse.")


class Prefactura(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"

    class Moneda(models.TextChoices):
        MXN = "MXN", "Peso mexicano"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    expediente = models.ForeignKey(
        ExpedienteFacturacion,
        on_delete=models.PROTECT,
        related_name="prefacturas",
    )
    revision = models.PositiveIntegerField(default=1, editable=False)
    estado = models.CharField(
        max_length=16,
        choices=Estado.choices,
        default=Estado.BORRADOR,
        editable=False,
    )
    emisor = models.ForeignKey(
        EmisorFiscal,
        on_delete=models.PROTECT,
        related_name="prefacturas",
    )
    configuracion_emisor = models.ForeignKey(
        ConfiguracionFiscalEmisor,
        on_delete=models.PROTECT,
        related_name="prefacturas",
    )
    receptor_version = models.ForeignKey(
        VersionDatosFiscalesCliente,
        on_delete=models.PROTECT,
        related_name="prefacturas",
    )
    receptor_snapshot = models.JSONField(default=dict, editable=False)
    receptor_hash = models.CharField(max_length=64, editable=False)
    creador_original = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="prefacturas_creadas",
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="prefacturas_asignadas",
    )
    area_competente = models.ForeignKey(
        "recursos_humanos.Area",
        on_delete=models.PROTECT,
        related_name="prefacturas",
    )
    moneda = models.CharField(
        max_length=3,
        choices=Moneda.choices,
        default=Moneda.MXN,
        editable=False,
    )
    condiciones_pago = models.JSONField(default=dict, blank=True)
    lista_revision = models.BooleanField(default=False, editable=False)
    observaciones = models.TextField(blank=True, max_length=2000)
    subtotal = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False,
    )
    total_impuestos_trasladados = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False,
    )
    total = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False,
    )
    version_contenido = models.PositiveIntegerField(default=1, editable=False)
    huella_contenido = models.CharField(max_length=64, editable=False)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    huella_solicitud = models.CharField(max_length=64, editable=False)
    actualizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="prefacturas_actualizadas",
    )
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-actualizada_en", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("expediente", "revision"),
                name="fin_prefactura_expediente_revision_uniq",
            ),
            models.CheckConstraint(
                condition=Q(revision__gt=0),
                name="fin_prefactura_revision_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(version_contenido__gt=0),
                name="fin_prefactura_version_contenido_gt_0",
            ),
            models.CheckConstraint(
                condition=(
                    Q(subtotal__gte=0)
                    & Q(total_impuestos_trasladados__gte=0)
                    & Q(total__gte=0)
                ),
                name="fin_prefactura_totales_no_negativos_ck",
            ),
        ]
        indexes = [
            models.Index(
                fields=("responsable", "estado", "-actualizada_en"),
                name="fin_pref_resp_estado_idx",
            ),
            models.Index(
                fields=("area_competente", "estado", "-actualizada_en"),
                name="fin_pref_area_estado_idx",
            ),
            models.Index(
                fields=("emisor", "estado"),
                name="fin_pref_emisor_estado_idx",
            ),
        ]
        verbose_name = "Prefactura"
        verbose_name_plural = "Prefacturas"

    def __str__(self):
        return f"Prefactura {self.uuid}"

    @property
    def identificador_corto(self):
        return f"PF-{str(self.uuid).split('-')[0].upper()}"

    @property
    def es_prefactura_completa(self):
        return self.lista_revision or bool(self.expediente.cotizacion_id)

    @property
    def estado_revision(self):
        return "Prefactura" if self.es_prefactura_completa else "Borrador"

    def clean(self):
        super().clean()
        self.observaciones = str(self.observaciones or "").strip()
        if self.estado != self.Estado.BORRADOR:
            raise ValidationError({"estado": "Esta fase solo admite borradores."})
        if self.moneda != self.Moneda.MXN:
            raise ValidationError({"moneda": "Esta fase solo admite operaciones en MXN."})
        if self.configuracion_emisor_id and self.emisor_id:
            if self.configuracion_emisor.emisor_id != self.emisor_id:
                raise ValidationError(
                    {"configuracion_emisor": "La configuración no pertenece al emisor."}
                )
        if self.expediente_id and self.area_competente_id:
            if self.expediente.area_id != self.area_competente_id:
                raise ValidationError(
                    {"area_competente": "El área no coincide con el expediente fiscal."}
                )
        if self.expediente_id and self.receptor_version_id:
            if self.receptor_version.dependencia_id:
                if self.expediente.origen != "LICITACION":
                    raise ValidationError({"receptor_version": "Un receptor de dependencia solo se admite en Licitaciones."})
            elif self.expediente.cliente_id != self.receptor_version.cliente_id:
                raise ValidationError(
                    {"receptor_version": "El receptor no pertenece al cliente del expediente."}
                )
        from .services.condiciones_pago import normalizar_condiciones
        self.condiciones_pago = normalizar_condiciones(self.condiciones_pago, self.receptor_snapshot, completas=self.lista_revision)
        esperado = (
            Decimal(self.subtotal or 0)
            + Decimal(self.total_impuestos_trasladados or 0)
        ).quantize(DINERO_CENTAVOS, rounding=ROUND_HALF_UP)
        if Decimal(self.total or 0) != esperado:
            raise ValidationError({"total": "El total no coincide con subtotal e impuestos."})

    def save(self, *args, **kwargs):
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values(
                "expediente_id",
                "creador_original_id",
                "responsable_id",
                "area_competente_id",
                "revision",
                "clave_idempotencia",
                "estado",
            ).get()
            edicion_controlada = (
                getattr(self, "_permitir_edicion_borrador", False)
                and anterior["estado"] == self.Estado.BORRADOR
                and self.estado == self.Estado.BORRADOR
                and anterior["expediente_id"] == self.expediente_id
                and anterior["creador_original_id"] == self.creador_original_id
                and anterior["responsable_id"] == self.responsable_id
                and anterior["area_competente_id"] == self.area_competente_id
                and anterior["revision"] == self.revision
                and anterior["clave_idempotencia"] == self.clave_idempotencia
            )
            if not edicion_controlada:
                raise ValidationError(
                    "La prefactura solo puede modificarse mediante el servicio de borradores."
                )
        else:
            self.estado = self.Estado.BORRADOR
            self.moneda = self.Moneda.MXN
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las prefacturas no pueden eliminarse.")


class PrefacturaConcepto(models.Model):
    class TratamientoFiscal(models.TextChoices):
        IVA_16 = "IVA_16", "IVA trasladado 16 %"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    prefactura = models.ForeignKey(
        Prefactura,
        on_delete=models.CASCADE,
        related_name="conceptos",
    )
    numero = models.PositiveIntegerField()
    clave_sat_catalogo = models.ForeignKey(
        "ventas.ClaveSAT",
        on_delete=models.PROTECT,
        related_name="conceptos_prefactura",
    )
    unidad_sat_catalogo = models.ForeignKey(
        "ventas.UnidadSAT",
        on_delete=models.PROTECT,
        related_name="conceptos_prefactura",
    )
    clave_sat = models.CharField(max_length=20, editable=False)
    unidad_sat = models.CharField(max_length=20, editable=False)
    unidad_descripcion = models.CharField(max_length=180, editable=False)
    respaldo_catalogos_sat = models.JSONField(default=dict, blank=True, editable=False)
    descripcion_origen = models.TextField()
    descripcion = models.TextField()
    cantidad = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    valor_unitario = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000000"))],
    )
    importe = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        editable=False,
    )
    tratamiento_fiscal = models.CharField(
        max_length=16,
        choices=TratamientoFiscal.choices,
        default=TratamientoFiscal.IVA_16,
    )
    objeto_impuesto = models.CharField(max_length=2, default="02", editable=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("numero", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("prefactura", "numero"),
                name="fin_pref_concepto_numero_uniq",
            ),
            models.CheckConstraint(
                condition=Q(numero__gt=0),
                name="fin_pref_concepto_numero_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="fin_pref_concepto_cantidad_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(valor_unitario__gte=0),
                name="fin_pref_concepto_valor_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(importe__gte=0),
                name="fin_pref_concepto_importe_gte_0",
            ),
        ]
        indexes = [
            models.Index(
                fields=("prefactura", "numero"),
                name="fin_pref_concepto_orden_idx",
            ),
        ]
        verbose_name = "Concepto de prefactura"
        verbose_name_plural = "Conceptos de prefactura"

    def __str__(self):
        return f"{self.prefactura.identificador_corto} · concepto {self.numero}"

    def clean(self):
        super().clean()
        self.descripcion_origen = str(self.descripcion_origen or "").strip()
        self.descripcion = str(self.descripcion or "").strip()
        if not self.descripcion:
            raise ValidationError({"descripcion": "La descripción fiscal es obligatoria."})
        if self.tratamiento_fiscal != self.TratamientoFiscal.IVA_16:
            raise ValidationError(
                {"tratamiento_fiscal": "El tratamiento solicitado no está habilitado."}
            )
        self.objeto_impuesto = "02"
        if self.clave_sat_catalogo_id:
            self.clave_sat = self.clave_sat_catalogo.clave
        if self.unidad_sat_catalogo_id:
            self.unidad_sat = self.unidad_sat_catalogo.clave
            self.unidad_descripcion = self.unidad_sat_catalogo.descripcion
        self.importe = (
            Decimal(self.cantidad or 0) * Decimal(self.valor_unitario or 0)
        ).quantize(DINERO_CENTAVOS, rounding=ROUND_HALF_UP)

    def save(self, *args, **kwargs):
        if not getattr(self, "_permitir_guardado_servicio", False):
            raise ValidationError(
                "Los conceptos solo pueden guardarse mediante el servicio de borradores."
            )
        if self.prefactura.estado != Prefactura.Estado.BORRADOR:
            raise ValidationError("Solo pueden modificarse conceptos de un borrador.")
        self.full_clean()
        return super().save(*args, **kwargs)


class PrefacturaConceptoImpuesto(models.Model):
    class Impuesto(models.TextChoices):
        IVA = "002", "IVA"

    class TipoFactor(models.TextChoices):
        TASA = "Tasa", "Tasa"

    concepto = models.ForeignKey(
        PrefacturaConcepto,
        on_delete=models.CASCADE,
        related_name="impuestos",
    )
    impuesto = models.CharField(
        max_length=3,
        choices=Impuesto.choices,
        default=Impuesto.IVA,
        editable=False,
    )
    tipo_factor = models.CharField(
        max_length=8,
        choices=TipoFactor.choices,
        default=TipoFactor.TASA,
        editable=False,
    )
    tasa_cuota = models.DecimalField(
        max_digits=8,
        decimal_places=6,
        default=TASA_IVA_GENERAL,
        editable=False,
    )
    base = models.DecimalField(max_digits=18, decimal_places=2, editable=False)
    importe = models.DecimalField(max_digits=22, decimal_places=6, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("concepto", "impuesto"),
                name="fin_pref_concepto_impuesto_uniq",
            ),
            models.CheckConstraint(
                condition=Q(base__gte=0),
                name="fin_pref_impuesto_base_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(importe__gte=0),
                name="fin_pref_impuesto_importe_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(tasa_cuota=TASA_IVA_GENERAL),
                name="fin_pref_impuesto_tasa_iva_16_ck",
            ),
        ]
        verbose_name = "Impuesto de concepto de prefactura"
        verbose_name_plural = "Impuestos de conceptos de prefactura"

    def clean(self):
        super().clean()
        if self.impuesto != self.Impuesto.IVA or self.tipo_factor != self.TipoFactor.TASA:
            raise ValidationError("Esta fase solo admite IVA trasladado mediante tasa.")
        if Decimal(self.tasa_cuota) != TASA_IVA_GENERAL:
            raise ValidationError({"tasa_cuota": "La tasa habilitada es IVA 16 %."})
        self.base = Decimal(self.concepto.importe).quantize(
            DINERO_CENTAVOS,
            rounding=ROUND_HALF_UP,
        )
        self.importe = (self.base * TASA_IVA_GENERAL).quantize(
            PRECISION_IMPUESTO,
            rounding=ROUND_HALF_UP,
        )

    def save(self, *args, **kwargs):
        if not getattr(self, "_permitir_guardado_servicio", False):
            raise ValidationError(
                "Los impuestos solo pueden guardarse mediante el servicio de borradores."
            )
        self.impuesto = self.Impuesto.IVA
        self.tipo_factor = self.TipoFactor.TASA
        self.tasa_cuota = TASA_IVA_GENERAL
        self.full_clean()
        return super().save(*args, **kwargs)


class PreparacionPrefacturaVinculada(models.Model):
    """Captura fiscal parcial y auditable, sin alterar la cotización aceptada.

    No es una prefactura ni un CFDI. La prefactura real se crea de forma
    transaccional solamente cuando todas las verificaciones fiscales pasan.
    """

    cotizacion = models.OneToOneField(
        "ventas.Cotizacion", on_delete=models.PROTECT,
        related_name="preparacion_prefactura_vinculada",
    )
    cotizacion_consecutivo = models.PositiveIntegerField(db_index=True, editable=False)
    configuracion_emisor = models.ForeignKey(
        ConfiguracionFiscalEmisor, on_delete=models.PROTECT,
        related_name="preparaciones_prefactura_vinculada",
    )
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="preparaciones_prefactura_vinculada",
    )
    selecciones_fiscales = models.JSONField(default=dict, blank=True)
    condiciones_pago = models.JSONField(default=dict, blank=True)
    observaciones = models.TextField(blank=True, max_length=2000)
    version_control = models.PositiveIntegerField(default=1)
    clave_idempotencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    prefactura_final = models.OneToOneField(
        "finanzas.Prefactura", null=True, blank=True, editable=False,
        on_delete=models.PROTECT, related_name="preparacion_vinculada",
    )
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-actualizada_en", "-pk")
        verbose_name = "Preparación vinculada de prefactura"
        verbose_name_plural = "Preparaciones vinculadas de prefacturas"

    def __str__(self):
        return f"Preparación fiscal de {self.cotizacion_id}"
