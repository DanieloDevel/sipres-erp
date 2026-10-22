from django.contrib import admin
from apps.sistema.admin_mixins import AdminAuditableMixin

from .models import ChecklistInduccion, ChecklistInduccionDetalle


class ChecklistInduccionDetalleInline(admin.TabularInline):
    model = ChecklistInduccionDetalle
    extra = 0
    fields = (
        'orden',
        'seccion',
        'descripcion',
        'marcado',
        'marcado_en',
    )
    readonly_fields = (
        'marcado_en',
    )


@admin.register(ChecklistInduccion)
class ChecklistInduccionAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        'id',
        'nombre_mostrado',
        'empresa_mostrada',
        'area_mostrada',
        'puesto_mostrado',
        'fecha_induccion',
        'estado',
        'total_marcados',
        'total_items',
        'registrado_por',
        'creado_en',
    )

    list_filter = (
        'estado',
        'fecha_induccion',
        'activo',
    )

    search_fields = (
        'nombre_persona',
        'empresa_texto',
        'area_texto',
        'puesto_texto',
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
    )

    readonly_fields = (
        'fecha_generacion_documento',
        'fecha_subida_firmado',
        'documento_expediente',
        'creado_en',
        'actualizado_en',
    )

    fieldsets = (
        ('Persona que recibe inducción', {
            'fields': (
                'nombre_persona',
                'empresa_texto',
                'area_texto',
                'puesto_texto',
                'trabajador',
            )
        }),
        ('Datos del checklist', {
            'fields': (
                'fecha_induccion',
                'estado',
                'observaciones',
                'registrado_por',
                'activo',
            )
        }),
        ('Documento para firma física', {
            'fields': (
                'documento_generado',
                'fecha_generacion_documento',
            )
        }),
        ('Documento firmado', {
            'fields': (
                'documento_firmado',
                'fecha_subida_firmado',
                'documento_expediente',
            )
        }),
        ('Control', {
            'fields': (
                'creado_en',
                'actualizado_en',
            )
        }),
    )

    inlines = [
        ChecklistInduccionDetalleInline,
    ]

    @admin.display(description='Persona')
    def nombre_mostrado(self, obj):
        return obj.nombre_mostrado

    @admin.display(description='Empresa')
    def empresa_mostrada(self, obj):
        return obj.empresa_mostrada

    @admin.display(description='Área')
    def area_mostrada(self, obj):
        return obj.area_mostrada

    @admin.display(description='Puesto')
    def puesto_mostrado(self, obj):
        return obj.puesto_mostrado


@admin.register(ChecklistInduccionDetalle)
class ChecklistInduccionDetalleAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        'checklist',
        'orden',
        'seccion',
        'descripcion',
        'marcado',
        'marcado_en',
    )

    list_filter = (
        'seccion',
        'marcado',
    )

    search_fields = (
        'descripcion',
        'checklist__nombre_persona',
        'checklist__empresa_texto',
        'checklist__area_texto',
        'checklist__puesto_texto',
        'checklist__trabajador__nombre',
        'checklist__trabajador__apellido_paterno',
        'checklist__trabajador__apellido_materno',
    )
