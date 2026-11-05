from django import template

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.permisos_service import usuario_puede_ver_logs_operativos
from apps.almacen.services.acceso_submodulos import usuario_tiene_funcion_operativa_almacen


register = template.Library()


@register.simple_tag
def tiene_permiso(usuario, modulo, accion="ver"):
    """Expone en plantillas la misma resolución usada por los decoradores."""

    return usuario_tiene_permiso(usuario, modulo, accion)


@register.filter
def puede_ver_logs_operativos(usuario):
    return usuario_puede_ver_logs_operativos(usuario)


@register.simple_tag
def acceso_operativo_almacen(usuario):
    """Usa exactamente la política backend al construir navegación y acciones."""
    return usuario_tiene_funcion_operativa_almacen(usuario)


@register.filter
def puede_asignar_site_surveys(usuario):
    """Misma política que el endpoint; nunca depende solo del menú."""
    from apps.ventas.services.bandeja_cotizador import puede_gestionar_site_surveys
    return puede_gestionar_site_surveys(usuario)
