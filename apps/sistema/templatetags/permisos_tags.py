from django import template

from apps.sistema.services.permisos_service import usuario_tiene_permiso


register = template.Library()


@register.simple_tag
def tiene_permiso(usuario, modulo, accion="ver"):
    """Expone en plantillas la misma resolución usada por los decoradores."""

    return usuario_tiene_permiso(usuario, modulo, accion)
