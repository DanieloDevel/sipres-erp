from django.contrib import admin
from .models import Empresa, ConfiguracionSalarioContractual, SalarioMinimoGeneral


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'nombre_comercial',
        'razon_social',
        'rfc',
        'activa',
    )

    list_filter = (
        'activa',
    )

    search_fields = (
        'nombre_comercial',
        'razon_social',
        'rfc',
    )


@admin.register(ConfiguracionSalarioContractual)
class ConfiguracionSalarioContractualAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'monto_diario', 'vigencia_inicio', 'vigencia_fin', 'activa')
    list_filter = ('activa',)
    search_fields = ('nombre', 'fundamento_observaciones')


@admin.register(SalarioMinimoGeneral)
class SalarioMinimoGeneralAdmin(admin.ModelAdmin):
    list_display = (
        'anio',
        'monto_diario',
        'vigencia_inicio',
        'vigencia_fin',
        'activo',
    )
    list_filter = ('activo', 'anio')
    search_fields = ('fuente_referencia', 'observaciones')
