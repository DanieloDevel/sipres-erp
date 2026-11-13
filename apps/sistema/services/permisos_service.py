from apps.sistema.models import (
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    ModuloSistema,
)


CAMPOS_PERMISO = (
    'puede_ver', 'puede_crear', 'puede_editar', 'puede_eliminar',
    'puede_autorizar', 'puede_enviar', 'puede_registrar_entrada_manual',
    'puede_ver_logs_operativos', 'puede_preparar_material',
    'puede_entregar_material', 'puede_conciliar_devolucion',
    'puede_ajustar_inventario', 'puede_trasladar_inventario',
    'puede_resolver_incidencias', 'puede_administrar_catalogos', 'puede_registrar_pago',
    'puede_administrar_folios',
    'puede_administrar_emisores', 'puede_administrar_configuracion_fiscal',
)


def roles_efectivos_perfil(perfil):
    """Rol principal y adicionales activos, sin duplicados y en orden estable."""
    if not perfil or not perfil.activo:
        return ()
    roles = []
    if perfil.rol_id and perfil.rol.activo:
        roles.append(perfil.rol)
    roles.extend(perfil.roles_adicionales.filter(activo=True).order_by('area', 'jerarquia', 'clave'))
    return tuple({rol.pk: rol for rol in roles}.values())


def permisos_roles_efectivos(perfil, modulo=None):
    roles = roles_efectivos_perfil(perfil)
    if not roles:
        return PermisoRolModulo.objects.none()
    consulta = PermisoRolModulo.objects.select_related('rol', 'modulo').filter(
        rol__in=roles, modulo__activo=True,
    )
    if modulo is not None:
        consulta = consulta.filter(modulo=modulo)
    return consulta


def resumen_permisos_roles(perfil, modulo):
    permisos = list(permisos_roles_efectivos(perfil, modulo))
    resumen = {campo: any(getattr(item, campo, False) for item in permisos) for campo in CAMPOS_PERMISO}
    resumen['roles'] = tuple(item.rol for item in permisos)
    return resumen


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
    if not perfil:
        return None

    return permisos_roles_efectivos(perfil).filter(
        modulo__clave=clave_modulo,
    ).order_by('pk').first()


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
        'registrar_entrada_manual': permiso.puede_registrar_entrada_manual,
        'ver_logs_operativos': permiso.puede_ver_logs_operativos,
        'preparar_material': permiso.puede_preparar_material,
        'entregar_material': permiso.puede_entregar_material,
        'conciliar_devolucion': permiso.puede_conciliar_devolucion,
        'ajustar_inventario': permiso.puede_ajustar_inventario,
        'trasladar_inventario': permiso.puede_trasladar_inventario,
        'resolver_incidencias': permiso.puede_resolver_incidencias,
        'administrar_catalogos': permiso.puede_administrar_catalogos,
        'registrar_pago': permiso.puede_registrar_pago,
        'administrar_folios': permiso.puede_administrar_folios,
        'administrar_emisores': permiso.puede_administrar_emisores,
        'administrar_configuracion_fiscal': permiso.puede_administrar_configuracion_fiscal,
    }

    return mapa_permisos.get(accion, False)


def usuario_tiene_permiso(user, clave_modulo, accion='ver'):
    if not user or not user.is_authenticated or not user.is_active:
        return False

    if user.is_superuser:
        return True

    perfil = obtener_perfil_usuario(user)

    if not perfil or not perfil.activo:
        return False

    permiso_individual = obtener_permiso_individual(perfil, clave_modulo)

    if permiso_individual and permiso_tiene_accion(permiso_individual, accion):
        return True

    roles_ids = list(
        perfil.roles_adicionales.filter(activo=True).values_list('pk', flat=True)
    )
    if perfil.rol_id and perfil.rol.activo:
        roles_ids.append(perfil.rol_id)
    if not roles_ids:
        return False

    campo = {
        'ver': 'puede_ver',
        'crear': 'puede_crear',
        'editar': 'puede_editar',
        'eliminar': 'puede_eliminar',
        'autorizar': 'puede_autorizar',
        'enviar': 'puede_enviar',
        'registrar_entrada_manual': 'puede_registrar_entrada_manual',
        'ver_logs_operativos': 'puede_ver_logs_operativos',
        'preparar_material': 'puede_preparar_material',
        'entregar_material': 'puede_entregar_material',
        'conciliar_devolucion': 'puede_conciliar_devolucion',
        'ajustar_inventario': 'puede_ajustar_inventario',
        'trasladar_inventario': 'puede_trasladar_inventario',
        'resolver_incidencias': 'puede_resolver_incidencias',
        'administrar_catalogos': 'puede_administrar_catalogos',
        'registrar_pago': 'puede_registrar_pago',
        'administrar_folios': 'puede_administrar_folios',
        'administrar_emisores': 'puede_administrar_emisores',
        'administrar_configuracion_fiscal': 'puede_administrar_configuracion_fiscal',
    }.get(accion)
    return bool(
        campo
        and PermisoRolModulo.objects.filter(
            rol_id__in=roles_ids,
            modulo__clave=clave_modulo,
            modulo__activo=True,
            **{campo: True},
        ).exists()
    )


def usuario_puede_ver_modulo(user, clave_modulo):
    return usuario_tiene_permiso(user, clave_modulo, 'ver')


def usuario_puede_ver_logs_operativos(user):
    """Acceso transversal: Dirección vigente o concesión explícita de Sistema."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    perfil = obtener_perfil_usuario(user)
    if not perfil or not perfil.activo:
        return False
    trabajador = perfil.trabajador
    if trabajador is not None and not trabajador.activo:
        return False
    permiso_explicito = usuario_tiene_permiso(
        user, 'SISTEMA', 'ver_logs_operativos'
    )
    roles = roles_efectivos_perfil(perfil)
    direccion_vigente = bool(
        any(rol.area == rol.AreaSistema.DIRECCION for rol in roles)
        and usuario_tiene_permiso(user, 'DIRECCION', 'ver')
    )
    return permiso_explicito or direccion_vigente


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
        rol__in=roles_efectivos_perfil(perfil),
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
                'puede_registrar_entrada_manual': True,
                'puede_ver_logs_operativos': True,
                'puede_preparar_material': True,
                'puede_entregar_material': True,
                'puede_conciliar_devolucion': True,
                'puede_ajustar_inventario': True,
                'puede_trasladar_inventario': True,
                'puede_resolver_incidencias': True,
                'puede_administrar_catalogos': True,
            })

        return accesos

    perfil = obtener_perfil_usuario(user)

    if not perfil or not perfil.activo:
        return []

    for modulo in modulos:
        permisos_rol = list(permisos_roles_efectivos(perfil, modulo))

        permiso_individual = PermisoUsuarioModulo.objects.filter(
            perfil=perfil,
            modulo=modulo
        ).first()

        puede_ver_rol = any(item.puede_ver for item in permisos_rol)
        puede_crear_rol = any(item.puede_crear for item in permisos_rol)
        puede_editar_rol = any(item.puede_editar for item in permisos_rol)
        puede_eliminar_rol = any(item.puede_eliminar for item in permisos_rol)
        puede_autorizar_rol = any(item.puede_autorizar for item in permisos_rol)
        puede_enviar_rol = any(item.puede_enviar for item in permisos_rol)
        puede_entrada_manual_rol = any(item.puede_registrar_entrada_manual for item in permisos_rol)
        puede_logs_rol = any(item.puede_ver_logs_operativos for item in permisos_rol)
        granulares_rol = {campo: any(getattr(item, campo, False) for item in permisos_rol) for campo in (
            'puede_preparar_material', 'puede_entregar_material',
            'puede_conciliar_devolucion', 'puede_ajustar_inventario',
            'puede_trasladar_inventario', 'puede_resolver_incidencias',
            'puede_administrar_catalogos', 'puede_registrar_pago',
            'puede_administrar_folios',
            'puede_administrar_emisores', 'puede_administrar_configuracion_fiscal',
        )}

        puede_ver_individual = permiso_individual.puede_ver if permiso_individual else False
        puede_crear_individual = permiso_individual.puede_crear if permiso_individual else False
        puede_editar_individual = permiso_individual.puede_editar if permiso_individual else False
        puede_eliminar_individual = permiso_individual.puede_eliminar if permiso_individual else False
        puede_autorizar_individual = permiso_individual.puede_autorizar if permiso_individual else False
        puede_enviar_individual = permiso_individual.puede_enviar if permiso_individual else False
        puede_entrada_manual_individual = permiso_individual.puede_registrar_entrada_manual if permiso_individual else False
        puede_logs_individual = permiso_individual.puede_ver_logs_operativos if permiso_individual else False
        granulares_individual = {campo: getattr(permiso_individual, campo, False) for campo in granulares_rol}

        puede_ver = puede_ver_rol or puede_ver_individual
        puede_crear = puede_crear_rol or puede_crear_individual
        puede_editar = puede_editar_rol or puede_editar_individual
        puede_eliminar = puede_eliminar_rol or puede_eliminar_individual
        puede_autorizar = puede_autorizar_rol or puede_autorizar_individual
        puede_enviar = puede_enviar_rol or puede_enviar_individual
        puede_registrar_entrada_manual = puede_entrada_manual_rol or puede_entrada_manual_individual
        puede_ver_logs_operativos = puede_logs_rol or puede_logs_individual
        granulares = {campo: granulares_rol[campo] or granulares_individual[campo] for campo in granulares_rol}

        if not any([
            puede_ver,
            puede_crear,
            puede_editar,
            puede_eliminar,
            puede_autorizar,
            puede_enviar,
            puede_registrar_entrada_manual,
            puede_ver_logs_operativos,
            *granulares.values(),
        ]):
            continue

        roles_origen = tuple(item.rol for item in permisos_rol if any(
            getattr(item, campo, False) for campo in CAMPOS_PERMISO
        ))
        permiso_individual_activo = bool(
            permiso_individual and any(
                getattr(permiso_individual, campo, False) for campo in CAMPOS_PERMISO
            )
        )
        if roles_origen and permiso_individual_activo:
            origen = 'Roles institucionales + permiso individual'
        elif permiso_individual_activo:
            origen = 'Permiso individual'
        elif roles_origen:
            origen = 'Roles institucionales'
        else:
            origen = 'Sin origen'

        accesos.append({
            'modulo': modulo,
            'origen': origen,
            'roles_origen': roles_origen,
            'puede_ver': puede_ver,
            'puede_crear': puede_crear,
            'puede_editar': puede_editar,
            'puede_eliminar': puede_eliminar,
            'puede_autorizar': puede_autorizar,
            'puede_enviar': puede_enviar,
            'puede_registrar_entrada_manual': puede_registrar_entrada_manual,
            'puede_ver_logs_operativos': puede_ver_logs_operativos,
            **granulares,
        })

    return accesos
