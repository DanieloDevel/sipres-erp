from django.contrib import admin
from .models import Empresa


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