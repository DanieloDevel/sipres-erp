"""Avisos individuales de autorización de compra de licitaciones."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.urls import reverse
from apps.sistema.models import NotificacionSistema
from ..models import AdquisicionLicitacion, ExpedienteLicitacion
from .permisos import exigir_direccion

PREFIJO = 'LIC_ADQ_AUT_'

def cerrar_avisos(a):
    NotificacionSistema.objects.filter(modulo_destino='DIRECCION',
        referencia_id=a.pk, referencia_modelo__startswith=PREFIJO, activo=True).update(activo=False)

def notificar_solicitud(a):
    if a.estado != 'PENDIENTE_PAGO' or a.fallo.expediente.estado != 'EN_CUMPLIMIENTO':
        return 0
    e = a.fallo.expediente
    url = reverse('direccion:adquisicion_licitacion_detalle', kwargs={'pk': a.pk}) + '?embed=1'
    n = 0
    for u in get_user_model().objects.filter(is_active=True).exclude(pk=a.solicitado_por_id).iterator():
        try:
            exigir_direccion(u)
        except PermissionDenied:
            continue
        _, creada = NotificacionSistema.objects.get_or_create(
            modulo_destino='DIRECCION', referencia_id=a.pk,
            referencia_modelo=f'{PREFIJO}{a.version}_{u.pk}',
            defaults=dict(usuario_destino=u, titulo='Pago de licitación pendiente de autorización',
                mensaje=f'{e.folio}: revisa la adquisición de {a.proveedor_nombre} por {a.total:,.2f} {a.moneda}.' if a.total is not None else f'{e.folio}: revisa la adquisición de {a.proveedor_nombre}.',
                modulo_origen='LICITACIONES', tipo='ALERTA', url_destino=url,
                tab_id=f'lic-adq-dir-{a.pk}', tab_title='Autorizar pago · '+e.folio, tab_icon='bi-cash-stack'))
        n += int(creada)
    return n

def recuperar_pendientes():
    """Recupera los avisos omitidos antes del parche sin reenviar solicitudes."""
    n = 0
    ids = list(AdquisicionLicitacion.objects.filter(estado='PENDIENTE_PAGO',
        solicitado_en__isnull=False, fallo__expediente__estado='EN_CUMPLIMIENTO').values_list('pk','fallo__expediente_id'))
    for pk, expediente_id in ids:
        with transaction.atomic():
            ExpedienteLicitacion.objects.select_for_update().get(pk=expediente_id)
            a = AdquisicionLicitacion.objects.select_for_update().get(pk=pk)
            n += notificar_solicitud(a)
    return n
