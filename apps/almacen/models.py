from decimal import Decimal
import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.db.models import F, Q, Sum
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

    def clean(self):
        super().clean()
        if self.pk and (self.clave != "M" or not self.activo) and ProductoAlmacen.objects.filter(
            unidad_id=self.pk, control_longitudinal=True
        ).exists():
            raise ValidationError("No se puede cambiar la clave M ni desactivar Metro mientras existan productos longitudinales activos.")

    def save(self, *args, **kwargs):
        campos = kwargs.get("update_fields")
        if not self._state.adding and self.pk and (campos is None or {"clave", "activo"}.intersection(campos)):
            using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            with transaction.atomic(using=using):
                type(self).objects.using(using).select_for_update().get(pk=self.pk)
                self.clean()
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)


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

    @property
    def es_operativo(self):
        return self.activo and self.empresa in {
            self.Empresa.GDS,
            self.Empresa.OSFRA,
        }


class UbicacionAlmacen(models.Model):
    class Cara(models.TextChoices):
        FRENTE = "FRENTE", "Frente"
        TRASERO = "TRASERO", "Trasero"
        LATERAL = "LATERAL", "Lateral"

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

    cara = models.CharField(
        max_length=20,
        choices=Cara.choices,
        blank=True,
        null=True,
        help_text="Cara física del rack; puede quedar vacía en ubicaciones no orientadas.",
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Ubicación de almacén"
        verbose_name_plural = "Ubicaciones de almacén"
        ordering = ["almacen__empresa", "almacen__nombre", "nombre"]
        unique_together = ("almacen", "nombre")
        constraints = [
            models.UniqueConstraint(
                fields=["almacen", "rack", "cara", "espacio", "nivel"],
                name="almacen_ubicacion_fisica_unica",
            ),
        ]

    def __str__(self):
        if self.almacen:
            return f"{self.almacen} / {self.nombre}"
        return self.nombre

    @property
    def etiqueta_completa(self):
        if not self.almacen:
            return self.nombre
        return f"{self.almacen.empresa} · {self.almacen.nombre} · {self.nombre}"

    @property
    def es_operativa(self):
        return bool(self.activo and self.almacen and self.almacen.es_operativo)

    @property
    def clave_mapa_almacen(self):
        if not self.almacen:
            return ""
        nombre = self.almacen.nombre.strip().casefold()
        mapas = {
            (AlmacenFisico.Empresa.GDS, "almacén principal".casefold()): "PRINCIPAL",
            (AlmacenFisico.Empresa.GDS, "almacén trasero".casefold()): "TRASERO",
            (AlmacenFisico.Empresa.OSFRA, "bodega 1 planta baja".casefold()): "OSFRA_BODEGA_1",
            (AlmacenFisico.Empresa.OSFRA, "almacén piso 1".casefold()): "OSFRA_PISO_1",
            (AlmacenFisico.Empresa.OSFRA, "bodega 2 terraza".casefold()): "OSFRA_BODEGA_2",
            (AlmacenFisico.Empresa.OSFRA, "almacén trasero".casefold()): "OSFRA_TRASERO",
        }
        if clave := mapas.get((self.almacen.empresa, nombre)):
            return clave
        return ""

    @property
    def nombre_mapa_almacen(self):
        nombres = {
            "PRINCIPAL": "GDS · Almacén Principal",
            "TRASERO": "GDS · Almacén Trasero",
            "OSFRA_BODEGA_1": "OSFRA · Bodega 1 Planta Baja",
            "OSFRA_PISO_1": "OSFRA · Almacén Piso 1",
            "OSFRA_BODEGA_2": "OSFRA · Bodega 2 Terraza",
            "OSFRA_TRASERO": "OSFRA · Almacén Trasero",
        }
        return nombres.get(self.clave_mapa_almacen, "")

    @property
    def clave_zona_mapa(self):
        mapa = self.clave_mapa_almacen
        if not mapa:
            return ""

        rack = (self.rack or "").strip()
        coincidencia_rack = re.fullmatch(r"Rack\s+([A-T])", rack, re.IGNORECASE)
        if coincidencia_rack:
            letra = coincidencia_rack.group(1).upper()
            if (
                (mapa == "PRINCIPAL" and letra <= "R")
                or (mapa == "TRASERO" and letra <= "H")
                or mapa.startswith("OSFRA_")
            ):
                return f"RACK-{letra}"
            return ""

        coincidencia_bobinero = re.fullmatch(
            r"Bobinero\s+([A-C])", rack, re.IGNORECASE
        )
        if mapa == "TRASERO" and coincidencia_bobinero:
            return f"BOBINERO-{coincidencia_bobinero.group(1).upper()}"

        nombre_base = re.sub(
            r"\s*[·-]\s*Espacio\s+\d+\s*$", "", self.nombre, flags=re.IGNORECASE
        ).strip()
        zonas = {
            "PRINCIPAL": {
                "escritorio cámaras": "ESCRITORIO-CAMARAS",
                "cajonera": "CAJONERA",
                "librero": "LIBRERO",
                "área libre": "AREA-LIBRE",
            },
            "TRASERO": {
                "área libre": "AREA-LIBRE",
                "fierros pedaseria": "FIERROS-PEDASERIA",
                "tubos pedaseria": "TUBOS-PEDASERIA",
                "cajón tubos": "CAJON-TUBOS",
                "perchero de escaleras": "PERCHERO-ESCALERAS",
            },
            "OSFRA_BODEGA_1": {
                "área de material": "AREA-MATERIAL",
                "cajas de bobinas": "CAJAS-BOBINAS",
            },
            "OSFRA_PISO_1": {
                "equipo de protección personal": "EPP",
                "perchero de epp": "EPP",
                "zona de cables": "ZONA-CABLES",
                "área de cables": "ZONA-CABLES",
                "herramienta": "HERRAMIENTA",
                "perchero de herramienta": "HERRAMIENTA",
                "escritorio": "ESCRITORIO",
                "lavabo": "LAVABO",
                "área libre izquierda": "AREA-LIBRE-IZQUIERDA",
                "área libre 1": "AREA-LIBRE-IZQUIERDA",
                "área libre derecha": "AREA-LIBRE-DERECHA",
                "área libre 2": "AREA-LIBRE-DERECHA",
            },
            "OSFRA_TRASERO": {
                "perchero de escaleras": "PERCHERO-ESCALERAS",
                "perchero de andamios": "PERCHERO-ANDAMIOS",
            },
        }
        return zonas.get(mapa, {}).get(nombre_base.casefold(), "")

    @property
    def clave_rack_mapa(self):
        """Letra del rack representado en el plano del Almacén Principal GDS."""
        if self.clave_mapa_almacen != "PRINCIPAL":
            return ""
        coincidencia = re.fullmatch(r"RACK-([A-R])", self.clave_zona_mapa)
        return coincidencia.group(1) if coincidencia else ""

    @property
    def tiene_mapa_rack(self):
        return bool(self.clave_mapa_almacen and self.clave_zona_mapa)


class ProductoAlmacen(models.Model):
    class EstadoUso(models.TextChoices):
        NUEVO = "NUEVO", "Nuevo"
        USADO = "USADO", "Usado"
        REACONDICIONADO = "REACONDICIONADO", "Reacondicionado"
        OBSOLETO = "OBSOLETO", "Obsoleto"
        DANADO = "DANADO", "Dañado"
        
    class TipoControl(models.TextChoices):
        SIN_CLASIFICAR = (
            "SIN_CLASIFICAR",
            "Sin clasificar",
        )

        CONSUMIBLE = (
            "CONSUMIBLE",
            "Material / consumible",
        )

        RETORNABLE = (
            "RETORNABLE",
            "Herramienta / equipo retornable",
        )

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
    tipo_control = models.CharField(
        max_length=30,
        choices=TipoControl.choices,
        default=TipoControl.SIN_CLASIFICAR,
        help_text=(
            "Define si el producto sale definitivamente con el servicio "
            "o si debe regresar a Almacén."
        ),
    )
    class ModalidadInventario(models.TextChoices):
        CONVENCIONAL = "CONVENCIONAL", "Convencional"
        LONGITUDINAL = "LONGITUDINAL", "Longitudinal"

    modalidad_inventario = models.CharField(
        max_length=15, choices=ModalidadInventario.choices,
        default=ModalidadInventario.CONVENCIONAL,
        help_text="Longitudinal: catálogo de bobinas, rollos y pedacería por metraje.",
    )
    control_longitudinal = models.BooleanField(default=False, editable=False)
    activacion_longitudinal_en = models.DateTimeField(null=True, blank=True, editable=False)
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
        constraints = [
            models.CheckConstraint(
                condition=Q(control_longitudinal=False)
                | Q(modalidad_inventario="LONGITUDINAL"),
                name="alm_long_control_modalidad",
            ),
            models.CheckConstraint(
                condition=Q(control_longitudinal=False, activacion_longitudinal_en__isnull=True)
                | Q(control_longitudinal=True, activacion_longitudinal_en__isnull=False),
                name="alm_long_control_constancia",
            ),
            models.CheckConstraint(
                condition=Q(
                    modalidad_inventario__in=["CONVENCIONAL", "LONGITUDINAL"]
                ),
                name="alm_modalidad_inventario_valida",
            ),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

    @property
    def imagen_url_protegida(self):
        from apps.ventas.services.media_cotizaciones import url_imagen_protegida

        return url_imagen_protegida(self.imagen)

    @property
    def imagen_referencia_ventas_url_protegida(self):
        from apps.ventas.services.media_cotizaciones import url_imagen_protegida

        return url_imagen_protegida(
            getattr(self, "imagen_referencia_ventas", None)
        )

    @property
    def es_longitudinal(self):
        return self.modalidad_inventario == self.ModalidadInventario.LONGITUDINAL

    def clean(self):
        super().clean()
        if self.modalidad_inventario not in self.ModalidadInventario.values:
            raise ValidationError({"modalidad_inventario": "Modalidad de inventario inválida."})
        if self.control_longitudinal != (self.activacion_longitudinal_en is not None):
            raise ValidationError("El control longitudinal requiere una constancia de activación coherente.")
        if self.control_longitudinal and not self.es_longitudinal:
            raise ValidationError({
                "modalidad_inventario": (
                    "El control longitudinal solo puede activarse en productos "
                    "de modalidad longitudinal."
                )
            })
        if self.pk:
            anterior = type(self).objects.filter(pk=self.pk).values(
                "control_longitudinal", "unidad_id"
            ).first()
            if anterior and anterior["unidad_id"] != self.unidad_id:
                activacion_autorizada = (
                    getattr(self, "_activar_longitudinal_autorizado", False)
                    and not anterior["control_longitudinal"] and self.control_longitudinal
                )
                if not activacion_autorizada and (
                    anterior["control_longitudinal"]
                    or PlanInventarioLongitudinal.objects.filter(producto_id=self.pk).exists()
                ):
                    raise ValidationError({"unidad": "La unidad de medida está protegida por el plan longitudinal. Solo la activación autorizada puede convertirla."})
            if (
                anterior
                and anterior["control_longitudinal"]
                and not self.control_longitudinal
                and (
                    UnidadLongitudinalAlmacen.objects.filter(
                        existencia__producto_id=self.pk
                    ).exists()
                    or ReservaLongitudinalAlmacen.objects.filter(
                        unidad__existencia__producto_id=self.pk
                    ).exists()
                    or MovimientoLongitudinalAlmacen.objects.filter(
                        unidad__existencia__producto_id=self.pk
                    ).exists()
                )
            ):
                raise ValidationError({
                    "control_longitudinal": (
                        "No se puede desactivar: existe historial operativo "
                        "longitudinal."
                    )
                })
        if self.pk and not self.es_longitudinal and (
            PlanInventarioLongitudinal.objects.filter(producto_id=self.pk).exists()
            or RegularizacionLongitudinalAlmacen.objects.filter(producto_id=self.pk).exists()
            or UnidadLongitudinalAlmacen.objects.filter(existencia__producto_id=self.pk).exists()
        ):
            raise ValidationError({"modalidad_inventario": "No se puede cambiar a convencional: existe historial longitudinal."})
        if not self.pk or self.activo:
            return
        if not type(self).objects.filter(pk=self.pk, activo=True).exists():
            return
        posiciones = self.existencias.all()
        if posiciones.filter(
            Q(cantidad_total__gt=0) | Q(cantidad_reservada__gt=0)
        ).exists():
            raise ValidationError({
                "activo": "No se puede desactivar: el producto conserva existencias físicas o reservas."
            })
        if posiciones.filter(reservas_material__estado="ACTIVA").exists():
            raise ValidationError({
                "activo": "No se puede desactivar: existen reservas operativas pendientes."
            })
        if posiciones.filter(detalles_vale_salida__vale__estado="ENTREGADO").exists():
            raise ValidationError({
                "activo": "No se puede desactivar: existe material entregado pendiente de regreso."
            })
        if posiciones.filter(
            cuarentenas_origen__estado__in=["PENDIENTE_REVISION", "REPARACION"]
        ).exists():
            raise ValidationError({
                "activo": "No se puede desactivar: existen materiales pendientes en cuarentena."
            })

    def save(self, *args, **kwargs):
        campos = kwargs.get("update_fields")
        if self._state.adding and self.control_longitudinal:
            using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            with transaction.atomic(using=using):
                if not (getattr(self, "_alta_longitudinal_directa", False)
                        and self.es_longitudinal and self.unidad_id
                        and UnidadMedidaAlmacen.objects.using(using).select_for_update().filter(pk=self.unidad_id, clave="M", activo=True).exists()):
                    raise ValidationError("El control longitudinal se activa mediante el alta de catálogo o el servicio autorizado.")
                self.clean()
                return super().save(*args, **kwargs)
        if self.pk and (campos is None or {"control_longitudinal", "activacion_longitudinal_en", "modalidad_inventario", "unidad", "unidad_id"}.intersection(campos)):
            using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            with transaction.atomic(using=using):
                previo = type(self).objects.using(using).select_for_update().filter(pk=self.pk).first()
                if previo and (previo.control_longitudinal, previo.activacion_longitudinal_en) != (self.control_longitudinal, self.activacion_longitudinal_en):
                    if not (getattr(self, "_activar_longitudinal_autorizado", False) and not previo.control_longitudinal and self.control_longitudinal):
                        raise ValidationError("El control longitudinal solo se activa mediante el servicio autorizado.")
                self.clean()
                return super().save(*args, **kwargs)
        self.clean()
        return super().save(*args, **kwargs)

    @property
    def stock_total(self):
        if hasattr(self, "_stock_total_catalogo"):
            return self._stock_total_catalogo or Decimal("0.00")
        total = self.existencias.filter(
            activo=True,
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        ).aggregate(
            total=Sum("cantidad_total")
        )["total"]

        return total or Decimal("0.00")

    @property
    def stock_reservado(self):
        if hasattr(self, "_stock_reservado_catalogo"):
            return self._stock_reservado_catalogo or Decimal("0.00")
        total = self.existencias.filter(
            activo=True,
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        ).aggregate(
            total=Sum("cantidad_reservada")
        )["total"]

        return total or Decimal("0.00")

    @property
    def stock_disponible(self):
        if hasattr(self, "_stock_disponible_catalogo"):
            return self._stock_disponible_catalogo or Decimal("0.00")
        total = self.existencias.filter(
            activo=True,
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        ).aggregate(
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
        max_digits=13, decimal_places=3, default=Decimal("0.000")
    )

    cantidad_reservada = models.DecimalField(
        max_digits=13, decimal_places=3, default=Decimal("0.000")
    )

    cantidad_disponible = models.DecimalField(
        max_digits=13, decimal_places=3, default=Decimal("0.000")
    )

    observaciones = models.TextField(blank=True, null=True)

    activo = models.BooleanField(default=True)

    oculta_en_listado = models.BooleanField(
        default=False,
        help_text="Preferencia visual para posiciones vacías; no afecta su operatividad.",
    )
    ocultada_en = models.DateTimeField(blank=True, null=True)
    ocultada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="existencias_ocultadas_del_listado",
    )
    restaurada_en = models.DateTimeField(blank=True, null=True)
    restaurada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True,
        related_name="existencias_restauradas_al_listado",
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Existencia de almacén"
        verbose_name_plural = "Existencias de almacén"
        ordering = ["producto__nombre", "ubicacion__nombre"]
        unique_together = ("producto", "ubicacion")
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad_total__gte=0),
                name="almacen_exist_total_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_reservada__gte=0),
                name="almacen_exist_res_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_reservada__lte=F("cantidad_total")),
                name="almacen_exist_res_lte_total",
            ),
            models.CheckConstraint(
                condition=Q(
                    cantidad_disponible=F("cantidad_total") - F("cantidad_reservada")
                ),
                name="almacen_exist_disp_eq_calc",
            ),
        ]

    def __str__(self):
        return f"{self.producto} - {self.ubicacion}"

    @property
    def es_operativa(self):
        return bool(self.activo and self.ubicacion.es_operativa)

    @property
    def oculta_efectiva(self):
        return bool(
            self.oculta_en_listado
            and self.cantidad_total == Decimal("0.00")
            and self.cantidad_reservada == Decimal("0.00")
        )

    def clean(self):
        super().clean()

        cantidad_total = self.cantidad_total or Decimal("0.00")
        cantidad_reservada = self.cantidad_reservada or Decimal("0.00")
        errores = {}

        if cantidad_total < Decimal("0.00"):
            errores["cantidad_total"] = "La cantidad total no puede ser negativa."

        if cantidad_reservada < Decimal("0.00"):
            errores["cantidad_reservada"] = (
                "La cantidad reservada no puede ser negativa."
            )

        if cantidad_reservada > cantidad_total:
            errores["cantidad_reservada"] = (
                "La cantidad reservada no puede superar la existencia total."
            )

        if self.pk and not self.activo and type(self).objects.filter(
            pk=self.pk, activo=True
        ).exists():
            if cantidad_total > 0 or cantidad_reservada > 0:
                errores["activo"] = (
                    "No se puede desactivar una posición con existencias o reservas. "
                    "Utiliza la opción de ocultarla cuando quede vacía."
                )
            elif self.reservas_material.filter(estado="ACTIVA").exists():
                errores["activo"] = "La posición conserva reservas operativas pendientes."
            elif self.detalles_vale_salida.filter(vale__estado="ENTREGADO").exists():
                errores["activo"] = "La posición tiene material entregado pendiente de regreso."
            elif self.cuarentenas_origen.filter(
                estado__in=["PENDIENTE_REVISION", "REPARACION"]
            ).exists():
                errores["activo"] = "La posición tiene materiales pendientes en cuarentena."

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        campos_saldo = {"cantidad_total", "cantidad_reservada", "cantidad_disponible"}
        campos = kwargs.get("update_fields")
        producto = self.producto if self.producto_id else None
        if producto and producto.control_longitudinal and not getattr(
            self, "_sincronizacion_longitudinal_autorizada", False
        ):
            cambia_saldo = self._state.adding or campos is None or bool(
                campos_saldo.intersection(campos)
            )
            if cambia_saldo:
                raise ValidationError(
                    "Los saldos de un producto longitudinal activo se calculan "
                    "exclusivamente desde sus unidades físicas."
                )
        self.clean()
        self.cantidad_disponible = self.cantidad_total - self.cantidad_reservada

        update_fields = campos
        if update_fields and {
            "cantidad_total",
            "cantidad_reservada",
        }.intersection(update_fields):
            kwargs["update_fields"] = set(update_fields) | {"cantidad_disponible"}

        super().save(*args, **kwargs)


def evidencia_movimiento_inventario_upload_to(instance, filename):
    ahora = timezone.now()
    return f"almacen/movimientos/{ahora:%Y/%m}/{filename}"


class MovimientoInventarioAlmacen(models.Model):
    """Movimiento auditable que explica una variación del saldo de inventario.

    Registra entradas manuales, ajustes por conteo y traslados entre posiciones.
    Los demás flujos operativos conservan sus modelos para no reinterpretar su
    historial.
    """

    class Tipo(models.TextChoices):
        ENTRADA_MANUAL = "ENTRADA_MANUAL", "Entrada manual"
        AJUSTE_POSITIVO = "AJUSTE_POSITIVO", "Ajuste positivo"
        AJUSTE_NEGATIVO = "AJUSTE_NEGATIVO", "Ajuste negativo"
        TRASLADO_SALIDA = "TRASLADO_SALIDA", "Traslado (salida)"
        TRASLADO_ENTRADA = "TRASLADO_ENTRADA", "Traslado (entrada)"

    class Origen(models.TextChoices):
        MANUAL = "MANUAL", "Captura manual"
        AJUSTE = "AJUSTE", "Conteo físico"
        TRASLADO = "TRASLADO", "Traslado entre ubicaciones"

    existencia = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="movimientos_inventario",
    )
    tipo = models.CharField(max_length=30, choices=Tipo.choices)
    origen = models.CharField(
        max_length=30,
        choices=Origen.choices,
        default=Origen.MANUAL,
    )
    unidad_historica = models.CharField(max_length=80, blank=True, default="")
    cantidad = models.DecimalField(max_digits=13, decimal_places=3)
    saldo_total_anterior = models.DecimalField(max_digits=13, decimal_places=3)
    saldo_total_posterior = models.DecimalField(max_digits=13, decimal_places=3)
    saldo_reservado = models.DecimalField(max_digits=13, decimal_places=3)
    saldo_disponible_posterior = models.DecimalField(max_digits=13, decimal_places=3)
    motivo = models.TextField()
    referencia_origen = models.CharField(max_length=180, blank=True)
    evidencia = models.FileField(
        upload_to=evidencia_movimiento_inventario_upload_to,
        blank=True,
        null=True,
    )
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    operacion_vinculada = models.UUIDField(
        blank=True,
        null=True,
        db_index=True,
        editable=False,
        help_text="Identifica los movimientos que forman una misma operación.",
    )
    ocultar_origen_vacio = models.BooleanField(
        blank=True,
        null=True,
        help_text="Decisión visual aplicada al origen de un traslado total.",
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="movimientos_inventario_almacen_registrados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Movimiento de inventario"
        verbose_name_plural = "Movimientos de inventario"
        ordering = ["-creado_en", "-pk"]
        indexes = [
            models.Index(fields=["existencia", "-creado_en"]),
            models.Index(fields=["tipo", "-creado_en"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="almacen_mov_inv_cantidad_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(saldo_total_anterior__gte=0),
                name="almacen_mov_inv_saldo_ant_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(saldo_total_posterior__gte=0),
                name="almacen_mov_inv_saldo_post_gte_0",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} - {self.existencia} - {self.cantidad}"


class ValidacionRequisicionAlmacen(models.Model):
    class EstadoValidacion(models.TextChoices):
        PENDIENTE_VALIDAR = "PENDIENTE_VALIDAR", "Pendiente de validar"
        DISPONIBLE_EXACTO = "DISPONIBLE_EXACTO", "Disponible exacto"
        DISPONIBLE_PARCIAL = "DISPONIBLE_PARCIAL", "Disponible parcial"
        NO_DISPONIBLE = "NO_DISPONIBLE", "No disponible"
        NO_REGISTRADO = "NO_REGISTRADO", "No existe en almacén"
        ALTERNATIVA_PROPUESTA = "ALTERNATIVA_PROPUESTA", "Alternativa propuesta"
        ENVIAR_A_COMPRAS = "ENVIAR_A_COMPRAS", "Enviar a compras"

    class DecisionProyectos(models.TextChoices):
        PENDIENTE = (
            "PENDIENTE",
            "Pendiente de decisión",
        )

        # ============================================================
        # DECISIONES OPERATIVAS NUEVAS
        # ============================================================

        USAR_EXISTENCIA = (
            "USAR_EXISTENCIA",
            "Usar material disponible",
        )

        USAR_PARCIAL_Y_COMPRAR = (
            "USAR_PARCIAL_Y_COMPRAR",
            "Usar disponible y comprar faltante",
        )

        COMPRAR_TODO = (
            "COMPRAR_TODO",
            "Comprar toda la cantidad",
        )

        ACEPTAR_ALTERNATIVA = (
            "ACEPTAR_ALTERNATIVA",
            "Usar alternativa propuesta",
        )

        COMPRAR_SOLICITADO = (
            "COMPRAR_SOLICITADO",
            "Comprar material solicitado",
        )

        CONTINUAR_CON_DISPONIBLE = (
            "CONTINUAR_CON_DISPONIBLE",
            "Continuar con lo disponible",
        )

        CONTINUAR_SIN_MATERIAL = (
            "CONTINUAR_SIN_MATERIAL",
            "Continuar sin este material",
        )


        # ============================================================
        # VALORES ANTERIORES
        # Se conservan temporalmente para no romper registros
        # que ya tengan estas decisiones guardadas.
        # La nueva interfaz ya no los mostrará.
        # ============================================================

        SIN_ACCION = (
            "SIN_ACCION",
            "Sin acción requerida",
        )

        RECHAZAR_ALTERNATIVA = (
            "RECHAZAR_ALTERNATIVA",
            "Rechazar alternativa",
        )

        ENVIAR_A_COMPRAS = (
            "ENVIAR_A_COMPRAS",
            "Enviar a compras",
        )

        CONTINUAR = (
            "CONTINUAR",
            "Continuar operación",
        )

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

    decision_proyectos = models.CharField(
        max_length=40, choices=DecisionProyectos.choices, default=DecisionProyectos.PENDIENTE
    )

    decision_proyectos_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="decisiones_validacion_almacen_proyectos",
    )

    fecha_decision_proyectos = models.DateTimeField(blank=True, null=True)

    observaciones_proyectos = models.TextField(blank=True, null=True)

    requiere_decision_proyectos = models.BooleanField(default=False)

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
            self.requiere_decision_proyectos = True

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
            if self.decision_proyectos == self.DecisionProyectos.PENDIENTE:
                self.requiere_decision_proyectos = True

        if self.estado == self.EstadoValidacion.DISPONIBLE_EXACTO:
            if self.cantidad_a_comprar <= Decimal("0.00"):
                if self.decision_proyectos == self.DecisionProyectos.PENDIENTE:
                    self.decision_proyectos = self.DecisionProyectos.SIN_ACCION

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


class PreparacionServicioAlmacen(models.Model):

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de preparar"
        EN_PREPARACION = "EN_PREPARACION", "En preparación"
        ESPERANDO_MATERIAL = "ESPERANDO_MATERIAL", "Esperando material"
        LISTA_ENTREGA = "LISTA_ENTREGA", "Lista para entregar"
        ENTREGADA = "ENTREGADA", "Entregada"
        CANCELADA = "CANCELADA", "Cancelada"

    requisicion = models.ForeignKey(
        "ventas.RequisicionMaterialVenta",
        on_delete=models.PROTECT,
        related_name="preparaciones_almacen",
    )

    numero_visita = models.PositiveIntegerField(default=1)

    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="visitas_almacen_solicitadas",
    )

    fecha_solicitud = models.DateTimeField(blank=True, null=True)
    fecha_programada = models.DateField(
        blank=True,
        null=True,
    )

    hora_programada = models.TimeField(
        blank=True,
        null=True,
    )

    observaciones_programacion = models.TextField(
        blank=True,
        null=True,
    )

    programada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="visitas_servicio_programadas",
    )

    fecha_programacion = models.DateTimeField(
        blank=True,
        null=True,
    )

    instaladores_programados = models.ManyToManyField(
        "recursos_humanos.Trabajador",
        blank=True,
        related_name="visitas_servicio_asignadas",
    )

    participantes_adicionales = models.ManyToManyField(
        "recursos_humanos.Trabajador",
        blank=True,
        related_name="visitas_servicio_como_participante",
    )

    instaladores_operativos = models.ManyToManyField(
        "recursos_humanos.PersonaOperativa",
        blank=True,
        related_name="visitas_servicio_responsable",
    )

    participantes_operativos = models.ManyToManyField(
        "recursos_humanos.PersonaOperativa",
        blank=True,
        related_name="visitas_servicio_acompanante",
    )

    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )

    iniciada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="preparaciones_almacen_iniciadas",
    )

    fecha_inicio = models.DateTimeField(
        blank=True,
        null=True,
    )

    lista_entrega_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="preparaciones_almacen_listas",
    )

    fecha_lista_entrega = models.DateTimeField(
        blank=True,
        null=True,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Preparación de servicio en almacén"
        verbose_name_plural = "Preparaciones de servicios en almacén"
        ordering = ["-creado_en"]
        constraints = [
            models.UniqueConstraint(
                fields=["requisicion", "numero_visita"],
                name="almacen_preparacion_visita_unica",
            ),
        ]

    def __str__(self):
        return (
            f"Preparación {self.requisicion.folio} "
            f"- Visita {self.numero_visita} - {self.get_estado_display()}"
        )

    @property
    def vale_salida(self):
        """Vale inicial, conservado como acceso compatible para el flujo histórico."""
        return self.vales_salida.order_by("numero_salida", "pk").first()


class ParticipacionServicioAlmacen(models.Model):
    """Asignación auditable de una persona a una visita de servicio.

    Las relaciones M2M de ``PreparacionServicioAlmacen`` siguen siendo la
    asignación funcional e histórica. Este modelo conserva los hitos que una
    M2M no puede expresar: inicio efectivo, liberación individual y
    cancelación de una reserva de agenda.
    """

    class Rol(models.TextChoices):
        RESPONSABLE_TECNICO = "RESPONSABLE_TECNICO", "Responsable técnico"
        PARTICIPANTE_ADICIONAL = "PARTICIPANTE_ADICIONAL", "Participante adicional"

    class Estado(models.TextChoices):
        ASIGNADA = "ASIGNADA", "Asignada"
        LIBERADA = "LIBERADA", "Liberada"
        CANCELADA = "CANCELADA", "Cancelada"

    preparacion = models.ForeignKey(
        PreparacionServicioAlmacen,
        on_delete=models.PROTECT,
        related_name="participaciones_personal",
    )
    trabajador = models.ForeignKey(
        "recursos_humanos.Trabajador",
        on_delete=models.PROTECT,
        related_name="participaciones_servicio_almacen",
        blank=True,
        null=True,
    )
    persona_operativa = models.ForeignKey(
        "recursos_humanos.PersonaOperativa",
        on_delete=models.PROTECT,
        related_name="participaciones_servicio_almacen",
        blank=True,
        null=True,
    )
    rol = models.CharField(max_length=30, choices=Rol.choices)
    inicio_programado = models.DateTimeField()
    asignada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="participaciones_servicio_asignadas",
    )
    fecha_asignacion = models.DateTimeField(default=timezone.now)
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ASIGNADA,
    )
    liberada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="participaciones_servicio_liberadas",
    )
    fecha_liberacion = models.DateTimeField(blank=True, null=True)
    motivo_liberacion = models.TextField(blank=True, null=True)
    fecha_cancelacion = models.DateTimeField(blank=True, null=True)
    motivo_cancelacion = models.TextField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Participación en servicio"
        verbose_name_plural = "Participaciones en servicios"
        ordering = ["inicio_programado", "pk"]
        indexes = [
            models.Index(fields=["trabajador", "estado", "inicio_programado"]),
            models.Index(fields=["persona_operativa", "estado", "inicio_programado"]),
            models.Index(fields=["preparacion", "estado"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(trabajador__isnull=False)
                    | models.Q(persona_operativa__isnull=False)
                ),
                name="almacen_participacion_con_persona",
            ),
        ]

    @property
    def persona_participante(self):
        return self.persona_operativa or self.trabajador

    def __str__(self):
        return f"{self.preparacion} - {self.persona_participante} - {self.get_rol_display()}"


class SolicitudReprogramacionAlmacen(models.Model):
    """Solicitud auditable de adelanto; nunca modifica por sí misma la visita."""

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ATENDIDA = "ATENDIDA", "Atendida por reprogramación"

    preparacion = models.ForeignKey(
        PreparacionServicioAlmacen,
        on_delete=models.PROTECT,
        related_name="solicitudes_reprogramacion_almacen",
    )
    clave_programacion = models.CharField(max_length=180, unique=True)
    horario_vigente = models.DateTimeField()
    horario_solicitado = models.DateTimeField()
    horario_minimo = models.DateTimeField()
    motivo = models.TextField()
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="solicitudes_reprogramacion_almacen_creadas",
    )
    creada_en = models.DateTimeField(default=timezone.now)
    atendida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="solicitudes_reprogramacion_almacen_atendidas",
    )
    atendida_en = models.DateTimeField(blank=True, null=True)
    horario_aplicado = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-creada_en", "-pk"]
        indexes = [
            models.Index(fields=["preparacion", "estado"], name="almacen_sol_prepara_3d886e_idx"),
            models.Index(fields=["estado", "creada_en"], name="almacen_sol_estado_35c7d8_idx"),
        ]

    def __str__(self):
        return f"{self.preparacion} - {self.get_estado_display()}"

class PreparacionServicioDetalle(models.Model):
    
    class Origen(models.TextChoices):
        COTIZACION = (
            "COTIZACION",
            "Cotización",
        )

        EXTRA = (
            "EXTRA",
            "Material extra",
        )

        HERRAMIENTA = (
            "HERRAMIENTA",
            "Herramienta adicional",
        )

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        PARCIAL = "PARCIAL", "Apartado parcialmente"
        APARTADO = "APARTADO", "Material apartado"
        PENDIENTE_MATERIAL = "PENDIENTE_MATERIAL", "Pendiente de material"
        OMITIDO = "OMITIDO", "No requerido para iniciar"

    preparacion = models.ForeignKey(
        PreparacionServicioAlmacen,
        on_delete=models.CASCADE,
        related_name="detalles",
    )
    origen = models.CharField(
        max_length=20,
        choices=Origen.choices,
        default=Origen.COTIZACION,
    )

    detalle_requisicion = models.ForeignKey(
        "ventas.RequisicionMaterialVentaDetalle",
        on_delete=models.PROTECT,
        related_name="preparaciones_almacen",
        blank=True,
        null=True,
    )

    producto = models.ForeignKey(
        ProductoAlmacen,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="preparaciones_servicio",
    )

    cantidad_cotizada = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    cantidad_objetivo = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text=(
            "Cantidad que Almacén realmente planea preparar. "
            "Puede ser mayor que la cantidad cotizada."
        ),
    )

    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )
    agregado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="elementos_preparacion_agregados",
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Detalle de preparación de servicio"
        verbose_name_plural = "Detalles de preparación de servicios"
        ordering = [
            "creado_en",
            "id",
        ]

    def __str__(self):

        if self.detalle_requisicion:
            referencia = (
                f"Partida {self.detalle_requisicion.partida}"
            )

        elif self.producto:
            referencia = self.producto.nombre

        else:
            referencia = "Elemento adicional"

        return (
            f"{self.preparacion.requisicion.folio} "
            f"- {referencia}"
        )

    @property
    def cantidad_reservada(self):
        total = self.reservas.filter(
            estado=ReservaMaterialAlmacen.Estado.ACTIVA
        ).aggregate(total=Sum("cantidad"))["total"]

        return total or Decimal("0.00")

    @property
    def cantidad_pendiente(self):
        pendiente = (
            self.cantidad_objetivo or Decimal("0.00")
        ) - self.cantidad_reservada

        if pendiente < Decimal("0.00"):
            return Decimal("0.00")

        return pendiente


class ReservaMaterialAlmacen(models.Model):

    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Reservada"
        LIBERADA = "LIBERADA", "Liberada"
        CONSUMIDA = "CONSUMIDA", "Entregada"
        CANCELADA = "CANCELADA", "Cancelada"

    detalle_preparacion = models.ForeignKey(
        PreparacionServicioDetalle,
        on_delete=models.CASCADE,
        related_name="reservas",
    )

    existencia = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="reservas_material",
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ACTIVA,
    )

    reservada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="reservas_almacen_realizadas",
    )

    fecha_reserva = models.DateTimeField(
        auto_now_add=True,
    )

    liberada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="reservas_almacen_liberadas",
    )

    fecha_liberacion = models.DateTimeField(
        blank=True,
        null=True,
    )

    consumida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="reservas_almacen_consumidas",
    )

    fecha_consumo = models.DateTimeField(
        blank=True,
        null=True,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Reserva de material"
        verbose_name_plural = "Reservas de materiales"
        ordering = ["-fecha_reserva"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="almacen_reserva_cantidad_gt_0",
            ),
        ]

    def __str__(self):
        return (
            f"{self.detalle_preparacion.preparacion.requisicion.folio} "
            f"- {self.existencia.producto.nombre} "
            f"- {self.cantidad}"
        )


class ValeSalidaAlmacen(models.Model):
    class TipoSalida(models.TextChoices):
        INICIAL = "INICIAL", "Salida inicial"
        ADICIONAL = "ADICIONAL", "Salida adicional en sitio"

    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Borrador"
        IMPRESO = "IMPRESO", "Impreso / pendiente de evidencias"
        ENTREGADO = "ENTREGADO", "Entregado"
        VISITA_TERMINADA = "VISITA_TERMINADA", "Visita terminada"
        CANCELADO = "CANCELADO", "Cancelado"

    """
    Documento que deja evidencia de la entrega física de una
    preparación de Almacén.

    Una preparación puede producir un vale inicial y salidas adicionales.
    Imprimir o reimprimir este vale NO modifica inventario.
    """

    preparacion = models.ForeignKey(
        PreparacionServicioAlmacen,
        on_delete=models.PROTECT,
        related_name="vales_salida",
    )

    numero_salida = models.PositiveIntegerField(default=1)

    tipo_salida = models.CharField(
        max_length=20,
        choices=TipoSalida.choices,
        default=TipoSalida.INICIAL,
    )

    folio = models.CharField(
        max_length=50,
        unique=True,
    )

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.BORRADOR,
    )

    generado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="vales_almacen_generados",
    )

    fecha_generacion = models.DateTimeField(blank=True, null=True)

    entregado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="vales_almacen_entregados",
    )

    recibido_por_nombre = models.CharField(
        max_length=180,
        blank=True,
        null=True,
        help_text=(
            "Nombre de la persona o instalador que recibió "
            "físicamente el material."
        ),
    )
    receptor_persona = models.ForeignKey(
        "recursos_humanos.PersonaOperativa",
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name="vales_material_recibidos",
    )

    fecha_entrega = models.DateTimeField(blank=True, null=True)

    fecha_visita_terminada = models.DateTimeField(blank=True, null=True)

    visita_terminada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="visitas_almacen_terminadas",
    )

    numero_impresiones = models.PositiveIntegerField(default=0)
    fecha_ultima_impresion = models.DateTimeField(blank=True, null=True)

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    actualizado_en = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Vale de salida de almacén"
        verbose_name_plural = "Vales de salida de almacén"
        ordering = [
            "-creado_en",
            "-pk",
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["preparacion", "numero_salida"],
                name="almacen_vale_numero_salida_unico",
            ),
        ]

    def __str__(self):
        return self.folio


class ValeSalidaAlmacenDetalle(models.Model):
    """
    Fotografía histórica de cada reserva que salió físicamente
    del Almacén al confirmar una entrega.
    """

    vale = models.ForeignKey(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles",
    )

    reserva = models.OneToOneField(
        ReservaMaterialAlmacen,
        on_delete=models.PROTECT,
        related_name="detalle_vale_salida",
    )

    detalle_preparacion = models.ForeignKey(
        PreparacionServicioDetalle,
        on_delete=models.PROTECT,
        related_name="detalles_vale_salida",
    )

    producto = models.ForeignKey(
        ProductoAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_vale_salida",
    )

    existencia_origen = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_vale_salida",
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    tipo_control = models.CharField(
        max_length=30,
        choices=ProductoAlmacen.TipoControl.choices,
    )

    origen_preparacion = models.CharField(
        max_length=20,
        choices=PreparacionServicioDetalle.Origen.choices,
    )

    # ============================================================
    # SNAPSHOT
    #
    # El vale debe conservar lo que se entregó aunque después
    # alguien cambie nombre, código o unidad del producto.
    # ============================================================

    producto_nombre = models.CharField(
        max_length=255,
    )

    producto_codigo = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    unidad = models.CharField(
        max_length=100,
        blank=True,
        null=True,
    )

    observaciones_salida = models.TextField(blank=True, null=True)

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        verbose_name = "Detalle de vale de salida"
        verbose_name_plural = "Detalles de vales de salida"
        ordering = [
            "pk",
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="almacen_vale_detalle_cantidad_gt_0",
            ),
        ]

    def __str__(self):
        return (
            f"{self.vale.folio} - "
            f"{self.producto_nombre} - "
            f"{self.cantidad}"
        )

    @property
    def imagen_vale(self):
        """Imagen operativa de Almacén o, como respaldo, la de cotización."""
        if self.producto and self.producto.imagen:
            return self.producto.imagen

        preparacion = self.detalle_preparacion
        detalle_requisicion = (
            preparacion.detalle_requisicion if preparacion else None
        )
        detalle_cotizacion = (
            getattr(detalle_requisicion, "cotizacion_detalle", None)
            if detalle_requisicion else None
        )
        if detalle_cotizacion:
            return detalle_cotizacion.imagen_cotizacion
        return None

    @property
    def imagen_vale_url_protegida(self):
        """URL autenticada para la referencia visual usada en la devolución."""
        from apps.ventas.services.media_cotizaciones import url_imagen_protegida

        return url_imagen_protegida(self.imagen_vale)


class ValeSalidaAlmacenInstalador(models.Model):
    vale = models.ForeignKey(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="instaladores",
    )
    trabajador = models.ForeignKey(
        "recursos_humanos.Trabajador",
        on_delete=models.PROTECT,
        related_name="vales_salida_almacen",
        blank=True,
        null=True,
    )
    persona_operativa = models.ForeignKey(
        "recursos_humanos.PersonaOperativa",
        on_delete=models.PROTECT,
        related_name="vales_salida_almacen",
        blank=True,
        null=True,
    )
    nombre_snapshot = models.CharField(max_length=255)
    puesto_snapshot = models.CharField(max_length=120)
    es_custodio = models.BooleanField(default=False)
    fecha_asignacion_custodia = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = "Instalador de vale de salida"
        verbose_name_plural = "Instaladores de vales de salida"
        constraints = [
            models.UniqueConstraint(
                fields=["vale", "trabajador"],
                name="almacen_vale_instalador_unico",
            ),
            models.UniqueConstraint(
                fields=["vale", "persona_operativa"],
                name="almacen_vale_persona_unica",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(trabajador__isnull=False)
                    | models.Q(persona_operativa__isnull=False)
                ),
                name="almacen_vale_instalador_con_persona",
            ),
        ]

    def __str__(self):
        return f"{self.vale.folio} - {self.nombre_snapshot}"


def evidencia_entrega_upload_to(instance, filename):
    return f"almacen/evidencias_entrega/{instance.vale_id}/{filename}"


class EvidenciaEntregaAlmacen(models.Model):
    class Tipo(models.TextChoices):
        MATERIAL_CONJUNTO = "MATERIAL_CONJUNTO", "Material en conjunto"
        HERRAMIENTA_DETALLE = "HERRAMIENTA_DETALLE", "Herramienta / condición"
        VALE_FIRMADO = "VALE_FIRMADO", "Vale firmado"

    vale = models.ForeignKey(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="evidencias",
    )
    tipo = models.CharField(max_length=30, choices=Tipo.choices)
    archivo = models.FileField(upload_to=evidencia_entrega_upload_to)
    observaciones = models.TextField(blank=True, null=True)
    cargada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="evidencias_entrega_almacen_cargadas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]

    def __str__(self):
        return f"{self.vale.folio} - {self.get_tipo_display()}"


class PrestamoHerramientaAlmacen(models.Model):
    """
    Controla material RETORNABLE que salió físicamente del almacén
    y permanece prestado hasta su devolución.
    """

    class Estado(models.TextChoices):
        PRESTADO = (
            "PRESTADO",
            "Prestado",
        )

        DEVOLUCION_PARCIAL = (
            "DEVOLUCION_PARCIAL",
            "Devuelto parcialmente",
        )

        DEVUELTO = (
            "DEVUELTO",
            "Devuelto",
        )

    detalle_vale = models.OneToOneField(
        ValeSalidaAlmacenDetalle,
        on_delete=models.PROTECT,
        related_name="prestamo_herramienta",
    )

    cantidad_prestada = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    cantidad_devuelta = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.PRESTADO,
    )

    fecha_prestamo = models.DateTimeField()

    fecha_ultima_devolucion = models.DateTimeField(
        blank=True,
        null=True,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    actualizado_en = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Préstamo de herramienta de almacén"
        verbose_name_plural = "Préstamos de herramientas de almacén"
        ordering = [
            "-fecha_prestamo",
            "-pk",
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad_prestada__gt=0),
                name="almacen_prestamo_cantidad_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_devuelta__gte=0),
                name="almacen_prestamo_devuelta_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(
                    cantidad_devuelta__lte=F("cantidad_prestada")
                ),
                name="almacen_prestamo_devuelta_lte_prestada",
            ),
        ]

    def __str__(self):
        return (
            f"{self.detalle_vale.vale.folio} - "
            f"{self.detalle_vale.producto_nombre}"
        )


class DevolucionAlmacen(models.Model):
    vale = models.ForeignKey(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="devoluciones",
    )
    clave_idempotencia = models.UUIDField(unique=True)
    recibida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="devoluciones_almacen_recibidas",
    )
    fecha_recepcion = models.DateTimeField(default=timezone.now)
    observaciones = models.TextField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_recepcion", "-pk"]

    def __str__(self):
        return f"Devolución {self.pk} - {self.vale.folio}"


def evidencia_conclusion_visita_upload_to(instance, filename):
    return f"almacen/conclusiones_visita/{instance.vale_id}/{filename}"


class ConclusionVisitaAlmacen(models.Model):
    class Resultado(models.TextChoices):
        REQUIERE_OTRA_VISITA = "REQUIERE_OTRA_VISITA", "Requiere otra visita"
        TRABAJO_CONCLUIDO = "TRABAJO_CONCLUIDO", "Trabajo concluido"

    vale = models.OneToOneField(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="conclusion_visita",
    )
    resultado = models.CharField(max_length=30, choices=Resultado.choices)
    resumen_trabajo = models.TextField()
    pendientes = models.TextField(blank=True, null=True)
    evidencia_final = models.FileField(
        upload_to=evidencia_conclusion_visita_upload_to,
        blank=True,
        null=True,
    )
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="conclusiones_visita_almacen",
    )
    fecha_conclusion = models.DateTimeField(default=timezone.now)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Conclusión de visita"
        verbose_name_plural = "Conclusiones de visita"
        ordering = ["-fecha_conclusion", "-pk"]

    def __str__(self):
        return f"{self.vale.folio} - {self.get_resultado_display()}"


class DevolucionAlmacenDetalle(models.Model):
    class Condicion(models.TextChoices):
        BUENO = "BUENO", "En buen estado"
        DANADO = "DANADO", "Dañado"
        INCOMPLETO = "INCOMPLETO", "Incompleto"
        PERDIDO = "PERDIDO", "No regresó / perdido"
        CONSUMIDO = "CONSUMIDO", "Utilizado en el servicio"

    devolucion = models.ForeignKey(
        DevolucionAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles",
    )
    detalle_vale = models.ForeignKey(
        ValeSalidaAlmacenDetalle,
        on_delete=models.PROTECT,
        related_name="detalles_devolucion",
    )
    existencia_destino = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="devoluciones_recibidas",
        blank=True,
        null=True,
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    condicion = models.CharField(
        max_length=20,
        choices=Condicion.choices,
        default=Condicion.BUENO,
    )
    observaciones = models.TextField(blank=True, null=True)
    anulada = models.BooleanField(default=False)
    anulada_en = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="almacen_devolucion_cantidad_gt_0",
            ),
        ]

    def __str__(self):
        return f"{self.devolucion} - {self.detalle_vale.producto_nombre}"


def evidencia_devolucion_upload_to(instance, filename):
    return (
        f"almacen/evidencias_devolucion/"
        f"{instance.devolucion_id}/"
        f"{filename}"
    )


class EvidenciaDevolucionAlmacen(models.Model):

    class Tipo(models.TextChoices):

        GENERAL_REGRESO = (
            "GENERAL_REGRESO",
            "Material regresado en conjunto",
        )

        HERRAMIENTA_RETORNABLE = (
            "HERRAMIENTA_RETORNABLE",
            "Herramienta retornable",
        )

        CONDICION = (
            "CONDICION",
            "Evidencia de condición",
        )

    devolucion = models.ForeignKey(
        DevolucionAlmacen,
        on_delete=models.PROTECT,
        related_name="evidencias",
    )

    detalle_vale = models.ForeignKey(
        ValeSalidaAlmacenDetalle,
        on_delete=models.PROTECT,
        related_name="evidencias_devolucion",
        blank=True,
        null=True,
        help_text=(
            "Partida concreta cuando la fotografía corresponde "
            "a una herramienta o condición específica."
        ),
    )

    tipo = models.CharField(
        max_length=30,
        choices=Tipo.choices,
    )

    archivo = models.FileField(
        upload_to=evidencia_devolucion_upload_to,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    cargada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="evidencias_devolucion_almacen_cargadas",
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = [
            "creado_en",
            "pk",
        ]

    def __str__(self):
        return (
            f"{self.devolucion} - "
            f"{self.get_tipo_display()}"
        )

class CuarentenaAlmacen(models.Model):

    class Estado(models.TextChoices):

        PENDIENTE_REVISION = (
            "PENDIENTE_REVISION",
            "Pendiente de revisión",
        )

        REINTEGRADA = (
            "REINTEGRADA",
            "Reintegrada a inventario",
        )

        BAJA = (
            "BAJA",
            "Baja definitiva",
        )

        REPARACION = (
            "REPARACION",
            "En reparación",
        )

        ANULADA = "ANULADA", "Anulada por corrección"

    detalle_devolucion = models.OneToOneField(
        DevolucionAlmacenDetalle,
        on_delete=models.PROTECT,
        related_name="cuarentena",
    )

    producto = models.ForeignKey(
        ProductoAlmacen,
        on_delete=models.PROTECT,
        related_name="cuarentenas",
    )

    existencia_origen = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="cuarentenas_origen",
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.PENDIENTE_REVISION,
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
    )

    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cuarentenas_almacen_creadas",
    )

    resuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="cuarentenas_almacen_resueltas",
    )

    resolucion = models.TextField(blank=True, null=True)

    fecha_resolucion = models.DateTimeField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    actualizado_en = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Cuarentena de almacén"
        verbose_name_plural = "Cuarentenas de almacén"
        ordering = [
            "-creado_en",
            "-pk",
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="almacen_cuarentena_cantidad_gt_0",
            ),
        ]

    def __str__(self):
        return (
            f"{self.producto.nombre} - "
            f"{self.cantidad} - "
            f"{self.get_estado_display()}"
        )

class IncidenciaDevolucionAlmacen(models.Model):

    class Tipo(models.TextChoices):

        DANIO = (
            "DANIO",
            "Material dañado",
        )

        INCOMPLETO = (
            "INCOMPLETO",
            "Material incompleto",
        )

        PERDIDA = (
            "PERDIDA",
            "Material perdido / no regresó",
        )

    class Estado(models.TextChoices):

        ABIERTA = (
            "ABIERTA",
            "Abierta",
        )

        RESUELTA = (
            "RESUELTA",
            "Resuelta",
        )

        CANCELADA = (
            "CANCELADA",
            "Cancelada",
        )

    vale = models.ForeignKey(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="incidencias_devolucion",
    )

    devolucion = models.ForeignKey(
        DevolucionAlmacen,
        on_delete=models.PROTECT,
        related_name="incidencias",
        blank=True,
        null=True,
    )

    detalle_vale = models.ForeignKey(
        ValeSalidaAlmacenDetalle,
        on_delete=models.PROTECT,
        related_name="incidencias_devolucion",
    )

    tipo = models.CharField(
        max_length=20,
        choices=Tipo.choices,
    )

    cantidad = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    descripcion = models.TextField()

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ABIERTA,
    )

    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="incidencias_devolucion_creadas",
    )

    resuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="incidencias_devolucion_resueltas",
    )

    resolucion = models.TextField(blank=True, null=True)

    instaladores = models.ManyToManyField(
        ValeSalidaAlmacenInstalador,
        blank=True,
        related_name="incidencias_devolucion",
    )

    fecha_resolucion = models.DateTimeField(
        blank=True,
        null=True,
    )

    creado_en = models.DateTimeField(
        auto_now_add=True,
    )

    actualizado_en = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        verbose_name = "Incidencia de devolución"
        verbose_name_plural = "Incidencias de devoluciones"
        ordering = [
            "-creado_en",
            "-pk",
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0),
                name="almacen_incidencia_devolucion_cantidad_gt_0",
            ),
        ]

    def __str__(self):
        return (
            f"{self.vale.folio} - "
            f"{self.detalle_vale.producto_nombre} - "
            f"{self.get_tipo_display()}"
        )


class CorreccionDevolucionAlmacen(models.Model):
    class Estado(models.TextChoices):
        SOLICITADA = "SOLICITADA", "Pendiente de autorización"
        AUTORIZADA = "AUTORIZADA", "Autorizada y aplicada"
        RECHAZADA = "RECHAZADA", "Rechazada"

    detalle_devolucion = models.OneToOneField(
        DevolucionAlmacenDetalle, on_delete=models.PROTECT, related_name="correccion",
        blank=True, null=True,
    )
    incidencia_perdida = models.OneToOneField(
        IncidenciaDevolucionAlmacen, on_delete=models.PROTECT, related_name="correccion_captura",
        blank=True, null=True,
    )
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.SOLICITADA)
    motivo = models.TextField()
    resolucion = models.TextField(blank=True, null=True)
    solicitada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="correcciones_devolucion_solicitadas")
    autorizada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="correcciones_devolucion_autorizadas")
    fecha_solicitud = models.DateTimeField(default=timezone.now)
    fecha_resolucion = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = "Corrección de devolución"
        verbose_name_plural = "Correcciones de devoluciones"
        ordering = ["-fecha_solicitud", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(detalle_devolucion__isnull=False) & Q(incidencia_perdida__isnull=True))
                    | (Q(detalle_devolucion__isnull=True) & Q(incidencia_perdida__isnull=False))
                ),
                name="almacen_correccion_devolucion_un_origen",
            )
        ]

    @property
    def vale(self):
        if self.detalle_devolucion_id:
            return self.detalle_devolucion.devolucion.vale
        return self.incidencia_perdida.vale


def formato_baja_upload_to(instance, filename):
    return f"almacen/bajas/{instance.folio or instance.pk}/firmado/{filename}"


class BajaAlmacen(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = "BORRADOR", "Preparando relación"
        PENDIENTE_FIRMA = "PENDIENTE_FIRMA", "Pendiente de firma"
        FIRMADA = "FIRMADA", "Formato firmado"
        APLICADA = "APLICADA", "Baja aplicada"
        CANCELADA = "CANCELADA", "Cancelada"

    folio = models.CharField(max_length=30, unique=True, blank=True, null=True)
    estado = models.CharField(max_length=25, choices=Estado.choices, default=Estado.BORRADOR)
    fecha = models.DateField(default=timezone.localdate)
    observaciones = models.TextField(blank=True, null=True)
    formato_firmado = models.FileField(upload_to=formato_baja_upload_to, blank=True, null=True)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bajas_almacen_creadas")
    formato_cargado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="formatos_baja_cargados")
    aplicada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="bajas_almacen_aplicadas")
    fecha_formato_cargado = models.DateTimeField(blank=True, null=True)
    fecha_aplicacion = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Baja de almacén"
        verbose_name_plural = "Bajas de almacén"
        ordering = ["-creado_en", "-pk"]

    def __str__(self):
        return self.folio or f"Relación de baja #{self.pk}"


class BajaAlmacenDetalle(models.Model):
    baja = models.ForeignKey(BajaAlmacen, on_delete=models.PROTECT, related_name="detalles")
    cuarentena = models.OneToOneField(CuarentenaAlmacen, on_delete=models.PROTECT, related_name="solicitud_baja")
    motivo = models.TextField()
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Detalle de baja de almacén"
        verbose_name_plural = "Detalles de bajas de almacén"
        ordering = ["pk"]

    def __str__(self):
        return f"{self.baja} - {self.cuarentena.producto}"

class CorreccionValidacionAlmacen(models.Model):

    class Estado(models.TextChoices):
        ABIERTA = "ABIERTA", "Pendiente de corregir"
        CERRADA = "CERRADA", "Corrección terminada"
        CANCELADA = "CANCELADA", "Cancelada"

    validacion = models.ForeignKey(
        ValidacionRequisicionAlmacen,
        on_delete=models.CASCADE,
        related_name="correcciones",
    )

    motivo = models.TextField()

    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ABIERTA,
    )

    datos_anteriores = models.JSONField(
        default=dict,
        blank=True,
        help_text="Copia del resultado antes de reabrir la partida.",
    )

    datos_corregidos = models.JSONField(
        default=dict,
        blank=True,
        help_text="Copia del resultado después de realizar la corrección.",
    )

    reabierta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validaciones_almacen_reabiertas",
    )

    fecha_reapertura = models.DateTimeField(auto_now_add=True)

    corregida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="correcciones_validacion_almacen_realizadas",
    )

    fecha_correccion = models.DateTimeField(
        null=True,
        blank=True,
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Corrección de validación de almacén"
        verbose_name_plural = "Correcciones de validaciones de almacén"
        ordering = ["-fecha_reapertura"]

    def __str__(self):
        return (
            f"Corrección partida "
            f"{self.validacion.detalle_requisicion.partida} "
            f"- {self.get_estado_display()}"
        )


def comprobante_compra_externa_upload_to(instance, filename):
    return f"almacen/compras_externas/{instance.preparacion_id}/{filename}"


def evidencia_conciliacion_compra_externa_upload_to(instance, filename):
    return (
        f"almacen/compras_externas/{instance.preparacion_id}/"
        f"conciliacion/{filename}"
    )


class CompraExternaServicio(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE_CONCILIACION = "PENDIENTE_CONCILIACION", "Pendiente de conciliación"
        CONCILIADA = "CONCILIADA", "Conciliada"
        CANCELADA = "CANCELADA", "Cancelada"

    preparacion = models.ForeignKey(
        PreparacionServicioAlmacen, on_delete=models.PROTECT, related_name="compras_externas"
    )
    producto = models.ForeignKey(
        ProductoAlmacen, on_delete=models.PROTECT,
        related_name="compras_externas_servicio", blank=True, null=True,
    )
    descripcion = models.CharField(max_length=255)
    unidad = models.CharField(max_length=50)
    cantidad_comprada = models.DecimalField(max_digits=12, decimal_places=2)
    costo_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    proveedor = models.CharField(max_length=180, blank=True, null=True)
    comprobante = models.FileField(upload_to=comprobante_compra_externa_upload_to)
    evidencia_conciliacion = models.FileField(
        upload_to=evidencia_conciliacion_compra_externa_upload_to,
        blank=True,
        null=True,
    )
    motivo_urgencia = models.TextField()
    estado = models.CharField(
        max_length=30, choices=Estado.choices, default=Estado.PENDIENTE_CONCILIACION
    )
    cantidad_utilizada = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    cantidad_sobrante_recibida = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    cantidad_merma = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    existencia_destino = models.ForeignKey(
        ExistenciaAlmacen, on_delete=models.PROTECT,
        related_name="sobrantes_compra_externa", blank=True, null=True,
    )
    observaciones_conciliacion = models.TextField(blank=True, null=True)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="compras_externas_servicio_registradas",
    )
    conciliada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        related_name="compras_externas_servicio_conciliadas", blank=True, null=True,
    )
    fecha_compra = models.DateTimeField(default=timezone.now)
    fecha_conciliacion = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_compra", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad_comprada__gt=0), name="almacen_compra_ext_cantidad_gt_0"
            ),
            models.CheckConstraint(
                condition=Q(costo_unitario__gte=0), name="almacen_compra_ext_costo_gte_0"
            ),
        ]

    @property
    def importe_total(self):
        return (self.cantidad_comprada or Decimal("0.00")) * (
            self.costo_unitario or Decimal("0.00")
        )

    def __str__(self):
        return f"{self.preparacion} - {self.descripcion}"


def evidencia_paquete_upload_to(instance, filename):
    return f"almacen/paqueteria/{instance.paquete_id}/{instance.tipo.lower()}/{filename}"


class PaqueteAlmacen(models.Model):
    """Recepción física independiente de las existencias del inventario."""

    class Clasificacion(models.TextChoices):
        TRABAJADOR = "TRABAJADOR", "Compra para trabajador"
        REABASTECIMIENTO = "REABASTECIMIENTO", "Reabastecimiento"
        SERVICIO = "SERVICIO", "Material para servicio"
        MIXTO = "MIXTO", "Material para servicio y stock"
        POR_IDENTIFICAR = "POR_IDENTIFICAR", "Por identificar"

    class Estado(models.TextChoices):
        PENDIENTE_RECEPCION = "PENDIENTE_RECEPCION", "Pendiente de recepción"
        RECIBIDO = "RECIBIDO", "Recibido"
        EN_RESGUARDO = "EN_RESGUARDO", "En resguardo"
        ENTREGADO = "ENTREGADO", "Entregado"
        PENDIENTE_INVENTARIO = "PENDIENTE_INVENTARIO", "Pendiente de inventario"
        INGRESADO_INVENTARIO = "INGRESADO_INVENTARIO", "Ingresado a inventario"
        CANCELADO = "CANCELADO", "Cancelado"

    folio = models.CharField(max_length=30, unique=True, blank=True)
    clasificacion = models.CharField(
        max_length=30, choices=Clasificacion.choices,
        default=Clasificacion.POR_IDENTIFICAR,
    )
    estado = models.CharField(
        max_length=30, choices=Estado.choices, default=Estado.RECIBIDO,
    )
    almacen_receptor = models.ForeignKey(
        AlmacenFisico, on_delete=models.PROTECT, related_name="paquetes_recibidos",
    )
    ubicacion_resguardo = models.ForeignKey(
        UbicacionAlmacen, on_delete=models.PROTECT, related_name="paquetes_resguardados",
        blank=True, null=True,
    )
    trabajador_destinatario = models.ForeignKey(
        "recursos_humanos.Trabajador", on_delete=models.PROTECT,
        related_name="paquetes_almacen", blank=True, null=True,
    )
    descripcion_contenido = models.TextField(blank=True)
    observaciones = models.TextField(blank=True)
    # Identifica el pedido esperado desde la llegada. La recepción cuantificada
    # sigue siendo RecepcionCompra y NO se crea de manera automática.
    orden_compra_esperada = models.ForeignKey(
        "compras.OrdenCompra", on_delete=models.PROTECT,
        related_name="paquetes_esperados_recibidos", null=True, blank=True,
    )
    recibido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="paquetes_almacen_recibidos",
    )
    fecha_recepcion = models.DateTimeField(default=timezone.now)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_recepcion", "-pk"]
        verbose_name = "Paquete recibido en almacén"
        verbose_name_plural = "Paquetes recibidos en almacén"

    def clean(self):
        super().clean()
        errores = {}
        if self.ubicacion_resguardo_id:
            if not self.ubicacion_resguardo.activo:
                errores["ubicacion_resguardo"] = "La ubicación de resguardo no está activa."
            elif self.ubicacion_resguardo.almacen_id != self.almacen_receptor_id:
                errores["ubicacion_resguardo"] = "La ubicación no pertenece al almacén receptor."
        # El almacén físico de llegada es independiente de los destinos
        # comerciales STOCK/SERVICIO almacenados en Compras.
        if self.orden_compra_esperada_id and self.clasificacion == self.Clasificacion.TRABAJADOR:
            errores["clasificacion"] = "Una entrega esperada de Compras no es una compra para trabajador."
        if self.clasificacion == self.Clasificacion.TRABAJADOR and not self.trabajador_destinatario_id:
            errores["trabajador_destinatario"] = "Selecciona al trabajador destinatario."
        if self.trabajador_destinatario_id and not (
            self.clasificacion == self.Clasificacion.TRABAJADOR
            or (self.clasificacion == self.Clasificacion.SERVICIO and self.orden_compra_esperada_id)
        ):
            errores["trabajador_destinatario"] = "El destinatario solo aplica a compras para trabajador o servicios identificados de Compras."
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if not self.folio:
            self.folio = f"PAQ-{self.fecha_recepcion:%Y}-{uuid.uuid4().hex[:10].upper()}"
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.folio or f"Paquete {self.pk or 'nuevo'}"


class EvidenciaPaqueteAlmacen(models.Model):
    class Tipo(models.TextChoices):
        CAJA = "CAJA", "Caja"
        ETIQUETA = "ETIQUETA", "Etiqueta"
        CONTENIDO = "CONTENIDO", "Contenido"

    paquete = models.ForeignKey(
        PaqueteAlmacen, on_delete=models.PROTECT, related_name="evidencias",
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    archivo = models.FileField(upload_to=evidencia_paquete_upload_to)
    observaciones = models.TextField(blank=True)
    cargada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="evidencias_paquetes_cargadas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]


class ContenidoReabastecimientoPaquete(models.Model):
    paquete = models.ForeignKey(
        PaqueteAlmacen, on_delete=models.PROTECT, related_name="contenidos_reabastecimiento",
    )
    producto = models.ForeignKey(
        ProductoAlmacen, on_delete=models.PROTECT, related_name="recepciones_paquetes",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    ubicacion_destino = models.ForeignKey(
        UbicacionAlmacen, on_delete=models.PROTECT,
        related_name="contenidos_paquetes_destinados",
    )
    ingresado = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0), name="almacen_paq_contenido_cantidad_gt_0",
            ),
        ]


class EntradaInventarioPaquete(models.Model):
    contenido = models.OneToOneField(
        ContenidoReabastecimientoPaquete, on_delete=models.PROTECT,
        related_name="entrada_inventario",
    )
    existencia = models.ForeignKey(
        ExistenciaAlmacen, on_delete=models.PROTECT, related_name="entradas_por_paquete",
    )
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="entradas_inventario_paquetes",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad__gt=0), name="almacen_paq_entrada_cantidad_gt_0",
            ),
        ]


class EntregaPaqueteAlmacen(models.Model):
    paquete = models.OneToOneField(
        PaqueteAlmacen, on_delete=models.PROTECT, related_name="entrega",
    )
    recibido_por_nombre = models.CharField(max_length=255)
    observaciones = models.TextField(blank=True)
    entregado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="paquetes_almacen_entregados",
    )
    fecha_entrega = models.DateTimeField(default=timezone.now)


class HistorialPaqueteAlmacen(models.Model):
    paquete = models.ForeignKey(
        PaqueteAlmacen, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=80)
    estado_anterior = models.CharField(max_length=30, blank=True)
    estado_nuevo = models.CharField(max_length=30)
    detalle = models.TextField(blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="historial_paquetes_almacen",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]


def evidencia_entrega_interna_upload_to(instance, filename):
    return f"almacen/entregas_internas/{instance.entrega_id}/{filename}"


class EntregaInternaAlmacen(models.Model):
    """Salida para consumo laboral interno respaldada por un vale físico."""

    class Estado(models.TextChoices):
        ENTREGADA = "ENTREGADA", "Entregada"
        CANCELADA = "CANCELADA", "Cancelada"

    folio = models.CharField(max_length=40, unique=True, blank=True)
    trabajador = models.ForeignKey(
        "recursos_humanos.Trabajador", on_delete=models.PROTECT,
        related_name="entregas_internas_almacen",
    )
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.ENTREGADA,
    )
    vale_fisico_autorizado = models.BooleanField(default=False)
    almacenista = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="entregas_internas_almacen_registradas",
    )
    fecha_entrega = models.DateTimeField(default=timezone.now)
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-fecha_entrega", "-pk"]
        verbose_name = "Entrega interna de almacén"
        verbose_name_plural = "Entregas internas de almacén"

    def save(self, *args, **kwargs):
        if not self.folio:
            self.folio = f"EI-{self.fecha_entrega:%Y}-{uuid.uuid4().hex[:10].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.folio or "Entrega interna"


class EntregaInternaAlmacenDetalle(models.Model):
    entrega = models.ForeignKey(
        EntregaInternaAlmacen, on_delete=models.PROTECT, related_name="detalles",
    )
    existencia_origen = models.ForeignKey(
        ExistenciaAlmacen, on_delete=models.PROTECT,
        related_name="salidas_entrega_interna",
    )
    producto = models.ForeignKey(
        ProductoAlmacen, on_delete=models.PROTECT,
        related_name="entregas_internas",
    )
    cantidad_entregada = models.DecimalField(max_digits=12, decimal_places=2)
    requiere_devolucion = models.BooleanField(default=False)
    material_devuelto = models.CharField(max_length=255, blank=True)
    cantidad_devuelta = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00"),
    )
    producto_nombre = models.CharField(max_length=255)
    producto_codigo = models.CharField(max_length=100, blank=True)
    unidad = models.CharField(max_length=100, blank=True)
    ubicacion_origen = models.CharField(max_length=300)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(cantidad_entregada__gt=0),
                name="almacen_ent_int_cantidad_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(cantidad_devuelta__gte=0),
                name="almacen_ent_int_devuelta_gte_0",
            ),
        ]


class EvidenciaEntregaInternaAlmacen(models.Model):
    entrega = models.ForeignKey(
        EntregaInternaAlmacen, on_delete=models.PROTECT, related_name="evidencias",
    )
    archivo = models.FileField(upload_to=evidencia_entrega_interna_upload_to)
    cargada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="evidencias_entregas_internas_cargadas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]


class HistorialEntregaInternaAlmacen(models.Model):
    entrega = models.ForeignKey(
        EntregaInternaAlmacen, on_delete=models.PROTECT, related_name="historial",
    )
    accion = models.CharField(max_length=80)
    detalle = models.TextField(blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="historial_entregas_internas_almacen",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]


class ConsecutivoLongitudinalAlmacen(models.Model):
    prefijo = models.CharField(max_length=3, primary_key=True, choices=[("BOB", "Bobina"), ("PED", "Pedacería")])
    ultimo = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(prefijo__in=["BOB", "PED"]), name="alm_long_consecutivo_prefijo")]


class UnidadLongitudinalAlmacen(models.Model):
    """Infraestructura inactiva en RC2-B; no representa stock operativo aún."""
    class Presentacion(models.TextChoices):
        BOBINA = "BOBINA", "Bobina"
        TRAMO = "TRAMO", "Tramo suelto"

    class EstadoUso(models.TextChoices):
        NUEVO = "NUEVO", "Nuevo"
        USADO = "USADO", "Usado"
        PEDACERIA = "PEDACERIA", "Pedacería"

    class EstadoOperativo(models.TextChoices):
        DISPONIBLE = "DISPONIBLE", "Disponible"
        RESERVADO = "RESERVADO", "Reservado"
        ENTREGADO = "ENTREGADO", "Entregado"
        AGOTADO = "AGOTADO", "Agotado"
        CUARENTENA = "CUARENTENA", "Cuarentena"

    codigo = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    identificador = models.CharField(max_length=24, unique=True, editable=False)
    existencia = models.ForeignKey(ExistenciaAlmacen, on_delete=models.PROTECT, related_name="unidades_longitudinales", null=True, blank=True)
    plan_preparatorio = models.ForeignKey("PlanInventarioLongitudinal", on_delete=models.PROTECT, related_name="unidades", null=True, blank=True)
    ubicacion_preparatoria = models.ForeignKey(UbicacionAlmacen, on_delete=models.PROTECT, related_name="unidades_longitudinales_preparatorias", null=True, blank=True)
    presentacion = models.CharField(max_length=10, choices=Presentacion.choices)
    estado_uso = models.CharField(max_length=15, choices=EstadoUso.choices)
    estado_operativo = models.CharField(max_length=15, choices=EstadoOperativo.choices, default=EstadoOperativo.DISPONIBLE)
    metraje_inicial = models.DecimalField(max_digits=13, decimal_places=3)
    metraje_actual = models.DecimalField(max_digits=13, decimal_places=3)
    unidad_origen = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="tramos_derivados")
    observaciones = models.TextField(blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="unidades_longitudinales_creadas")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(existencia__isnull=False, plan_preparatorio__isnull=True, ubicacion_preparatoria__isnull=True) | Q(existencia__isnull=True, plan_preparatorio__isnull=False, ubicacion_preparatoria__isnull=False, estado_operativo__in=["DISPONIBLE", "AGOTADO"]), name="alm_long_vinculo_exclusivo"),
            models.CheckConstraint(condition=Q(presentacion="BOBINA", identificador__startswith="BOB-") | Q(presentacion="TRAMO", identificador__startswith="PED-"), name="alm_long_identificador_prefijo"),
            models.CheckConstraint(condition=Q(metraje_inicial__gt=0, metraje_actual__gte=0, metraje_actual__lte=F("metraje_inicial")), name="alm_long_metrajes_validos"),
            models.CheckConstraint(condition=Q(presentacion="TRAMO", estado_uso="PEDACERIA") | Q(presentacion="BOBINA", estado_uso__in=["NUEVO", "USADO"]), name="alm_long_presentacion_uso"),
            models.CheckConstraint(condition=Q(estado_operativo="AGOTADO", metraje_actual=0) | Q(estado_operativo__in=["DISPONIBLE", "RESERVADO", "ENTREGADO", "CUARENTENA"], metraje_actual__gt=0), name="alm_long_estado_metraje"),
            models.CheckConstraint(condition=~Q(estado_uso="NUEVO") | Q(metraje_actual=F("metraje_inicial")), name="alm_long_nueva_completa"),
        ]

    @property
    def producto(self):
        return self.plan_preparatorio.producto if self.plan_preparatorio_id else self.existencia.producto

    @property
    def ubicacion_fisica(self):
        return self.ubicacion_preparatoria if self.plan_preparatorio_id else self.existencia.ubicacion

    def clean(self):
        super().clean()
        from .services.precision_cantidades import metraje_decimal
        metraje_decimal(self.metraje_inicial)
        metraje_decimal(self.metraje_actual, permite_cero=True)
        if (self.existencia_id or self.plan_preparatorio_id) and not self.producto.es_longitudinal:
            raise ValidationError("El producto no está configurado como longitudinal.")
        if self.existencia_id and self.existencia.producto.unidad.clave != "M":
            raise ValidationError("La unidad de inventario longitudinal debe ser M (Metro).")
        if self.plan_preparatorio_id:
            if self.existencia_id or not self.ubicacion_preparatoria_id:
                raise ValidationError("Vínculo preparatorio incompatible.")
            if self.plan_preparatorio.producto.control_longitudinal:
                raise ValidationError("El producto ya tiene control operativo.")
            if self.plan_preparatorio.captura_id and self.plan_preparatorio.captura.producto_id != self.plan_preparatorio.producto_id:
                raise ValidationError("La captura no pertenece al producto del plan.")
            if self.estado_operativo not in ("DISPONIBLE", "AGOTADO"):
                raise ValidationError("Una unidad preparatoria no puede salir a servicio.")
        elif not self.existencia_id or self.ubicacion_preparatoria_id:
            raise ValidationError("Vínculo de existencia incompatible.")
        if self.unidad_origen_id:
            origen = self.unidad_origen
            if origen.pk == self.pk or origen.producto.pk != self.producto.pk:
                raise ValidationError("Origen longitudinal incompatible.")
            if self.presentacion != self.Presentacion.TRAMO:
                raise ValidationError("Solo un tramo puede derivarse de otra unidad.")
            vistos = {self.pk} if self.pk else set()
            while origen is not None:
                if origen.pk in vistos:
                    raise ValidationError("La procedencia longitudinal no puede ser circular.")
                vistos.add(origen.pk)
                origen = origen.unidad_origen

    def save(self, *args, **kwargs):
        using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        kwargs["using"] = using
        with transaction.atomic(using=using):
            if self._state.adding:
                if self.identificador:
                    raise ValidationError("El identificador longitudinal se asigna automáticamente.")
                prefijo = {"BOBINA": "BOB", "TRAMO": "PED"}.get(self.presentacion)
                if not prefijo:
                    raise ValidationError("Presentación longitudinal inválida.")
                secuencia, _ = ConsecutivoLongitudinalAlmacen.objects.using(using).select_for_update().get_or_create(prefijo=prefijo)
                secuencia.ultimo += 1
                secuencia.save(using=using, update_fields=["ultimo"])
                self.identificador = f"{prefijo}-{secuencia.ultimo:05d}"
                try:
                    self.full_clean()
                    return super().save(*args, **kwargs)
                except Exception:
                    self.identificador = ""
                    raise
            anterior = type(self).objects.using(using).select_for_update().get(pk=self.pk)
            if (self.identificador, self.codigo, self.presentacion) != (anterior.identificador, anterior.codigo, anterior.presentacion):
                raise ValidationError("La identidad y presentación de la unidad son inmutables.")
            permite_activacion = getattr(self, "_permitir_activacion_operativa", False)
            if (
                self.metraje_inicial != anterior.metraje_inicial
                or (
                    self.plan_preparatorio_id != anterior.plan_preparatorio_id
                    and not permite_activacion
                )
            ):
                raise ValidationError("El plan y metraje inicial son inmutables en esta fase.")
            self.full_clean()
            return super().save(*args, **kwargs)


class PlanInventarioLongitudinal(models.Model):
    """Expediente único preparatorio: no convierte saldos ni unidades de medida."""
    producto = models.OneToOneField(ProductoAlmacen, on_delete=models.PROTECT, related_name="plan_longitudinal")
    captura = models.OneToOneField("RegularizacionLongitudinalAlmacen", on_delete=models.PROTECT, related_name="plan_inventario", null=True, blank=True)
    fotografia = models.JSONField(default=dict)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="planes_longitudinales_registrados")
    creado_en = models.DateTimeField(auto_now_add=True)


class MovimientoLongitudinalAlmacen(models.Model):
    """Estructura de auditoría; los servicios operativos se integrarán después."""
    unidad = models.ForeignKey(UnidadLongitudinalAlmacen, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=30, choices=[("ENTRADA", "Entrada"), ("RESERVA", "Reserva"), ("LIBERACION", "Liberación"), ("ENTREGA", "Entrega"), ("DEVOLUCION", "Devolución"), ("TRASLADO", "Traslado"), ("AJUSTE", "Ajuste"), ("BAJA", "Baja"), ("DERIVACION", "Derivación")])
    metraje_anterior = models.DecimalField(max_digits=13, decimal_places=3)
    metraje_posterior = models.DecimalField(max_digits=13, decimal_places=3)
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    referencia = models.CharField(max_length=180, blank=True)
    detalle_preparatorio = models.JSONField(default=dict, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="movimientos_longitudinales_registrados")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(metraje_anterior__gte=0, metraje_posterior__gte=0), name="alm_long_mov_no_negativo")]


class ReservaLongitudinalAlmacen(models.Model):
    """Apartado de una unidad física completa para una partida de servicio."""

    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Reservada"
        LIBERADA = "LIBERADA", "Liberada"
        ENTREGADA = "ENTREGADA", "Entregada"
        CANCELADA = "CANCELADA", "Cancelada"

    detalle_preparacion = models.ForeignKey(
        PreparacionServicioDetalle,
        on_delete=models.PROTECT,
        related_name="reservas_longitudinales",
    )
    unidad = models.ForeignKey(
        UnidadLongitudinalAlmacen,
        on_delete=models.PROTECT,
        related_name="reservas_servicio",
    )
    metraje_fisico = models.DecimalField(max_digits=13, decimal_places=3)
    metraje_aplicado = models.DecimalField(max_digits=13, decimal_places=3)
    estado = models.CharField(
        max_length=15, choices=Estado.choices, default=Estado.ACTIVA
    )
    bloqueo_activo = models.CharField(
        max_length=6,
        default="ACTIVA",
        blank=True,
        null=True,
        editable=False,
    )
    clave_idempotencia = models.UUIDField(unique=True, editable=False)
    reservada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reservas_longitudinales_realizadas",
    )
    liberada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reservas_longitudinales_liberadas",
        blank=True,
        null=True,
    )
    entregada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reservas_longitudinales_entregadas",
        blank=True,
        null=True,
    )
    fecha_reserva = models.DateTimeField(auto_now_add=True)
    fecha_liberacion = models.DateTimeField(blank=True, null=True)
    fecha_entrega = models.DateTimeField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["fecha_reserva", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(metraje_fisico__gt=0),
                name="alm_long_res_fisico_gt0",
            ),
            models.CheckConstraint(
                condition=Q(
                    metraje_aplicado__gte=0,
                    metraje_aplicado__lte=F("metraje_fisico"),
                ),
                name="alm_long_res_aplicado_valido",
            ),
            models.CheckConstraint(
                condition=(
                    Q(estado="ACTIVA", bloqueo_activo="ACTIVA")
                    | (~Q(estado="ACTIVA") & Q(bloqueo_activo__isnull=True))
                ),
                name="alm_long_res_bloqueo_estado",
            ),
            models.UniqueConstraint(
                fields=["unidad", "bloqueo_activo"],
                name="alm_long_unidad_reserva_activa",
            ),
        ]

    def save(self, *args, **kwargs):
        self.bloqueo_activo = "ACTIVA" if self.estado == self.Estado.ACTIVA else None
        campos = kwargs.get("update_fields")
        if campos is not None:
            kwargs["update_fields"] = set(campos) | {"bloqueo_activo"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.unidad.identificador} · {self.metraje_fisico} m"


class ValeSalidaLongitudinalDetalle(models.Model):
    """Fotografía física de la unidad longitudinal incluida en un vale."""

    vale = models.ForeignKey(
        ValeSalidaAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_longitudinales",
    )
    reserva = models.OneToOneField(
        ReservaLongitudinalAlmacen,
        on_delete=models.PROTECT,
        related_name="detalle_vale",
    )
    detalle_preparacion = models.ForeignKey(
        PreparacionServicioDetalle,
        on_delete=models.PROTECT,
        related_name="detalles_vale_longitudinales",
    )
    unidad = models.ForeignKey(
        UnidadLongitudinalAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_vale",
    )
    producto = models.ForeignKey(
        ProductoAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_vale_longitudinales",
    )
    existencia_origen = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_vale_longitudinales",
    )
    identificador = models.CharField(max_length=24)
    producto_nombre = models.CharField(max_length=255)
    producto_codigo = models.CharField(max_length=100, blank=True, null=True)
    ubicacion_origen = models.CharField(max_length=255)
    metraje_fisico = models.DecimalField(max_digits=13, decimal_places=3)
    metraje_requerido = models.DecimalField(max_digits=13, decimal_places=3)
    observaciones_salida = models.TextField(blank=True, null=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(metraje_fisico__gt=0),
                name="alm_long_vale_fisico_gt0",
            ),
            models.CheckConstraint(
                condition=Q(
                    metraje_requerido__gte=0,
                    metraje_requerido__lte=F("metraje_fisico"),
                ),
                name="alm_long_vale_requerido_valido",
            ),
        ]


class DevolucionLongitudinalAlmacenDetalle(models.Model):
    """Regreso y conciliación explícita de una unidad física entregada."""

    class DestinoDiferencia(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de aclarar"
        CONSUMIDO = "CONSUMIDO", "Utilizado en el servicio"
        DANADO = "DANADO", "Dañado / no recuperable"
        PERDIDO = "PERDIDO", "No regresó / perdido"

    devolucion = models.ForeignKey(
        DevolucionAlmacen,
        on_delete=models.PROTECT,
        related_name="detalles_longitudinales",
    )
    detalle_vale = models.OneToOneField(
        ValeSalidaLongitudinalDetalle,
        on_delete=models.PROTECT,
        related_name="detalle_devolucion",
    )
    unidad_salida = models.ForeignKey(
        UnidadLongitudinalAlmacen,
        on_delete=models.PROTECT,
        related_name="devoluciones_como_salida",
    )
    unidad_recuperada = models.ForeignKey(
        UnidadLongitudinalAlmacen,
        on_delete=models.PROTECT,
        related_name="devoluciones_como_recuperada",
        blank=True,
        null=True,
    )
    existencia_destino = models.ForeignKey(
        ExistenciaAlmacen,
        on_delete=models.PROTECT,
        related_name="devoluciones_longitudinales",
        blank=True,
        null=True,
    )
    metraje_recuperado = models.DecimalField(max_digits=13, decimal_places=3)
    presentaciones_recuperadas = models.JSONField(default=list, blank=True)
    metraje_diferencia = models.DecimalField(max_digits=13, decimal_places=3)
    destino_diferencia = models.CharField(
        max_length=15,
        choices=DestinoDiferencia.choices,
        default=DestinoDiferencia.PENDIENTE,
    )
    observaciones = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    metraje_recuperado__gte=0,
                    metraje_diferencia__gte=0,
                ),
                name="alm_long_dev_no_negativa",
            ),
        ]

    @property
    def conciliada(self):
        return (
            self.metraje_diferencia == Decimal("0.000")
            or self.destino_diferencia != self.DestinoDiferencia.PENDIENTE
        )


class RegularizacionLongitudinalAlmacen(models.Model):
    """Expediente de planificación, sin conversión automática ni ejecución en RC2-B."""
    producto = models.ForeignKey(ProductoAlmacen, on_delete=models.PROTECT, related_name="regularizaciones_longitudinales")
    unidad_anterior = models.CharField(max_length=80)
    cantidad_anterior = models.DecimalField(max_digits=13, decimal_places=3)
    metraje_verificado = models.DecimalField(max_digits=13, decimal_places=3)
    detalle_medicion = models.JSONField(default=list)
    clave_captura = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    justificacion = models.TextField()
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="regularizaciones_longitudinales_registradas")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(cantidad_anterior__gte=0, metraje_verificado__gte=0), name="alm_long_reg_no_negativa")]
