from apps.sistema.models import (
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    ModuloSistema,
)
from apps.sistema.services.rbac_catalogo import (
    CAMPOS_PERMISO_HEREDADOS,
    campo_permiso_heredado,
)


CAMPOS_PERMISO = CAMPOS_PERMISO_HEREDADOS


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
    campo = campo_permiso_heredado(accion)
    return bool(campo and getattr(permiso, campo, False))


# LIC-UX-LIC-20: misma facultad institucional de prefacturación que Ventas.
# No implica administración fiscal, autorización de gasto ni pagos a proveedores.
def rol_facturador_licitaciones(perfil):
    return any(r.area == 'LICITACIONES' for r in roles_efectivos_perfil(perfil))


def perfil_tiene_permiso(perfil, clave_modulo, accion='ver'):
    """Matriz común: concesión individual positiva o rol efectivo activo.

    No aplica excepciones de acceso técnico del usuario: también se usa
    para determinar la elegibilidad institucional de un perfil.
    """
    if not perfil or not perfil.pk or not perfil.activo or not clave_modulo:
        return False
    usuario = perfil.usuario
    if not usuario.is_authenticated or not usuario.is_active:
        return False
    campo = campo_permiso_heredado(accion)
    if not campo:
        return False

    permiso_individual = obtener_permiso_individual(perfil, clave_modulo)
    if permiso_tiene_accion(permiso_individual, accion):
        return True

    return permisos_roles_efectivos(perfil).filter(
        modulo__clave=clave_modulo,
        **{campo: True},
    ).exists()


def usuario_tiene_permiso(user, clave_modulo, accion='ver'):
    if not user or not user.is_authenticated or not user.is_active:
        return False

    if user.is_superuser:
        return True

    perfil = obtener_perfil_usuario(user)
    if not perfil or not perfil.activo:
        return False

    if (clave_modulo == 'FINANZAS' and accion in ('ver', 'crear_prefactura', 'editar_prefactura')
            and rol_facturador_licitaciones(perfil)
            and ModuloSistema.objects.filter(clave='FINANZAS', activo=True).exists()):
        return True

    return perfil_tiene_permiso(perfil, clave_modulo, accion)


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
    if rol_facturador_licitaciones(perfil):
        modulos_ids.update(ModuloSistema.objects.filter(clave='FINANZAS', activo=True).values_list('pk', flat=True))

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
                'puede_registrar_pago': True,
                'puede_administrar_folios': True,
                'puede_administrar_emisores': True,
                'puede_administrar_configuracion_fiscal': True,
                'puede_crear_prefactura': True,
                'puede_editar_prefactura': True,
                'puede_consultar_todas_prefacturas': True,
                'puede_reasignar_prefactura': True,
                'puede_confirmar_envio_prefactura': True,
                'puede_registrar_aceptacion_prefactura': True,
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
            'puede_crear_prefactura', 'puede_editar_prefactura',
            'puede_consultar_todas_prefacturas', 'puede_reasignar_prefactura',
            'puede_confirmar_envio_prefactura',
            'puede_registrar_aceptacion_prefactura',
        )}

        if modulo.clave == 'FINANZAS' and rol_facturador_licitaciones(perfil):
            puede_ver_rol = True
            granulares_rol['puede_crear_prefactura'] = True
            granulares_rol['puede_editar_prefactura'] = True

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
