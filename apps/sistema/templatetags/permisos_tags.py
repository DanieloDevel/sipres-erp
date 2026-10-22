from django import template

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.permisos_service import usuario_puede_ver_logs_operativos


register = template.Library()


@register.simple_tag
def tiene_permiso(usuario, modulo, accion="ver"):
    """Expone en plantillas la misma resolución usada por los decoradores."""

    return usuario_tiene_permiso(usuario, modulo, accion)


@register.filter
def puede_ver_logs_operativos(usuario):
    return usuario_puede_ver_logs_operativos(usuario)
