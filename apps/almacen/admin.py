from django.contrib import admin

from .models import (
    CategoriaAlmacen,
    UnidadMedidaAlmacen,
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
    AlmacenFisico,
)


@admin.register(AlmacenFisico)
class AlmacenFisicoAdmin(admin.ModelAdmin):
    list_display = ('empresa', 'nombre', 'activo', 'actualizado_en')
    list_filter = ('empresa', 'activo')
    search_fields = ('empresa', 'nombre', 'descripcion')

@admin.register(CategoriaAlmacen)
class CategoriaAlmacenAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'activo', 'actualizado_en')
    list_filter = ('activo',)
    search_fields = ('nombre', 'descripcion')


@admin.register(UnidadMedidaAlmacen)
class UnidadMedidaAlmacenAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'clave', 'activo', 'actualizado_en')
    list_filter = ('activo',)
    search_fields = ('nombre', 'clave', 'descripcion')


@admin.register(UbicacionAlmacen)
class UbicacionAlmacenAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'tipo_ubicacion', 'activo', 'actualizado_en')
    list_filter = ('tipo_ubicacion', 'activo')
    search_fields = ('nombre', 'descripcion')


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
    readonly_fields = ('cantidad_disponible',)


@admin.register(ProductoAlmacen)
class ProductoAlmacenAdmin(admin.ModelAdmin):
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
class ExistenciaAlmacenAdmin(admin.ModelAdmin):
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
        'cantidad_disponible',
        'creado_en',
        'actualizado_en',
    )