from django.contrib import admin

from .models import (
    RolSistema,
    ModuloSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    PerfilUsuarioSistema,
)


@admin.register(RolSistema)
class RolSistemaAdmin(admin.ModelAdmin):
    list_display = ('id', 'nombre', 'area', 'jerarquia', 'activo')
    list_filter = ('area', 'jerarquia', 'activo')
    search_fields = ('nombre', 'descripcion')


@admin.register(ModuloSistema)
class ModuloSistemaAdmin(admin.ModelAdmin):
    list_display = ('id', 'clave', 'nombre', 'url_name', 'orden', 'activo')
    list_filter = ('activo',)
    search_fields = ('clave', 'nombre', 'url_name')
    ordering = ('orden', 'nombre')


@admin.register(PermisoRolModulo)
class PermisoRolModuloAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'rol',
        'modulo',
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_enviar',
    )
    list_filter = (
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_enviar',
        'rol__area',
        'rol__jerarquia',
        'modulo',
    )
    search_fields = ('rol__nombre', 'modulo__nombre', 'modulo__clave')


@admin.register(PerfilUsuarioSistema)
class PerfilUsuarioSistemaAdmin(admin.ModelAdmin):
    list_display = ('id', 'usuario', 'rol', 'trabajador', 'activo')
    list_filter = ('activo', 'rol__area', 'rol__jerarquia')
    search_fields = (
        'usuario__username',
        'usuario__first_name',
        'usuario__last_name',
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
    )

@admin.register(PermisoUsuarioModulo)
class PermisoUsuarioModuloAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'perfil',
        'modulo',
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_enviar',
    )

    list_filter = (
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_enviar',
        'modulo',
        'perfil__rol__area',
        'perfil__rol__jerarquia',
    )

    search_fields = (
        'perfil__usuario__username',
        'perfil__usuario__first_name',
        'perfil__usuario__last_name',
        'modulo__nombre',
        'modulo__clave',
    )
