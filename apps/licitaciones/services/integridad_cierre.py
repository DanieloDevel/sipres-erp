"""UX-34: controles de consistencia del expediente antes de su cierre interno.
No modifica registros ni sustituye la revisión fiscal o contractual humana.
"""
from collections import defaultdict
from decimal import Decimal as D, InvalidOperation, ROUND_HALF_UP, localcontext


def decimal(v):
    n=D(str(v))
    if not n.is_finite(): raise ValueError('Importe no finito')
    return n


def cantidades(rows, campo):
    resultado=defaultdict(D)
    for r in rows:
        n=decimal(r[campo]); k=str(r['id'])
        if n<0 or not k: raise ValueError('Cantidad inválida')
        if n: resultado[k]+=n
    return dict(resultado)


def suma_cantidades(registros):
    resultado=defaultdict(D)
    for registro in registros:
        for k,v in registro.cantidades.items():
            n=decimal(v)
            if n<0: raise ValueError('Cantidad negativa')
            if n: resultado[str(k)]+=n
    return dict(resultado)


def evidencia_de(obj, expediente_id):
    if obj is None: return False
    h=getattr(obj,'sha256','') or ''
    if len(h)!=64 or any(c not in '0123456789abcdefABCDEF' for c in h): return False
    doc=getattr(obj,'documento',None)
    if doc:
        return bool(doc.archivo and doc.sha256==h and doc.requisito.expediente_id==expediente_id)
    return bool(getattr(obj,'archivo',None))


def control(nombre, ruta, funcion, correcto):
    try:
        errores=funcion()
    except (ValueError, TypeError, KeyError, InvalidOperation, AttributeError, OverflowError):
        errores=['Los registros contienen valores o relaciones incompatibles. Requieren revisión por el responsable.']
    return dict(nombre=nombre, ruta=ruta, ok=not errores, detalle='; '.join(errores) if errores else correcto)


def adjudicacion(e, fallo):
    errores=[]
    if fallo is None: return ['Registra el fallo oficial.']
    p=fallo.presentacion
    if p.expediente_id!=e.pk or p.revision.expediente_id!=e.pk or not evidencia_de(p,e.pk) or not evidencia_de(fallo,e.pk):
        errores.append('La presentación, revisión o evidencia del fallo no concilia con el expediente.')
    if fallo.fecha<p.fecha: errores.append('El fallo es anterior a la presentación.')
    filas=fallo.partidas
    if len({str(x['id']) for x in filas})!=len(filas): errores.append('El fallo contiene partidas repetidas.')
    for x in filas:
        q=decimal(x['cantidad_adjudicada']); of=decimal(x['cantidad_ofertada'])
        sub=decimal(x['subtotal']); iva=decimal(x['impuesto']); tot=decimal(x['total'])
        if q<0 or q>of or min(sub,iva,tot)<0 or sub+iva!=tot or (q==0 and tot!=0):
            errores.append('Importes o cantidades incompatibles en partida '+str(x['numero']))
    if tuple(sum((decimal(x[k]) for x in filas),D(0)) for k in ('subtotal','impuesto','total'))!=(fallo.subtotal,fallo.impuesto,fallo.total):
        errores.append('Los totales del fallo no coinciden con sus partidas.')
    return errores


def abastecimiento(e, fallo, compras):
    if not compras: return ['Genera las adquisiciones desde el fallo.']
    errores=[]; esperado=cantidades(fallo.partidas,'cantidad_adjudicada')
    adquirido=cantidades([p for a in compras for p in a.partidas],'cantidad')
    for k in sorted(esperado.keys()|adquirido.keys()):
        if esperado.get(k,D(0))!=adquirido.get(k,D(0)):
            numero=next((str(x['numero']) for x in fallo.partidas if str(x['id'])==k),k)
            errores.append(f'Partida {numero}: adjudicada {esperado.get(k,0):f}, en compras {adquirido.get(k,0):f}.')
    for a in compras:
        if len({str(x['id']) for x in a.partidas})!=len(a.partidas): errores.append(f'{a.proveedor_nombre}: partidas repetidas.')
        if a.cotizacion.expediente_id!=e.pk: errores.append(f'{a.proveedor_nombre}: cotización de otro expediente.')
    return errores


def pagos(e, compras):
    errores=[]
    if not compras: return ['No existen adquisiciones.']
    for a in compras:
        if a.estado not in ('PAGO_REPORTADO','SIN_PAGO'):
            errores.append(f'{a.proveedor_nombre}: falta concluir la autorización o pago.'); continue
        v=a.evidencia
        if not v or v.requisito.expediente_id!=e.pk or not v.archivo or not v.sha256:
            errores.append(f'{a.proveedor_nombre}: falta evidencia de cotización válida.')
        with localcontext() as ctx:
            ctx.prec=60
            sub=sum(((decimal(p['cantidad'])*decimal(p['precio'])).quantize(D('0.01'),rounding=ROUND_HALF_UP) for p in a.partidas),D(0))+a.envio+a.otros_costos
        if a.impuesto is None or a.total is None or a.impuesto<0 or sub!=a.subtotal or sub+a.impuesto!=a.total:
            errores.append(f'{a.proveedor_nombre}: costo e impuestos no concilian.');continue
        aut=a.movimientos_pago.filter(accion='AUTORIZAR').first()
        if not aut or aut.snapshot.get('moneda')!=a.moneda or decimal(aut.snapshot['total'])!=a.total:
            errores.append(f'{a.proveedor_nombre}: no coincide la autorización del importe.');continue
        movimientos=list(a.movimientos_pago.filter(accion='REPORTAR'))
        if any(m.importe is None or m.importe<=0 or not m.comprobante or not m.fecha_pago or not m.referencia.strip() or m.snapshot.get('autorizacion_id')!=aut.pk for m in movimientos):
            errores.append(f'{a.proveedor_nombre}: transferencia sin respaldo o autorización correspondiente.')
        elif sum((m.importe for m in movimientos),D(0))!=a.total:
            errores.append(f'{a.proveedor_nombre}: las transferencias no concilian con el total.')
    return errores


def entregas(e, fallo, contrato, compras):
    if not contrato: return ['Registra el contrato firmado.']
    errores=[]; esperado=cantidades(fallo.partidas,'cantidad_adjudicada')
    if not evidencia_de(contrato,e.pk): errores.append('El contrato no tiene evidencia válida del expediente.')
    oficiales=list(contrato.entregas.all())
    if suma_cantidades(oficiales)!=esperado: errores.append('Las cantidades entregadas no coinciden exactamente con el fallo.')
    if any(not evidencia_de(x,e.pk) for x in oficiales): errores.append('Hay entregas sin evidencia válida.')
    if any(not evidencia_de(x,e.pk) for x in contrato.obligaciones.filter(cumplida_en__isnull=False)):
        errores.append('Hay obligaciones marcadas como cumplidas sin evidencia válida.')
    for a in compras:
        log=getattr(a,'logistica',None)
        if not log: errores.append(f'{a.proveedor_nombre}: falta seguimiento logístico.');continue
        req=cantidades(a.partidas,'cantidad'); recepciones=list(log.recepciones.all())
        fisicas={k:v for k,v in req.items() if k not in log.no_fisicas}
        if not set(log.no_fisicas)<=set(req): errores.append(f'{a.proveedor_nombre}: clasificación de servicios inconsistente.')
        if suma_cantidades(recepciones)!=fisicas or suma_cantidades(x for x in recepciones if x.entregado_en)!=fisicas:
            errores.append(f'{a.proveedor_nombre}: la recepción o liberación física no concilia con la compra.')
    return errores


def fiscal(e, fallo, contrato, s, f):
    if not s or not s.prefactura_id or not f: return ['Completa la prefactura y registra el CFDI externo.']
    errores=[]; pf=s.prefactura
    if s.expediente_id!=e.pk or s.contrato_id!=getattr(contrato,'pk',None) or pf.expediente.origen!='LICITACION' or pf.emisor.empresa_id!=e.empresa_id or pf.receptor_version.dependencia_id!=e.dependencia_id or pf.receptor_snapshot.get('rfc')!=s.rfc_receptor:
        errores.append('El origen, contrato, emisor o receptor fiscal no coincide con el expediente.')
    if (s.subtotal,s.impuesto,s.total)!=(fallo.subtotal,fallo.impuesto,fallo.total) or (pf.subtotal,pf.total_impuestos_trasladados,pf.total)!=(s.subtotal,s.impuesto,s.total) or f.total!=s.total or pf.moneda!=fallo.moneda:
        errores.append('Los importes fiscales no coinciden con el fallo.')
    if not pf.lista_revision or pf.version_contenido!=f.version_prefactura or not evidencia_de(f,e.pk): errores.append('La versión fiscal o evidencia del CFDI no coincide.')
    if cantidades(s.partidas,'cantidad')!=cantidades(fallo.partidas,'cantidad_adjudicada'):
        errores.append('Las partidas de la solicitud fiscal no coinciden con el fallo.')
    cobros=list(f.cobros.order_by('fecha','pk')); reps=list(f.complementos.all())
    if sum((c.importe for c in cobros),D(0))!=f.total or any(c.importe<=0 or not evidencia_de(c,e.pk) or c.fecha<f.fecha for c in cobros): errores.append('Los cobros o sus evidencias no concilian.')
    metodo=pf.condiciones_pago.get('metodo_pago'); por_cobro={x.cobro_id:x for x in reps}
    if metodo=='PPD':
        if set(por_cobro)!={c.pk for c in cobros} or any(c.pk not in por_cobro or por_cobro[c.pk].parcialidad!=i for i,c in enumerate(cobros,1)):
            errores.append('Faltan complementos PPD o sus parcialidades no coinciden.')
    elif metodo=='PUE':
        if len(cobros)!=1 or reps: errores.append('El CFDI PUE requiere un cobro íntegro y no complementos PPD.')
    else: errores.append('Método de pago fiscal no reconocido.')
    if any(x.factura_id!=f.pk or x.cobro.factura_id!=f.pk or not evidencia_de(x,e.pk) or x.fecha<x.cobro.fecha for x in reps): errores.append('Hay complementos sin evidencia o con cobro incompatible.')
    # Un XML de pagos puede amparar varias parcialidades o documentos relacionados.
    # No se exige un UUID distinto por cobro; sí se distingue ingreso de pago.
    from ..models import FacturaExternaLicitacion, ComplementoCobroLicitacion
    if FacturaExternaLicitacion.objects.filter(uuid_cfdi__in=[x.uuid_cfdi for x in reps]).exists() or ComplementoCobroLicitacion.objects.filter(uuid_cfdi=f.uuid_cfdi).exists():
        errores.append('Un mismo UUID se registró como CFDI de ingreso y de pago.')
    return errores


def controles(e, fallo, contrato, solicitud, factura):
    compras=list(fallo.adquisiciones.all())
    return [
        control('Integridad del fallo','expediente_seguimiento',lambda:adjudicacion(e,fallo),'Partidas, importes y documentos oficiales conciliados.'),
        control('Cobertura de adquisiciones','expediente_adquisiciones',lambda:abastecimiento(e,fallo,compras),'Cantidades adquiridas coinciden con las adjudicadas.'),
        control('Integridad de pagos','expediente_adquisiciones',lambda:pagos(e,compras),'Autorizaciones, importes y comprobantes de transferencia conciliados.'),
        control('Integridad de entregas','expediente_cumplimiento',lambda:entregas(e,fallo,contrato,compras),'Recepciones, liberaciones, obligaciones y entregas conciliadas.'),
        control('Integridad fiscal','expediente_facturacion',lambda:fiscal(e,fallo,contrato,solicitud,factura),'Origen, versión fiscal, importes y cobros conciliados localmente.'),
    ]
