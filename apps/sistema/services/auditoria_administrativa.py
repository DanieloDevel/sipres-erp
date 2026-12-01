"""Políticas y snapshots compactos para administración de Sistema."""

from apps.sistema.services.auditoria_operativa import registrar_politica_evento


ACCIONES_USUARIO = (
    "USUARIO_CREADO", "USUARIO_EDITADO", "USUARIO_ACTIVADO",
    "USUARIO_DESACTIVADO", "PASSWORD_RESTABLECIDA_ADMIN",
    "PASSWORD_INICIAL_CAMBIADA",
    "ROL_ASIGNADO", "ROL_CAMBIADO",
)
ACCIONES_ROL = (
    "ROL_CREADO", "ROL_EDITADO", "ROL_ACTIVADO", "ROL_DESACTIVADO",
)
ACCIONES_PERMISOS = (
    "PERMISOS_ROL_MODIFICADOS", "PERMISOS_USUARIO_OTORGADOS",
    "PERMISOS_USUARIO_REVOCADOS", "PERMISOS_USUARIO_MODIFICADOS",
)
ACCIONES_ROLES_ADICIONALES = (
    "ROL_ADICIONAL_ASIGNADO", "ROL_ADICIONAL_RETIRADO",
)

for accion in ACCIONES_USUARIO:
    registrar_politica_evento(
        accion,
        antes=("estado",), despues=("estado",),
        referencias=("usuario_id", "rol_id"),
        metadatos=("campos_modificados",),
        anidados={
            "antes": {"estado": ("username", "activo", "staff", "perfil_activo", "rol_id", "rol", "trabajador_id", "personal_externo_id", "empresa_id", "area_id", "cambio_credencial_pendiente")},
            "despues": {"estado": ("username", "activo", "staff", "perfil_activo", "rol_id", "rol", "trabajador_id", "personal_externo_id", "empresa_id", "area_id", "cambio_credencial_pendiente")},
        },
    )
for accion in ACCIONES_ROL:
    registrar_politica_evento(
        accion,
        antes=("estado",), despues=("estado",),
        referencias=("rol_id",), metadatos=("campos_modificados",),
        anidados={
            "antes": {"estado": ("clave", "nombre", "area", "jerarquia", "activo")},
            "despues": {"estado": ("clave", "nombre", "area", "jerarquia", "activo")},
        },
    )
for accion in ACCIONES_PERMISOS:
    registrar_politica_evento(
        accion,
        antes=("permisos",), despues=("permisos",),
        referencias=("usuario_id", "rol_id"),
        metadatos=("modulos_modificados",),
        anidados={
            "antes": {"permisos": "__CODIGOS_MODULO__"},
            "despues": {"permisos": "__CODIGOS_MODULO__"},
        },
    )
for accion in ACCIONES_ROLES_ADICIONALES:
    registrar_politica_evento(
        accion,
        antes=("roles",), despues=("roles",),
        referencias=("usuario_id", "rol_id"),
        metadatos=("operacion",),
    )

registrar_politica_evento(
    "OPERACION_ADMINISTRATIVA_RECHAZADA",
    referencias=("usuario_objetivo_id", "rol_id"),
    metadatos=("permiso_requerido", "motivo", "operacion"),
)
registrar_politica_evento(
    "ERROR_ADMINISTRATIVO_SISTEMA",
    referencias=("usuario_objetivo_id", "rol_id"),
    metadatos=("operacion", "tipo_error"),
)


FACULTADES = (
    "puede_ver", "puede_crear", "puede_editar", "puede_eliminar",
    "puede_autorizar", "puede_enviar", "puede_registrar_entrada_manual", "puede_registrar_pago",
    "puede_ver_logs_operativos", "puede_administrar_folios",
    "puede_administrar_emisores", "puede_administrar_configuracion_fiscal",
    "puede_crear_prefactura", "puede_editar_prefactura",
    "puede_consultar_todas_prefacturas", "puede_reasignar_prefactura",
    "puede_confirmar_envio_prefactura",
    "puede_registrar_aceptacion_prefactura",
    "puede_preparar_material", "puede_entregar_material",
    "puede_conciliar_devolucion", "puede_ajustar_inventario",
    "puede_trasladar_inventario", "puede_resolver_incidencias",
    "puede_administrar_catalogos",
)


def snapshot_usuario(usuario):
    perfil = getattr(usuario, "perfil_sistema", None)
    rol = getattr(perfil, "rol", None) if perfil else None
    return {
        "username": usuario.get_username(),
        "activo": bool(usuario.is_active),
        "staff": bool(usuario.is_staff),
        "perfil_activo": bool(perfil.activo) if perfil else None,
        "rol_id": rol.pk if rol else None,
        "rol": rol.nombre if rol else "",
        "trabajador_id": perfil.trabajador_id if perfil else None,
        "personal_externo_id": getattr(getattr(usuario, "personal_externo", None), "pk", None),
        "empresa_id": perfil.empresa_id if perfil else None,
        "area_id": perfil.area_id if perfil else None,
        "cambio_credencial_pendiente": bool(perfil.debe_cambiar_password) if perfil else None,
    }


def snapshot_rol(rol):
    return {
        "clave": rol.clave,
        "nombre": rol.nombre,
        "area": rol.area,
        "jerarquia": rol.jerarquia,
        "activo": bool(rol.activo),
    }


def snapshot_permisos(permisos):
    """Devuelve módulo -> facultades activas, estable y sin datos personales."""
    salida = {}
    for permiso in permisos:
        salida[permiso.modulo.clave] = [
            campo.removeprefix("puede_")
            for campo in FACULTADES if getattr(permiso, campo, False)
        ]
    return dict(sorted(salida.items()))


def modulos_con_cambio(antes, despues):
    return sorted(
        modulo for modulo in set(antes) | set(despues)
        if antes.get(modulo, []) != despues.get(modulo, [])
    )


def clasificar_cambio_permisos(antes, despues):
    agregados = removidos = False
    for modulo in set(antes) | set(despues):
        previos = set(antes.get(modulo, []))
        nuevos = set(despues.get(modulo, []))
        agregados |= bool(nuevos - previos)
        removidos |= bool(previos - nuevos)
    if agregados and removidos:
        return "PERMISOS_USUARIO_MODIFICADOS"
    if agregados:
        return "PERMISOS_USUARIO_OTORGADOS"
    return "PERMISOS_USUARIO_REVOCADOS"
