from collections import defaultdict
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.utils import timezone
from ..models import LogisticaLicitacion

ACTIVOS=('PAGO_PARCIAL','PAGO_REPORTADO','SIN_PAGO')

def activar(adquisicion, actor):
    # El pago y el preaviso se confirman en la misma transacción de pagos.py.
    if adquisicion.estado in ACTIVOS:
        _, creada = LogisticaLicitacion.objects.get_or_create(adquisicion=adquisicion,defaults={'activada_en':timezone.now(),'activada_por':actor})
        if creada:
            from .avisos_flujo import aviso_llegada  # LIC-UX-LIC-13
            aviso_llegada(adquisicion)

def filas(log):
    recibidas=defaultdict(Decimal); entregadas=defaultdict(Decimal)
    for r in log.recepciones.all():
        for k,v in r.cantidades.items():
            recibidas[str(k)]+=Decimal(v)
            if r.entregado_en: entregadas[str(k)]+=Decimal(v)
    return [dict(p,clave=str(p['id']),esperada=Decimal(p['cantidad']),recibida=recibidas[str(p['id'])],entregada=entregadas[str(p['id'])],pendiente=Decimal(0) if str(p['id']) in log.no_fisicas else Decimal(p['cantidad'])-recibidas[str(p['id'])],no_fisica=log.no_fisicas.get(str(p['id']),'')) for p in log.adquisicion.partidas]

def resumen(log):
    datos=filas(log)
    if datos and all(x['no_fisica'] for x in datos): return 'Sin recepción física requerida'
    if any(x['pendiente']>0 for x in datos):
        return 'Recepción parcial' if any(x['recibida']>0 for x in datos) else log.get_estado_envio_display()
    if any(x['recibida']>x['entregada'] for x in datos): return 'En resguardo'
    return 'Entregada a Licitaciones'

def registrar_evento(log, actor, accion, datos):
    log.historial=[*log.historial,{'fecha':timezone.now().isoformat(),'usuario_id':actor.pk,'usuario':actor.get_username(),'accion':accion,'datos':datos}]
    log.version+=1
    log.save()
