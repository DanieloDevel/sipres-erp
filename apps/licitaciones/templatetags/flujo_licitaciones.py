from django import template
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from ..services.flujo_operativo import orientar
register=template.Library()

@register.inclusion_tag('licitaciones/_flujo_operativo.html', takes_context=True)
def flujo_licitaciones(context,e):
    request=context.get('request')
    if not request or not getattr(e,'uuid',None) or not usuario_tiene_permiso(request.user,'LICITACIONES','ver'):
        return {}
    return {'flujo':orientar(e,request.user,request.resolver_match.url_name if request.resolver_match else '')}
