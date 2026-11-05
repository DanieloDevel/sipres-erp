"""Política de acceso transversal y operativo a los submódulos de Almacén."""

from apps.sistema.models import ModuloSistema
from apps.sistema.services.permisos_service import (
    obtener_permiso_individual,
    obtener_perfil_usuario,
    resumen_permisos_roles,
    usuario_tiene_permiso,
)


ACCIONES_OPERATIVAS_ALMACEN = (
    "crear", "editar", "eliminar", "autorizar", "enviar",
    "registrar_entrada_manual", "preparar_material", "entregar_material",
    "conciliar_devolucion", "ajustar_inventario", "trasladar_inventario",
    "resolver_incidencias", "administrar_catalogos",
)

RUTAS_CONSULTA_TRANSVERSAL = frozenset({
    "requisiciones_pendientes", "requisicion_consulta",
    "productos", "producto_detail",
    "entregas_internas", "entrega_interna_detalle",
    "historial_movimientos",
})


def usuario_tiene_funcion_operativa_almacen(usuario):
    """Reconoce roles de Almacén y facultades operativas efectivas explícitas."""
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return False
    if usuario.is_superuser:
        return True
    perfil = obtener_perfil_usuario(usuario)
    if not perfil or not perfil.activo:
        return False
    modulo = ModuloSistema.objects.filter(clave="ALMACEN", activo=True).first()
    if not modulo:
        return False
    permiso_individual = obtener_permiso_individual(perfil, "ALMACEN")
    resumen_roles = resumen_permisos_roles(perfil, modulo)
    return any(
        (
            permiso_individual
            and getattr(permiso_individual, f"puede_{accion}", False)
        )
        or resumen_roles.get(f"puede_{accion}", False)
        for accion in ACCIONES_OPERATIVAS_ALMACEN
    )


def usuario_es_consulta_transversal_almacen(usuario):
    return bool(
        usuario_tiene_permiso(usuario, "ALMACEN", "ver")
        and not usuario_tiene_funcion_operativa_almacen(usuario)
    )


def ruta_almacen_permitida_para_consulta(nombre_ruta):
    return nombre_ruta in RUTAS_CONSULTA_TRANSVERSAL
