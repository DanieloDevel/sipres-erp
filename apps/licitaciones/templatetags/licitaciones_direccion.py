from django import template
from django.core.exceptions import PermissionDenied
from apps.licitaciones.models import (AutorizacionParticipacionLicitacion as Autorizacion,
    RevisionFinalLicitacion, AdquisicionLicitacion, ExpedienteLicitacion)
from apps.licitaciones.services.permisos import exigir_permiso, exigir_direccion
from apps.licitaciones.services.transferencia_economica import estado_economico
from apps.sistema.services.permisos_service import usuario_tiene_permiso

register = template.Library()

@register.simple_tag
def licitaciones_resumen_direccion(usuario):
    try:
        exigir_permiso(usuario, 'autorizar', 'DIRECCION')
    except PermissionDenied:
        return {'visible': False, 'pendientes': 0}
    participacion = Autorizacion.objects.filter(estado=Autorizacion.Estado.PENDIENTE,
        expediente__estado='PENDIENTE_AUTORIZACION').count()
    revision = RevisionFinalLicitacion.objects.filter(estado='PENDIENTE', expediente__estado='EN_REVISION').count()
    pagos = economia = transferencias = 0
    autorizado = False
    try:
        exigir_direccion(usuario)
    except PermissionDenied:
        pass
    else:
        autorizado = True
        adquisiciones = AdquisicionLicitacion.objects.filter(solicitado_en__isnull=False,
            fallo__expediente__estado='EN_CUMPLIMIENTO')
        pagos = adquisiciones.filter(estado='PENDIENTE_PAGO').count()
        if usuario_tiene_permiso(usuario, 'DIRECCION', 'registrar_pago'):
            transferencias = adquisiciones.filter(estado__in=['PAGO_AUTORIZADO','PAGO_PARCIAL']).count()
        for e in ExpedienteLicitacion.objects.filter(estado='EN_PREPARACION',
                solicitudes_economicas__isnull=False).distinct():
            if estado_economico(e)['estado'] in ('PENDIENTE','EN_ELABORACION'):
                economia += 1
    return dict(visible=True, pagos_visible=autorizado, participacion=participacion,
        revision=revision, economia=economia, pagos=pagos, transferencias=transferencias,
        pendientes=participacion+revision+economia+pagos)


@register.simple_tag
def accesos_navegacion_direccion(usuario):
    from apps.direccion.navegacion_areas import accesos
    return accesos(usuario)


@register.simple_tag
def menu_sidebar_direccion(usuario):
    from apps.direccion.navegacion_areas import menu_direccion
    return menu_direccion(usuario)
