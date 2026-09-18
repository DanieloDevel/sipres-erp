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
        'enviar': permiso.puede_enviar,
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
    
def obtener_accesos_efectivos_usuario(user):
    """
    Devuelve una lista de módulos con los permisos efectivos del usuario,
    indicando si vienen del rol, del permiso individual o de ambos.
    """

    if not user or not user.is_authenticated:
        return []

    modulos = ModuloSistema.objects.filter(
        activo=True
    ).order_by('orden', 'nombre')

    accesos = []

    if user.is_superuser:
        for modulo in modulos:
            accesos.append({
                'modulo': modulo,
                'origen': 'Superusuario',
                'puede_ver': True,
                'puede_crear': True,
                'puede_editar': True,
                'puede_eliminar': True,
                'puede_autorizar': True,
                'puede_enviar': True,
            })

        return accesos

    perfil = obtener_perfil_usuario(user)

    if not perfil or not perfil.activo:
        return []

    for modulo in modulos:
        permiso_rol = PermisoRolModulo.objects.filter(
            rol=perfil.rol,
            modulo=modulo
        ).first() if perfil.rol else None

        permiso_individual = PermisoUsuarioModulo.objects.filter(
            perfil=perfil,
            modulo=modulo
        ).first()

        puede_ver_rol = permiso_rol.puede_ver if permiso_rol else False
        puede_crear_rol = permiso_rol.puede_crear if permiso_rol else False
        puede_editar_rol = permiso_rol.puede_editar if permiso_rol else False
        puede_eliminar_rol = permiso_rol.puede_eliminar if permiso_rol else False
        puede_autorizar_rol = permiso_rol.puede_autorizar if permiso_rol else False
        puede_enviar_rol = permiso_rol.puede_enviar if permiso_rol else False

        puede_ver_individual = permiso_individual.puede_ver if permiso_individual else False
        puede_crear_individual = permiso_individual.puede_crear if permiso_individual else False
        puede_editar_individual = permiso_individual.puede_editar if permiso_individual else False
        puede_eliminar_individual = permiso_individual.puede_eliminar if permiso_individual else False
        puede_autorizar_individual = permiso_individual.puede_autorizar if permiso_individual else False
        puede_enviar_individual = permiso_individual.puede_enviar if permiso_individual else False

        puede_ver = puede_ver_rol or puede_ver_individual
        puede_crear = puede_crear_rol or puede_crear_individual
        puede_editar = puede_editar_rol or puede_editar_individual
        puede_eliminar = puede_eliminar_rol or puede_eliminar_individual
        puede_autorizar = puede_autorizar_rol or puede_autorizar_individual
        puede_enviar = puede_enviar_rol or puede_enviar_individual

        if not any([
            puede_ver,
            puede_crear,
            puede_editar,
            puede_eliminar,
            puede_autorizar,
            puede_enviar,
        ]):
            continue

        if permiso_rol and permiso_individual:
            origen = 'Rol + Usuario'
        elif permiso_individual:
            origen = 'Usuario'
        elif permiso_rol:
            origen = 'Rol'
        else:
            origen = 'Sin origen'

        accesos.append({
            'modulo': modulo,
            'origen': origen,
            'puede_ver': puede_ver,
            'puede_crear': puede_crear,
            'puede_editar': puede_editar,
            'puede_eliminar': puede_eliminar,
            'puede_autorizar': puede_autorizar,
            'puede_enviar': puede_enviar,
        })

    return accesos
