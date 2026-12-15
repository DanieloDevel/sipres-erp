"""Conciliación de fuentes existentes; cierre explícito, sin alterar el fallo."""
from decimal import Decimal as D
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from ..models import CierreLicitacion, ExpedienteLicitacion
from ..views_cumplimiento import partidas
from .facturacion import resumen
from .logistica import filas as filas_logistica
from .pagos import importes
from .permisos import exigir_permiso
from .integridad_cierre import controles

ADJUDICADAS = {'ADJUDICADA_TOTAL', 'ADJUDICADA_PARCIAL'}
TERMINALES = {'CERRADA', 'CANCELADA', 'NO_PARTICIPA'}


def tiene_evidencia(obj):
    return bool(obj and (getattr(obj, 'archivo', None) or getattr(obj, 'documento_id', None)) and obj.sha256)


def evaluar(e):
    fallo = getattr(e, 'fallo_oficial', None)
    contrato = getattr(e, 'contrato_licitacion', None)
    solicitud = getattr(e, 'solicitud_facturacion', None)
    fiscal = resumen(solicitud)
    factura = fiscal['factura']
    adjudicada = bool(fallo and fallo.resultado in ADJUDICADAS)
    filas = partidas(fallo, contrato) if adjudicada else []
    obligaciones = list(contrato.obligaciones.all()) if contrato else []
    entregas = list(contrato.entregas.all()) if contrato else []
    checks = []
    def check(nombre, ok, detalle):
        checks.append(dict(nombre=nombre, ok=bool(ok), detalle=detalle))
    completas = sum(r['pendiente'] == 0 and r['entregada'] <= r['liberada'] for r in filas)
    check('Fallo adjudicado', adjudicada and tiene_evidencia(fallo), 'Fallo oficial con evidencia registrada.')
    check('Contrato firmado', tiene_evidencia(contrato), 'Contrato principal y evidencia de firma.')
    check('Entregas contractuales', bool(filas and completas == len(filas) and entregas and all(tiene_evidencia(x) for x in entregas)), f'{completas} de {len(filas)} partidas completamente entregadas y respaldadas.')
    cumplidas = sum(bool(o.cumplida_en and tiene_evidencia(o)) for o in obligaciones)
    # LIC-UX-LIC-29: una lista vacía no equivale a una revisión explícita.
    revisadas = bool(contrato and contrato.obligaciones_revisadas_en and contrato.obligaciones_revisadas_por_id)
    check('Obligaciones registradas', bool(contrato and (revisadas or e.estado=='CERRADA') and cumplidas == len(obligaciones)), (f'{cumplidas} de {len(obligaciones)} obligaciones registradas con evidencia. Revisión contractual confirmada.' if revisadas else ('Cierre histórico: anterior a la confirmación explícita de obligaciones.' if e.estado=='CERRADA' else 'Falta confirmar las obligaciones aplicables en Cumplimiento contractual, incluso si no existen obligaciones adicionales.')))
    compras = []
    for a in fallo.adquisiciones.all() if adjudicada else []:
        pagado, pendiente = importes(a)
        pagada = a.estado in ('PAGO_REPORTADO', 'SIN_PAGO') and a.total is not None and pagado == a.total
        log = getattr(a, 'logistica', None)
        lf = filas_logistica(log) if log else []
        liberada = bool(lf and all(r['no_fisica'] or (r['esperada'] == r['recibida'] == r['entregada']) for r in lf))
        compras.append(dict(id=a.pk, proveedor=a.proveedor_nombre, moneda=a.moneda, estado=a.get_estado_display(), total=str(a.total) if a.total is not None else '', pagado=str(pagado), pendiente=str(pendiente), pagada=pagada, liberada=liberada))
    check('Pagos a proveedores', bool(compras) and all(a['pagada'] for a in compras), f'{sum(a["pagada"] for a in compras)} de {len(compras)} adquisiciones registradas conciliadas.')
    check('Logística y resguardo', bool(compras) and all(a['liberada'] for a in compras), f'{sum(a["liberada"] for a in compras)} de {len(compras)} adquisiciones sin material pendiente o en resguardo.')
    check('Factura registrada', bool(factura and adjudicada and solicitud.prefactura_id and solicitud.contrato_id == getattr(contrato, 'pk', None) and solicitud.total == factura.total == fallo.total and tiene_evidencia(factura)), 'CFDI externo registrado y conciliado con el total adjudicado.')
    check('Cobranza liquidada', bool(factura and fiscal['saldo'] == 0 and all(tiene_evidencia(c) for c in factura.cobros.all())), 'Saldo del CFDI: '+str(fiscal['saldo']) if factura else 'No existe CFDI registrado.')
    check('Complementos de pago', bool(factura and fiscal['complementos_pendientes'] == 0 and all(tiene_evidencia(c) for c in factura.complementos.all())), f'{fiscal["complementos_pendientes"]} complementos pendientes según RC4-F.')
    if adjudicada and e.estado == 'EN_CUMPLIMIENTO':
        checks.extend(controles(e, fallo, contrato, solicitud, factura))
    return dict(adjudicada=adjudicada, fallo=fallo, contrato=contrato, solicitud=solicitud, fiscal=fiscal, filas=filas, obligaciones=obligaciones, entregas=entregas, compras=compras, checks=checks, completas=completas, cumplidas=cumplidas, listo=adjudicada and all(c['ok'] for c in checks))


@transaction.atomic
def cerrar(*, actor, expediente_id, version, observaciones):
    actor = exigir_permiso(actor, 'autorizar')
    e = ExpedienteLicitacion.objects.select_for_update().get(pk=expediente_id)
    if e.estado != 'EN_CUMPLIMIENTO' or e.version != version or CierreLicitacion.objects.filter(expediente=e).exists():
        raise ValidationError('El expediente cambió o ya está cerrado. Recarga la página.')
    if not observaciones.strip():
        raise ValidationError('Registra las observaciones finales del cierre.')
    d = evaluar(e)
    if not d['listo']:
        raise ValidationError([c['nombre']+': '+c['detalle'] for c in d['checks'] if not c['ok']])
    f = d['fiscal']; fallo = d['fallo']
    snapshot = dict(folio=e.folio, empresa=str(e.empresa), dependencia=str(e.dependencia), fallo_id=fallo.pk, resultado=fallo.resultado, moneda=fallo.moneda, adjudicado=str(fallo.total), facturado=str(f['facturado']), cobrado=str(f['cobrado']), saldo=str(f['saldo']), contrato_id=d['contrato'].pk, contrato=d['contrato'].numero, uuid_cfdi=str(f['factura'].uuid_cfdi), checks=d['checks'], compras=d['compras'], partidas=[dict(id=r['clave'], descripcion=r['descripcion'], unidad=r['unidad'], adjudicada=str(r['adjudicada']), liberada=str(r['liberada']), entregada=str(r['entregada'])) for r in d['filas']], entregas=[x.pk for x in d['entregas']], obligaciones=[x.pk for x in d['obligaciones']], cobros=list(f['factura'].cobros.values_list('pk', flat=True)), complementos=list(f['factura'].complementos.values_list('pk', flat=True)))
    CierreLicitacion.objects.create(expediente=e, registrado_por=actor, version_expediente=e.version, observaciones=observaciones, snapshot=snapshot)
    e.estado = 'CERRADA'; e.version += 1; e.actualizado_por = actor
    e.save(update_fields=['estado','version','actualizado_por','actualizado_en'])
    return e
