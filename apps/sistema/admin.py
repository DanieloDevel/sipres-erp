from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import transaction

from .models import (
    RolSistema,
    ModuloSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    PerfilUsuarioSistema,
    EventoOperativo,
)
from apps.sistema.services.auditoria_administrativa import (
    snapshot_permisos,
    snapshot_rol,
    snapshot_usuario,
)
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_no_bloqueante,
    registrar_evento_operativo,
)
from apps.sistema.services.permisos_service import usuario_puede_ver_logs_operativos

User = get_user_model()


# SEC-03: Django Admin is a technical interface, not the delegated Sistema UI.
# Includes auth.Group and other registered models that could grant authority.
def _permiso_admin_tecnico(request):
    return bool(request.user.is_active and request.user.is_staff and request.user.is_superuser)


admin.site.has_permission = _permiso_admin_tecnico


class AuditoriaAdminMixin:
    """Registra rechazos/errores después de que el atomic interno del Admin terminó."""

    operacion_auditada = 'ADMIN_SISTEMA'

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except Http404:
            raise
        except PermissionDenied:
            registrar_evento_no_bloqueante(
                modulo='SISTEMA', accion='OPERACION_ADMINISTRATIVA_RECHAZADA',
                resultado=EventoOperativo.Resultado.RECHAZADO,
                descripcion='Se rechazó una operación administrativa desde Django Admin.',
                entidad_tipo='sistema.OperacionAdministrativa',
                entidad_id=str(object_id or ''), actor=request.user,
                referencias={}, metadatos={
                    'permiso_requerido': 'ADMIN/change',
                    'motivo': 'operacion_no_autorizada',
                    'operacion': self.operacion_auditada,
                }, origen=EventoOperativo.Origen.ADMIN,
            )
            raise
        except Exception as exc:
            registrar_evento_no_bloqueante(
                modulo='SISTEMA', accion='ERROR_ADMINISTRATIVO_SISTEMA',
                resultado=EventoOperativo.Resultado.ERROR,
                descripcion='Una operación de Django Admin falló y fue revertida.',
                entidad_tipo='sistema.OperacionAdministrativa',
                entidad_id=str(object_id or ''), actor=request.user,
                referencias={}, metadatos={
                    'operacion': self.operacion_auditada,
                    'tipo_error': exc.__class__.__name__,
                }, origen=EventoOperativo.Origen.ADMIN,
            )
            raise


def _registrar_admin(request, *, accion, descripcion, entidad_tipo, objeto,
                     antes=None, despues=None, referencias=None,
                     campos_modificados=None):
    registrar_evento_operativo(
        modulo='SISTEMA', accion=accion,
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion=descripcion, entidad_tipo=entidad_tipo,
        entidad_id=objeto.pk, entidad_etiqueta=str(objeto),
        actor=request.user, antes={'estado': antes} if antes else {},
        despues={'estado': despues} if despues else {},
        referencias=referencias or {},
        metadatos={'campos_modificados': campos_modificados or []},
        origen=EventoOperativo.Origen.ADMIN,
    )


try:
    admin.site.unregister(User)
except admin.sites.NotRegistered:
    pass


@admin.register(User)
class UsuarioAuditadoAdmin(AuditoriaAdminMixin, UserAdmin):
    """Conserva UserAdmin y audita altas/ediciones; no registra hashes."""

    def save_model(self, request, obj, form, change):
        anterior = None
        if change:
            anterior = snapshot_usuario(User.objects.get(pk=obj.pk))
        super().save_model(request, obj, form, change)
        if change and not form.changed_data:
            return
        posterior = snapshot_usuario(obj)
        campos = sorted(
            campo for campo in form.changed_data
            if 'password' not in campo.lower()
        )
        if not change:
            accion = 'USUARIO_CREADO'
        elif anterior['activo'] != posterior['activo']:
            accion = 'USUARIO_ACTIVADO' if posterior['activo'] else 'USUARIO_DESACTIVADO'
        else:
            accion = 'USUARIO_EDITADO'
        _registrar_admin(
            request, accion=accion,
            descripcion=f'Se administró la cuenta {obj.username} desde Django Admin.',
            entidad_tipo='auth.User', objeto=obj, antes=anterior,
            despues=posterior, referencias={'usuario_id': obj.pk},
            campos_modificados=campos,
        )

    @transaction.atomic
    def user_change_password(self, request, id, form_url=''):
        usuario = self.get_object(request, id)
        hash_anterior = usuario.password if usuario and request.method == 'POST' else None
        respuesta = super().user_change_password(request, id, form_url)
        if usuario and hash_anterior is not None:
            usuario.refresh_from_db(fields=['password'])
            if usuario.password != hash_anterior:
                registrar_evento_operativo(
                    modulo='SISTEMA', accion='PASSWORD_RESTABLECIDA_ADMIN',
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion=f'Se restableció la contraseña de {usuario.username} desde Django Admin.',
                    entidad_tipo='auth.User', entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=request.user,
                    referencias={'usuario_id': usuario.pk},
                    origen=EventoOperativo.Origen.ADMIN,
                )
        return respuesta


@admin.register(RolSistema)
class RolSistemaAdmin(AuditoriaAdminMixin, admin.ModelAdmin):
    list_display = ('id', 'clave', 'nombre', 'area', 'jerarquia', 'activo')
    list_filter = ('area', 'jerarquia', 'activo')
    search_fields = ('clave', 'nombre', 'descripcion')

    def save_model(self, request, obj, form, change):
        anterior = snapshot_rol(RolSistema.objects.get(pk=obj.pk)) if change else None
        super().save_model(request, obj, form, change)
        if change and not form.changed_data:
            return
        posterior = snapshot_rol(obj)
        if not change:
            accion = 'ROL_CREADO'
        elif 'activo' in form.changed_data:
            accion = 'ROL_ACTIVADO' if obj.activo else 'ROL_DESACTIVADO'
        else:
            accion = 'ROL_EDITADO'
        _registrar_admin(
            request, accion=accion,
            descripcion=f'Se administró el rol {obj.nombre}.',
            entidad_tipo='sistema.RolSistema', objeto=obj,
            antes=anterior, despues=posterior,
            referencias={'rol_id': obj.pk},
            campos_modificados=sorted(form.changed_data),
        )


@admin.register(ModuloSistema)
class ModuloSistemaAdmin(admin.ModelAdmin):
    list_display = ('id', 'clave', 'nombre', 'url_name', 'orden', 'activo')
    list_filter = ('activo',)
    search_fields = ('clave', 'nombre', 'url_name')
    ordering = ('orden', 'nombre')


@admin.register(PermisoRolModulo)
class PermisoRolModuloAdmin(AuditoriaAdminMixin, admin.ModelAdmin):
    list_display = (
        'id',
        'rol',
        'modulo',
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_registrar_pago',
        'puede_administrar_folios',
        'puede_administrar_emisores',
        'puede_administrar_configuracion_fiscal',
        'puede_crear_prefactura',
        'puede_editar_prefactura',
        'puede_consultar_todas_prefacturas',
        'puede_reasignar_prefactura',
        'puede_confirmar_envio_prefactura',
        'puede_registrar_aceptacion_prefactura',
        'puede_enviar',
        'puede_registrar_entrada_manual',
        'puede_preparar_material',
        'puede_entregar_material',
        'puede_conciliar_devolucion',
        'puede_ajustar_inventario',
        'puede_trasladar_inventario',
        'puede_resolver_incidencias',
        'puede_administrar_catalogos',
        'puede_ver_logs_operativos',
    )
    list_filter = (
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_registrar_pago',
        'puede_administrar_folios',
        'puede_administrar_emisores',
        'puede_administrar_configuracion_fiscal',
        'puede_crear_prefactura',
        'puede_editar_prefactura',
        'puede_consultar_todas_prefacturas',
        'puede_reasignar_prefactura',
        'puede_confirmar_envio_prefactura',
        'puede_registrar_aceptacion_prefactura',
        'puede_enviar',
        'puede_registrar_entrada_manual',
        'puede_preparar_material',
        'puede_entregar_material',
        'puede_conciliar_devolucion',
        'puede_ajustar_inventario',
        'puede_trasladar_inventario',
        'puede_resolver_incidencias',
        'puede_administrar_catalogos',
        'puede_ver_logs_operativos',
        'rol__area',
        'rol__jerarquia',
        'modulo',
    )
    search_fields = ('rol__nombre', 'modulo__nombre', 'modulo__clave')

    def save_model(self, request, obj, form, change):
        anterior = {}
        if change:
            previo = PermisoRolModulo.objects.select_related('modulo').get(pk=obj.pk)
            anterior = snapshot_permisos([previo])
            if (
                previo.puede_ver_logs_operativos != obj.puede_ver_logs_operativos
                and not usuario_puede_ver_logs_operativos(request.user)
            ):
                raise PermissionDenied('No puede modificar el acceso a logs operativos.')
        elif (
            obj.puede_ver_logs_operativos
            and not usuario_puede_ver_logs_operativos(request.user)
        ):
            raise PermissionDenied('No puede conceder acceso a logs operativos.')
        super().save_model(request, obj, form, change)
        posterior = snapshot_permisos([obj])
        if anterior != posterior:
            registrar_evento_operativo(
                modulo='SISTEMA', accion='PERMISOS_ROL_MODIFICADOS',
                resultado=EventoOperativo.Resultado.EXITOSO,
                descripcion=f'Se modificaron permisos del rol {obj.rol}.',
                entidad_tipo='sistema.RolSistema', entidad_id=obj.rol_id,
                entidad_etiqueta=str(obj.rol), actor=request.user,
                antes={'permisos': anterior}, despues={'permisos': posterior},
                referencias={'rol_id': obj.rol_id},
                metadatos={'modulos_modificados': [obj.modulo.clave]},
                origen=EventoOperativo.Origen.ADMIN,
            )


@admin.register(PerfilUsuarioSistema)
class PerfilUsuarioSistemaAdmin(AuditoriaAdminMixin, admin.ModelAdmin):
    list_display = ('id', 'usuario', 'rol', 'trabajador', 'activo')
    list_filter = ('activo', 'rol__area', 'rol__jerarquia')
    filter_horizontal = ('roles_adicionales',)
    search_fields = (
        'usuario__username',
        'usuario__first_name',
        'usuario__last_name',
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
    )

    def save_model(self, request, obj, form, change):
        rol_anterior = None
        activo_anterior = None
        estado_anterior = None
        if change:
            perfil_anterior = PerfilUsuarioSistema.objects.select_related(
                'usuario', 'rol', 'trabajador'
            ).get(pk=obj.pk)
            rol_anterior = perfil_anterior.rol_id
            activo_anterior = perfil_anterior.activo
            estado_anterior = snapshot_usuario(perfil_anterior.usuario)
        super().save_model(request, obj, form, change)
        if rol_anterior != obj.rol_id:
            accion = 'ROL_CAMBIADO' if rol_anterior else 'ROL_ASIGNADO'
            usuario = obj.usuario
            estado = snapshot_usuario(usuario)
            _registrar_admin(
                request, accion=accion,
                descripcion=f'Se cambió el rol de {usuario.username}.',
                entidad_tipo='auth.User', objeto=usuario,
                antes={'rol_id': rol_anterior}, despues=estado,
                referencias={'usuario_id': usuario.pk, 'rol_id': obj.rol_id},
                campos_modificados=['rol'],
            )
        if change and activo_anterior != obj.activo:
            usuario = obj.usuario
            estado = snapshot_usuario(usuario)
            accion = 'USUARIO_ACTIVADO' if obj.activo else 'USUARIO_DESACTIVADO'
            _registrar_admin(
                request, accion=accion,
                descripcion=f'Se cambió el estado del perfil de {usuario.username}.',
                entidad_tipo='auth.User', objeto=usuario,
                antes=estado_anterior, despues=estado,
                referencias={'usuario_id': usuario.pk, 'rol_id': obj.rol_id},
                campos_modificados=['perfil_activo'],
            )

@admin.register(PermisoUsuarioModulo)
class PermisoUsuarioModuloAdmin(AuditoriaAdminMixin, admin.ModelAdmin):
    list_display = (
        'id',
        'perfil',
        'modulo',
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_registrar_pago',
        'puede_administrar_folios',
        'puede_administrar_emisores',
        'puede_administrar_configuracion_fiscal',
        'puede_crear_prefactura',
        'puede_editar_prefactura',
        'puede_consultar_todas_prefacturas',
        'puede_reasignar_prefactura',
        'puede_confirmar_envio_prefactura',
        'puede_registrar_aceptacion_prefactura',
        'puede_enviar',
        'puede_registrar_entrada_manual',
        'puede_ver_logs_operativos',
    )

    list_filter = (
        'puede_ver',
        'puede_crear',
        'puede_editar',
        'puede_eliminar',
        'puede_autorizar',
        'puede_registrar_pago',
        'puede_administrar_folios',
        'puede_administrar_emisores',
        'puede_administrar_configuracion_fiscal',
        'puede_crear_prefactura',
        'puede_editar_prefactura',
        'puede_consultar_todas_prefacturas',
        'puede_reasignar_prefactura',
        'puede_confirmar_envio_prefactura',
        'puede_registrar_aceptacion_prefactura',
        'puede_enviar',
        'puede_registrar_entrada_manual',
        'puede_ver_logs_operativos',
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

    def save_model(self, request, obj, form, change):
        anterior = {}
        if change:
            previo = PermisoUsuarioModulo.objects.select_related('modulo').get(pk=obj.pk)
            anterior = snapshot_permisos([previo])
            if (
                previo.puede_ver_logs_operativos != obj.puede_ver_logs_operativos
                and not usuario_puede_ver_logs_operativos(request.user)
            ):
                raise PermissionDenied('No puede modificar el acceso a logs operativos.')
        elif (
            obj.puede_ver_logs_operativos
            and not usuario_puede_ver_logs_operativos(request.user)
        ):
            raise PermissionDenied('No puede conceder acceso a logs operativos.')
        super().save_model(request, obj, form, change)
        posterior = snapshot_permisos([obj])
        if anterior != posterior:
            previas = set(anterior.get(obj.modulo.clave, []))
            nuevas = set(posterior.get(obj.modulo.clave, []))
            if nuevas - previas and previas - nuevas:
                accion = 'PERMISOS_USUARIO_MODIFICADOS'
            elif nuevas - previas:
                accion = 'PERMISOS_USUARIO_OTORGADOS'
            else:
                accion = 'PERMISOS_USUARIO_REVOCADOS'
            usuario = obj.perfil.usuario
            registrar_evento_operativo(
                modulo='SISTEMA', accion=accion,
                resultado=EventoOperativo.Resultado.EXITOSO,
                descripcion=f'Se modificaron permisos adicionales de {usuario.username}.',
                entidad_tipo='auth.User', entidad_id=usuario.pk,
                entidad_etiqueta=usuario.username, actor=request.user,
                antes={'permisos': anterior}, despues={'permisos': posterior},
                referencias={'usuario_id': usuario.pk, 'rol_id': obj.perfil.rol_id},
                metadatos={'modulos_modificados': [obj.modulo.clave]},
                origen=EventoOperativo.Origen.ADMIN,
            )


@admin.register(EventoOperativo)
class EventoOperativoAdmin(admin.ModelAdmin):
    list_display = (
        'ocurrido_en', 'modulo', 'accion', 'resultado',
        'actor_username_snapshot', 'entidad_tipo', 'entidad_id',
    )
    list_filter = ('modulo', 'resultado', 'actor_tipo', 'origen')
    search_fields = (
        'accion', 'descripcion', 'actor_username_snapshot',
        'entidad_tipo', 'entidad_id', 'documento_referencia',
    )
    readonly_fields = tuple(field.name for field in EventoOperativo._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return bool(obj is not None and request.method in ('GET', 'HEAD', 'OPTIONS'))

    def has_delete_permission(self, request, obj=None):
        return False
