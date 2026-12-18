from django import template
from apps.finanzas.services.permisos_prefacturas import puede_crear_prefactura, puede_gestionar_datos_receptor
from apps.finanzas.services.emisores import puede_administrar_configuracion
from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
register = template.Library()
@register.simple_tag
def facturacion_accesos(user):
    return dict(crear=puede_crear_prefactura(user), receptor=puede_gestionar_datos_receptor(user), catalogos=puede_administrar_configuracion(user), licitaciones=acceso_finanzas_licitacion(user))
