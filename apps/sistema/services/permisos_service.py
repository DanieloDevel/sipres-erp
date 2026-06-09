from apps.sistema.models import (
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    ModuloSistema,
)


def obtener_perfil_usuario(user):
    if not user or not user.is_authenticated:
        return None

    return getattr(user, 'perfil_sistema', None)


def obtener_permiso_individual(perfil, clave_modulo):
    if not perfil:
        return None

    return PermisoUsuarioModulo.objects.select_related('modulo').filter(
        perfil=perfil,
        modulo__clave=clave_modulo,
        modulo__activo=True
    ).first()


def obtener_permiso_rol(perfil, clave_modulo):
    if not perfil or not perfil.rol:
        return None

    return PermisoRolModulo.objects.select_related('modulo').filter(
        rol=perfil.rol,
        modulo__clave=clave_modulo,
        modulo__activo=True
    ).first()


def permiso_tiene_accion(permiso, accion):
    if not permiso:
        return False

    mapa_permisos = {
        'ver': permiso.puede_ver,
        'crear': permiso.puede_crear,
        'editar': permiso.puede_editar,
        'eliminar': permiso.puede_eliminar,
        'autorizar': permiso.puede_autorizar,
    }

    return mapa_permisos.get(accion, False)


def usuario_tiene_permiso(user, clave_modulo, accion='ver'):
    if not user or not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    perfil = obtener_perfil_usuario(user)

    if not perfil or not perfil.activo:
        return False

    permiso_individual = obtener_permiso_individual(perfil, clave_modulo)

    if permiso_individual and permiso_tiene_accion(permiso_individual, accion):
        return True

    permiso_rol = obtener_permiso_rol(perfil, clave_modulo)

    return permiso_tiene_accion(permiso_rol, accion)


def usuario_puede_ver_modulo(user, clave_modulo):
    return usuario_tiene_permiso(user, clave_modulo, 'ver')


def obtener_modulos_visibles_usuario(user):
    if not user or not user.is_authenticated:
        return []

    if user.is_superuser:
        return ModuloSistema.objects.filter(activo=True).order_by('orden', 'nombre')

    perfil = obtener_perfil_usuario(user)

    if not perfil or not perfil.activo:
        return []

    modulos_ids = set()

    permisos_rol = PermisoRolModulo.objects.filter(
        rol=perfil.rol,
        modulo__activo=True,
        puede_ver=True
    ).values_list('modulo_id', flat=True)

    modulos_ids.update(permisos_rol)

    permisos_individuales = PermisoUsuarioModulo.objects.filter(
        perfil=perfil,
        modulo__activo=True,
        puede_ver=True
    ).values_list('modulo_id', flat=True)

    modulos_ids.update(permisos_individuales)

    return ModuloSistema.objects.filter(
        id__in=modulos_ids,
        activo=True
    ).order_by('orden', 'nombre')