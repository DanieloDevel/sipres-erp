from django import template

from apps.sistema.services.permisos_service import usuario_puede_ver_modulo

register = template.Library()


@register.filter(name='puede_ver_modulo')
def puede_ver_modulo(user, clave_modulo):
    return usuario_puede_ver_modulo(user, clave_modulo)