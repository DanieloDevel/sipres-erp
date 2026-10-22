from django.contrib import admin
from apps.sistema.admin_mixins import AdminAuditableMixin, AdminSoloLecturaOperativaMixin

from .models import (
    CategoriaAlmacen,
    UnidadMedidaAlmacen,
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
    MovimientoInventarioAlmacen,
    AlmacenFisico,
    ValidacionRequisicionAlmacen,
)


@admin.register(AlmacenFisico)
class AlmacenFisicoAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = ('empresa', 'nombre', 'activo', 'actualizado_en')
    list_filter = ('empresa', 'activo')
    search_fields = ('empresa', 'nombre', 'descripcion')

@admin.register(CategoriaAlmacen)
class CategoriaAlmacenAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = ('nombre', 'activo', 'actualizado_en')
    list_filter = ('activo',)
    search_fields = ('nombre', 'descripcion')


@admin.register(UnidadMedidaAlmacen)
class UnidadMedidaAlmacenAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = ('nombre', 'clave', 'activo', 'actualizado_en')
    list_filter = ('activo',)
    search_fields = ('nombre', 'clave', 'descripcion')


@admin.register(UbicacionAlmacen)
class UbicacionAlmacenAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = ('nombre', 'almacen', 'rack', 'cara', 'espacio', 'tipo_ubicacion', 'activo', 'actualizado_en')
    list_filter = ('almacen', 'tipo_ubicacion', 'cara', 'activo')
    search_fields = ('nombre', 'codigo', 'rack', 'descripcion')


class ExistenciaAlmacenInline(admin.TabularInline):
    model = ExistenciaAlmacen
    extra = 0
    fields = (
        'ubicacion',
        'cantidad_total',
        'cantidad_reservada',
        'cantidad_disponible',
        'observaciones',
        'activo',
    )
    readonly_fields = ('cantidad_total', 'cantidad_reservada', 'cantidad_disponible')
    can_delete = False
    max_num = 0


@admin.register(ProductoAlmacen)
class ProductoAlmacenAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        'codigo',
        'nombre',
        'marca',
        'modelo',
        'categoria',
        'unidad',
        'stock_disponible',
        'stock_minimo',
        'activo',
    )

    list_filter = (
        'activo',
        'categoria',
        'unidad',
        'estado_uso',
        'maneja_caducidad',
        'maneja_obsolescencia',
    )

    search_fields = (
        'codigo',
        'sku',
        'codigo_barras',
        'nombre',
        'marca',
        'modelo',
        'numero_parte',
        'descripcion',
    )

    readonly_fields = (
        'fecha_ultimo_movimiento',
        'creado_en',
        'actualizado_en',
    )

    inlines = [ExistenciaAlmacenInline]


@admin.register(ExistenciaAlmacen)
class ExistenciaAlmacenAdmin(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    list_display = (
        'producto',
        'ubicacion',
        'cantidad_total',
        'cantidad_reservada',
        'cantidad_disponible',
        'activo',
    )

    list_filter = (
        'activo',
        'ubicacion',
    )

    search_fields = (
        'producto__codigo',
        'producto__nombre',
        'producto__marca',
        'producto__modelo',
        'ubicacion__nombre',
    )

    readonly_fields = (
        'cantidad_total',
        'cantidad_reservada',
        'cantidad_disponible',
        'creado_en',
        'actualizado_en',
    )


@admin.register(MovimientoInventarioAlmacen)
class MovimientoInventarioAlmacenAdmin(admin.ModelAdmin):
    list_display = (
        'creado_en', 'tipo', 'existencia', 'cantidad',
        'saldo_total_anterior', 'saldo_total_posterior', 'registrado_por',
    )
    list_filter = ('tipo', 'origen', 'creado_en')
    search_fields = (
        'existencia__producto__codigo', 'existencia__producto__nombre',
        'existencia__ubicacion__nombre', 'motivo', 'registrado_por__username',
    )
    readonly_fields = tuple(
        field.name for field in MovimientoInventarioAlmacen._meta.fields
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
    
@admin.register(ValidacionRequisicionAlmacen)
class ValidacionRequisicionAlmacenAdmin(admin.ModelAdmin):
    list_display = (
        'requisicion',
        'detalle_requisicion',
        'estado',
        'producto_exacto',
        'cantidad_disponible_exacta',
        'cantidad_faltante',
        'producto_alternativo',
        'requiere_decision_proyectos',
        'validado_por',
        'fecha_validacion',
    )

    list_filter = (
        'estado',
        'requiere_decision_proyectos',
        'fecha_validacion',
    )

    search_fields = (
        'requisicion__folio',
        'detalle_requisicion__descripcion',
        'producto_exacto__nombre',
        'producto_alternativo__nombre',
    )

    readonly_fields = (
        'cantidad_faltante',
        'fecha_validacion',
        'creado_en',
        'actualizado_en',
    )
