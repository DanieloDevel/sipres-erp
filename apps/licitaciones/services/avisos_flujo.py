# Avisos del flujo financiero y logístico de Licitaciones.
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from apps.sistema.models import NotificacionSistema
from .permisos import exigir_direccion, exigir_permiso


def aviso(a, evento, area, permiso, titulo, mensaje, clave='1'):
    e=a.fallo.expediente
    if e.estado!='EN_CUMPLIMIENTO': return
    usuarios=get_user_model().objects.filter(is_active=True)
    if area=='LICITACIONES':
        usuarios=usuarios.filter(pk__in=[a.solicitado_por_id,e.responsable_id])
        ruta=reverse('licitaciones:adquisicion_detalle',kwargs={'uuid':e.uuid,'pk':a.pk})
    elif area=='ALMACEN':
        ruta=reverse('almacen:paqueteria_licitacion',kwargs={'pk':a.pk})
    else:
        ruta=reverse('direccion:adquisicion_licitacion_detalle',kwargs={'pk':a.pk})
    for u in usuarios.iterator():
        try:
            if area=='DIRECCION': exigir_direccion(u)
            exigir_permiso(u,permiso,area)
        except PermissionDenied: continue
        NotificacionSistema.objects.get_or_create(modulo_destino='GENERAL' if area=='LICITACIONES' else area,
            referencia_id=a.pk,referencia_modelo=f'LIC_FL_{evento}_{clave}_{u.pk}',defaults=dict(
            usuario_destino=u,titulo=titulo,mensaje=f'{e.folio} · {a.proveedor_nombre}: {mensaje}',
            modulo_origen='LICITACIONES',tipo='ALERTA',url_destino=ruta+'?embed=1',
            tab_id=f'lic-fl-{area.lower()}-{a.pk}',tab_title='Licitaciones · '+e.folio,tab_icon='bi-box-seam'))


def pago_pendiente(a):
    if a.estado in ('PAGO_AUTORIZADO','PAGO_PARCIAL'):
        aviso(a,'PAGO','DIRECCION','registrar_pago','Transferencia de licitación pendiente','Registra el pago externo cuando se haya efectuado.',str(a.version))


def cerrar_pagos(a):
    NotificacionSistema.objects.filter(referencia_id=a.pk,referencia_modelo__startswith='LIC_FL_PAGO_',activo=True).update(activo=False)



def evento_logistico(a,accion,r):
    if accion=='recibir':
        aviso(a,'RECIBIDO','LICITACIONES','ver','Material recibido','Ya hay material en resguardo. Revisa y solicita su liberación.',str(r.pk))
    elif accion=='solicitar':
        aviso(a,'LIBERAR','ALMACEN','entregar_material','Liberación de material solicitada','Licitaciones solicitó la entrega de material en resguardo.',str(r.pk))
    elif accion=='entregar':
        aviso(a,'LIBERADO','LICITACIONES','ver','Material liberado','Almacén registró la entrega física. Continúa con el cumplimiento contractual.',str(r.pk))


def recuperar_flujo():
    from ..models import AdquisicionLicitacion
    from .logistica import filas
    for a in AdquisicionLicitacion.objects.filter(fallo__expediente__estado='EN_CUMPLIMIENTO',estado__in=['PAGO_AUTORIZADO','PAGO_PARCIAL','PAGO_REPORTADO','SIN_PAGO']).select_related('fallo__expediente'):
        pago_pendiente(a)
        l=getattr(a,'logistica',None)
        if l and any(x['pendiente']>0 for x in filas(l)): aviso_llegada(a)


# LIC-UX-LIC-13: el origen siempre es Licitaciones, no Compras.
def datos_llegada(log):
    from .logistica import filas
    pendientes=[x for x in filas(log) if x['pendiente']>0]
    if not pendientes:
        return None
    detalle='; '.join(f"{x['descripcion']} · {x['pendiente']:f} {x['unidad']}" for x in pendientes)
    fecha=log.entrega_estimada.strftime('%d/%m/%Y') if log.entrega_estimada else 'por confirmar'
    return f'Origen: Licitaciones. Material pendiente: {detalle}. Llegada estimada: {fecha}. Transportista: {log.transportista or "por confirmar"}. Guía: {log.guia or "por confirmar"}. Consulta Almacén → Paquetería → Para licitación.'


def aviso_llegada(a):
    from ..models import LogisticaLicitacion
    log=LogisticaLicitacion.objects.filter(adquisicion=a).first()
    texto=datos_llegada(log) if log else None
    if texto:
        aviso(a,'LLEGADA','ALMACEN','preparar_material','Licitaciones · Material esperado',texto)
        # Actualiza la descripción de avisos previos sin cambiar su lectura.
        NotificacionSistema.objects.filter(modulo_destino='ALMACEN',referencia_id=a.pk,referencia_modelo__startswith='LIC_FL_LLEGADA_').update(modulo_origen='LICITACIONES',titulo='Licitaciones · Material esperado',mensaje=f'{a.fallo.expediente.folio} · {a.proveedor_nombre}: {texto}',tab_title='Licitaciones · '+a.fallo.expediente.folio)
        NotificacionSistema.objects.filter(modulo_destino='ALMACEN',referencia_id=a.pk,referencia_modelo__startswith='LIC_FL_DESPACHO_',activo=True).update(modulo_origen='LICITACIONES',mensaje=f'{a.fallo.expediente.folio} · {a.proveedor_nombre}: {texto}')
        aviso(a,'SEGUIMIENTO','LICITACIONES','editar','Licitaciones · Seguimiento habilitado','Confirma el envío y la fecha estimada con el proveedor desde el expediente.')
    else:
        cerrar_llegada(a)


def cerrar_llegada(a):
    for prefijo in ('LIC_FL_LLEGADA_','LIC_FL_DESPACHO_'):
        NotificacionSistema.objects.filter(modulo_destino='ALMACEN',modulo_origen='LICITACIONES',referencia_id=a.pk,referencia_modelo__startswith=prefijo,activo=True).update(activo=False)


def aviso_despacho(log):
    a=log.adquisicion
    texto=datos_llegada(log)
    if not texto:
        cerrar_llegada(a)
        return
    aviso_llegada(a)
    if texto:
        NotificacionSistema.objects.filter(modulo_destino='ALMACEN',modulo_origen='LICITACIONES',referencia_id=a.pk,referencia_modelo__startswith='LIC_FL_LLEGADA_',activo=True).update(activo=False)
        # Un aviso nuevo por cambio real de los datos de envío, no por cada visita.
        NotificacionSistema.objects.filter(modulo_destino='ALMACEN',modulo_origen='LICITACIONES',referencia_id=a.pk,referencia_modelo__startswith='LIC_FL_DESPACHO_',activo=True).exclude(referencia_modelo__startswith=f'LIC_FL_DESPACHO_{log.version}_').update(activo=False)
        aviso(a,'DESPACHO','ALMACEN','preparar_material','Licitaciones · Actualización de llegada',texto,str(log.version))


def recuperar_logistica_licitaciones():
    from django.db import transaction
    from ..models import AdquisicionLicitacion
    from .logistica import filas
    with transaction.atomic():
        for a in AdquisicionLicitacion.objects.filter(fallo__expediente__estado='EN_CUMPLIMIENTO',estado__in=['PAGO_PARCIAL','PAGO_REPORTADO','SIN_PAGO']).select_related('fallo__expediente','logistica'):
            l=getattr(a,'logistica',None)
            if l:
                aviso_llegada(a)
                if datos_llegada(l) and (l.estado_envio=='EN_TRANSITO' or l.entrega_estimada or l.guia or l.transportista):
                    # Reutiliza el aviso existente si ya se notificó un despacho.
                    if not NotificacionSistema.objects.filter(modulo_destino='ALMACEN',referencia_id=a.pk,referencia_modelo__startswith='LIC_FL_DESPACHO_').exists():
                        aviso_despacho(l)
