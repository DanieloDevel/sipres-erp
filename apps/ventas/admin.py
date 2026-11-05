from django.contrib import admin
from apps.sistema.admin_mixins import AdminAuditableMixin

from .models import (
    Cliente,
    ContactoCliente,
    DireccionCliente,
    ClienteFiscal,
    ExpedienteServicio,
    Cotizacion,
    CotizacionDetalle,
    ClaveSAT,
    UnidadSAT,
    ProductoCotizable,
    PrecioProductoCotizable,
    ReglaSugerenciaServicio,
    SugerenciaServicioIgnorada,
    ConfiguracionEnvioCotizaciones,
    ControlAnticipoCotizacion,
    PagoCotizacion,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    SiteSurveyEntrada,
    SerieFolioCotizacion,
    RegistroFolioCotizacion,
    HistorialFolioCotizacion,
)


@admin.register(SerieFolioCotizacion)
class SerieFolioCotizacionAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "clave", "prefijo", "ultimo_consecutivo_protegido",
        "siguiente_consecutivo", "conciliada", "confirmacion_administrativa",
        "activa", "actualizado_en",
    )
    list_filter = (
        "conciliada", "confirmacion_administrativa", "activa", "serie", "sucursal",
    )
    search_fields = ("clave", "prefijo")
    readonly_fields = tuple(field.name for field in SerieFolioCotizacion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroFolioCotizacion)
class RegistroFolioCotizacionAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "folio", "descripcion", "origen", "estado", "es_historico",
        "cotizador", "asignado_en",
    )
    list_filter = ("origen", "estado", "es_historico", "serie", "sucursal")
    search_fields = ("folio", "descripcion", "cotizador__username")
    readonly_fields = tuple(field.name for field in RegistroFolioCotizacion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(HistorialFolioCotizacion)
class HistorialFolioCotizacionAdmin(admin.ModelAdmin):
    list_display = ("registro", "accion", "actor", "ocurrido_en")
    list_filter = ("accion", "ocurrido_en")
    search_fields = ("registro__folio", "actor__username")
    readonly_fields = tuple(field.name for field in HistorialFolioCotizacion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ContactoClienteInline(admin.TabularInline):
    model = ContactoCliente
    extra = 0
    fields = (
        "nombre",
        "puesto",
        "telefono",
        "correo",
        "principal",
        "activo",
    )


class DireccionClienteInline(admin.TabularInline):
    model = DireccionCliente
    extra = 0
    fields = (
        "tipo",
        "nombre_referencia",
        "direccion",
        "ciudad",
        "estado",
        "codigo_postal",
        "principal",
        "activo",
    )


class ClienteFiscalInline(admin.StackedInline):
    model = ClienteFiscal
    extra = 0
    fields = (
        "rfc",
        "razon_social",
        "regimen_fiscal",
        "codigo_postal_fiscal",
        "domicilio_fiscal",
        "correo_facturacion",
        "constancia_situacion_fiscal",
        "activo",
    )


@admin.register(Cliente)
class ClienteAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "nombre_comercial",
        "tipo_cliente",
        "telefono",
        "correo",
        "activo",
        "creado_en",
    )

    list_filter = (
        "tipo_cliente",
        "activo",
        "creado_en",
    )

    search_fields = (
        "nombre_comercial",
        "telefono",
        "correo",
        "datos_fiscales__rfc",
        "datos_fiscales__razon_social",
    )

    inlines = [
        ContactoClienteInline,
        DireccionClienteInline,
        ClienteFiscalInline,
    ]

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


@admin.register(ContactoCliente)
class ContactoClienteAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "nombre",
        "cliente",
        "puesto",
        "telefono",
        "correo",
        "principal",
        "activo",
    )

    list_filter = (
        "principal",
        "activo",
    )

    search_fields = (
        "nombre",
        "cliente__nombre_comercial",
        "telefono",
        "correo",
    )


@admin.register(DireccionCliente)
class DireccionClienteAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "cliente",
        "tipo",
        "nombre_referencia",
        "ciudad",
        "estado",
        "codigo_postal",
        "principal",
        "activo",
    )

    list_filter = (
        "tipo",
        "principal",
        "activo",
    )

    search_fields = (
        "cliente__nombre_comercial",
        "nombre_referencia",
        "direccion",
        "ciudad",
        "estado",
        "codigo_postal",
    )


@admin.register(ClienteFiscal)
class ClienteFiscalAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "razon_social",
        "rfc",
        "cliente",
        "regimen_fiscal",
        "codigo_postal_fiscal",
        "activo",
    )

    list_filter = ("activo",)

    search_fields = (
        "rfc",
        "razon_social",
        "cliente__nombre_comercial",
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


class CotizacionDetalleInline(admin.TabularInline):
    model = CotizacionDetalle
    extra = 1
    fields = (
        "partida",
        "producto_cotizable",
        "tipo",
        "cantidad",
        "descripcion",
        "unidad",
        "clave_sat",
        "unidad_sat",
        "costo_unitario",
        "porcentaje_ganancia",
        "precio_unitario",
        "importe",
        "mostrar_imagen",
        "activo",
    )

    readonly_fields = ("importe",)


@admin.register(ClaveSAT)
class ClaveSATAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "clave",
        "descripcion",
        "activo",
    )

    list_filter = ("activo",)

    search_fields = (
        "clave",
        "descripcion",
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


@admin.register(UnidadSAT)
class UnidadSATAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "clave",
        "descripcion",
        "activo",
    )

    list_filter = ("activo",)

    search_fields = (
        "clave",
        "descripcion",
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


class PrecioProductoCotizableInline(admin.TabularInline):
    model = PrecioProductoCotizable
    extra = 1

    fields = (
        "costo",
        "precio_unitario",
        "moneda",
        "proveedor_referencia",
        "url_referencia",
        "fecha_vigencia",
        "vigente",
        "actualizado_por",
        "activo",
    )


@admin.register(ProductoCotizable)
class ProductoCotizableAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "codigo_interno",
        "nombre",
        "tipo",
        "unidad_cotizacion",
        "clave_sat",
        "unidad_sat",
        "precio_actual",
        "costo_actual",
        "margen_predeterminado",
        "requiere_actualizacion_precio",
        "activo",
    )

    list_filter = (
        "tipo",
        "unidad_cotizacion",
        "requiere_actualizacion_precio",
        "activo",
        "creado_en",
    )

    search_fields = (
        "codigo_interno",
        "nombre",
        "descripcion_cotizacion",
        "marca",
        "modelo",
        "clave_sat__clave",
        "clave_sat__descripcion",
        "unidad_sat__clave",
        "unidad_sat__descripcion",
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )

    inlines = [
        PrecioProductoCotizableInline,
    ]

    fieldsets = (
        (
            "Datos principales",
            {
                "fields": (
                    "codigo_interno",
                    "nombre",
                    "tipo",
                    "unidad_cotizacion",
                    "descripcion_cotizacion",
                    "descripcion_interna",
                )
            },
        ),
        (
            "Datos SAT",
            {
                "fields": (
                    "clave_sat",
                    "unidad_sat",
                )
            },
        ),
        (
            "Características del producto",
            {
                "fields": (
                    "marca",
                    "modelo",
                    "medida",
                    "peso",
                    "especificaciones",
                    "imagen",
                    "mostrar_imagen_cotizacion",
                )
            },
        ),
        (
            "Control comercial",
            {
                "fields": (
                    "margen_predeterminado",
                    "requiere_actualizacion_precio",
                    "activo",
                )
            },
        ),
        (
            "Fechas",
            {
                "fields": (
                    "creado_en",
                    "actualizado_en",
                )
            },
        ),
    )

    def precio_actual(self, obj):
        return obj.precio_unitario_vigente

    precio_actual.short_description = "Precio vigente"

    def costo_actual(self, obj):
        return obj.costo_vigente

    costo_actual.short_description = "Costo vigente"


@admin.register(PrecioProductoCotizable)
class PrecioProductoCotizableAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "producto",
        "costo",
        "precio_unitario",
        "moneda",
        "proveedor_referencia",
        "fecha_vigencia",
        "vigente",
        "activo",
    )

    list_filter = (
        "moneda",
        "vigente",
        "activo",
        "fecha_vigencia",
    )

    search_fields = (
        "producto__nombre",
        "producto__codigo_interno",
        "proveedor_referencia",
        "observaciones",
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


@admin.register(ExpedienteServicio)
class ExpedienteServicioAdmin(admin.ModelAdmin):
    list_display = (
        "folio",
        "cliente",
        "contacto",
        "origen_solicitud",
        "requiere_site_survey",
        "site_survey_estado",
        "estado",
        "responsable_ventas",
        "cotizador_responsable",
        "creado_en",
    )

    list_filter = (
        "origen_solicitud",
        "requiere_site_survey",
        "estado",
        "activo",
        "creado_en",
    )

    search_fields = (
        "folio",
        "cliente__nombre_comercial",
        "contacto__nombre",
        "descripcion_solicitud",
        "site_survey_externo_id",
    )

    readonly_fields = (
        "folio",
        "consecutivo",
        "creado_en",
        "actualizado_en",
    )

    fieldsets = (
        (
            "Datos generales",
            {
                "fields": (
                    "folio",
                    "consecutivo",
                    "cliente",
                    "contacto",
                    "direccion_servicio",
                    "telefono_contacto",
                    "correo_contacto",
                    "origen_solicitud",
                    "descripcion_solicitud",
                    "documento_requerimientos",
                )
            },
        ),
        (
            "Site Survey",
            {
                "fields": (
                    "requiere_site_survey",
                    "site_survey_externo_id",
                    "site_survey_estado",
                )
            },
        ),
        (
            "Control interno",
            {
                "fields": (
                    "estado",
                    "responsable_ventas",
                    "creado_por",
                    "activo",
                )
            },
        ),
        (
            "Fechas",
            {
                "fields": (
                    "creado_en",
                    "actualizado_en",
                )
            },
        ),
    )


@admin.register(Cotizacion)
class CotizacionAdmin(admin.ModelAdmin):
    list_display = (
        "folio",
        "cliente",
        "tipo_formato",
        "version",
        "condicion_pago",
        "subtotal",
        "iva",
        "total",
        "ganancia_total",
        "estado",
        "creada_por",
        "creado_en",
    )

    list_filter = (
        "tipo_formato",
        "condicion_pago",
        "estado",
        "activo",
        "creado_en",
    )

    search_fields = (
        "folio",
        "cliente__nombre_comercial",
        "expediente__folio",
        "asunto",
    )

    readonly_fields = (
        "folio",
        "consecutivo",
        "costo_total",
        "subtotal",
        "iva",
        "total",
        "ganancia_total",
        "fecha_aprobacion",
        "creado_en",
        "actualizado_en",
    )

    inlines = [
        CotizacionDetalleInline,
    ]

    fieldsets = (
        (
            "Datos generales",
            {
                "fields": (
                    "folio",
                    "consecutivo",
                    "version",
                    "expediente",
                    "cliente",
                    "tipo_formato",
                    "condicion_pago",
                    "asunto",
                    "fecha",
                )
            },
        ),
        (
            "Cálculos",
            {
                "fields": (
                    "porcentaje_ganancia",
                    "iva_porcentaje",
                    "costo_total",
                    "subtotal",
                    "iva",
                    "total",
                    "ganancia_total",
                )
            },
        ),
        (
            "Condiciones comerciales",
            {
                "fields": (
                    "vigencia_dias_habiles",
                    "tiempo_entrega",
                    "condiciones_comerciales",
                )
            },
        ),
        (
            "Revisión interna",
            {
                "fields": (
                    "estado",
                    "observaciones_internas",
                    "observaciones_direccion",
                    "creada_por",
                    "aprobada_por",
                    "fecha_aprobacion",
                    "activo",
                )
            },
        ),
        (
            "Fechas",
            {
                "fields": (
                    "creado_en",
                    "actualizado_en",
                )
            },
        ),
    )


@admin.register(CotizacionDetalle)
class CotizacionDetalleAdmin(admin.ModelAdmin):
    list_display = (
        "cotizacion",
        "partida",
        "producto_cotizable",
        "tipo",
        "cantidad",
        "unidad",
        "clave_sat",
        "unidad_sat",
        "costo_unitario",
        "precio_unitario",
        "importe",
        "activo",
    )

    list_filter = (
        "tipo",
        "activo",
    )

    search_fields = (
        "cotizacion__folio",
        "descripcion",
        "producto_cotizable__nombre",
        "clave_sat",
        "unidad_sat",
    )

    readonly_fields = (
        "importe",
        "creado_en",
        "actualizado_en",
    )


@admin.register(ReglaSugerenciaServicio)
class ReglaSugerenciaServicioAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "nombre",
        "servicio_sugerido",
        "cantidad_minima_coincidencias",
        "prioridad",
        "activo",
    )

    list_filter = (
        "activo",
        "prioridad",
    )

    search_fields = (
        "nombre",
        "descripcion",
        "servicio_sugerido__nombre",
        "productos_detonadores__nombre",
    )

    filter_horizontal = ("productos_detonadores",)


@admin.register(SugerenciaServicioIgnorada)
class SugerenciaServicioIgnoradaAdmin(admin.ModelAdmin):
    list_display = (
        "cotizacion",
        "regla",
        "ignorada_por",
        "creado_en",
    )

    list_filter = (
        "creado_en",
        "regla",
    )

    search_fields = (
        "cotizacion__folio",
        "regla__nombre",
        "ignorada_por__username",
        "ignorada_por__first_name",
        "ignorada_por__last_name",
    )

    readonly_fields = ("creado_en",)


@admin.register(ConfiguracionEnvioCotizaciones)
class ConfiguracionEnvioCotizacionesAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        "nombre",
        "activo",
        "modo_correo",
        "correo_remitente",
        "codigo_pais_whatsapp",
        "actualizado_en",
    )

    list_filter = (
        "activo",
        "modo_correo",
    )

    search_fields = (
        "nombre",
        "correo_remitente",
        "correo_respuesta",
    )

    fieldsets = (
        (
            "Configuración general",
            {
                "fields": (
                    "nombre",
                    "activo",
                    "observaciones",
                )
            },
        ),
        (
            "Correo",
            {
                "fields": (
                    "modo_correo",
                    "nombre_remitente",
                    "correo_remitente",
                    "correo_respuesta",
                    "asunto_correo",
                    "mensaje_correo",
                    "adjuntar_pdf_cliente",
                )
            },
        ),
        (
            "WhatsApp",
            {
                "fields": (
                    "codigo_pais_whatsapp",
                    "mensaje_whatsapp",
                )
            },
        ),
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


@admin.register(ControlAnticipoCotizacion)
class ControlAnticipoCotizacionAdmin(admin.ModelAdmin):
    list_display = (
        "cotizacion",
        "estado",
        "porcentaje_requerido",
        "monto_requerido",
        "monto_recibido",
        "fecha_solicitud",
        "fecha_pago",
        "actualizado_en",
    )

    list_filter = (
        "estado",
        "fecha_solicitud",
        "fecha_pago",
    )

    search_fields = (
        "cotizacion__folio",
        "cotizacion__cliente__nombre_comercial",
        "referencia_pago",
    )

    readonly_fields = (
        "creado_en",
        "actualizado_en",
    )


@admin.register(PagoCotizacion)
class PagoCotizacionAdmin(admin.ModelAdmin):
    list_display = (
        "cotizacion",
        "monto",
        "fecha_pago",
        "forma_pago",
        "referencia_pago",
        "registrado_por",
        "creado_en",
    )
    list_filter = ("fecha_pago", "forma_pago")
    search_fields = (
        "cotizacion__folio",
        "cotizacion__cliente__nombre_comercial",
        "referencia_pago",
    )
    readonly_fields = ("creado_en",)


class RequisicionMaterialVentaDetalleInline(admin.TabularInline):
    model = RequisicionMaterialVentaDetalle
    extra = 0


@admin.register(RequisicionMaterialVenta)
class RequisicionMaterialVentaAdmin(admin.ModelAdmin):
    list_display = (
        "folio",
        "cotizacion",
        "cliente",
        "estado",
        "generada_por",
        "fecha_generacion",
        "fecha_envio_almacen",
        "activo",
    )

    list_filter = (
        "estado",
        "activo",
        "fecha_generacion",
    )

    search_fields = (
        "folio",
        "cotizacion__folio",
        "cliente__nombre_comercial",
        "expediente__folio",
    )

    readonly_fields = (
        "folio",
        "fecha_generacion",
        "creado_en",
        "actualizado_en",
    )

    inlines = [RequisicionMaterialVentaDetalleInline]


@admin.register(RequisicionMaterialVentaDetalle)
class RequisicionMaterialVentaDetalleAdmin(admin.ModelAdmin):
    list_display = (
        "requisicion",
        "partida",
        "descripcion",
        "cantidad_requerida",
        "unidad",
        "tipo",
        "activo",
    )

    list_filter = (
        "tipo",
        "activo",
    )

    search_fields = (
        "requisicion__folio",
        "descripcion",
        "producto_cotizable__nombre",
    )

@admin.register(SiteSurveyEntrada)
class SiteSurveyEntradaAdmin(admin.ModelAdmin):
    list_display = (
        "folio_externo",
        "cliente_nombre",
        "titulo_proyecto",
        "origen",
        "estado",
        "cotizador_asignado",
        "recibido_en",
    )
    list_filter = ("origen", "estado", "cotizador_asignado", "sistema_origen", "activo")
    search_fields = (
        "folio_externo",
        "titulo_proyecto",
        "cliente_nombre",
        "cliente_contacto",
        "cliente_telefono",
        "cliente_direccion",
    )
    readonly_fields = (
        "cotizador_asignado", "asignado_por", "asignado_en",
        "comentario_asignacion", "recibido_en", "actualizado_en",
    )
