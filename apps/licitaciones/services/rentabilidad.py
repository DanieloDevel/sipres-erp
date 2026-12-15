"""LIC-UX-LIC-32: conciliación interna, sin alterar fuentes fiscales ni pagos."""
from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP, localcontext

CERO = D(0)
AUTORIZADAS = {'PAGO_AUTORIZADO', 'PAGO_PARCIAL', 'PAGO_REPORTADO', 'SIN_PAGO'}
ADJUDICADAS = {'ADJUDICADA', 'PARCIAL'}


def money(n):
    return n.quantize(D('0.01'), rounding=ROUND_HALF_UP)


def calcular(e):
    with localcontext() as ctx:
        ctx.prec = 60
        return _calcular(e)


def _calcular(e):
    f = e.fallo_oficial
    moneda = f.moneda
    def bucket():
        return dict(estimado=CERO, borrador=CERO, autorizado_neto=CERO,
                    autorizado_total=CERO, pagado=CERO, saldo_proveedor=CERO,
                    adjudicado_neto=CERO, adjudicado=CERO, facturado=CERO,
                    cobrado=CERO, sin_facturar=CERO, saldo_cliente=None,
                    diferencia_costos=None, margen_estimado=None, margen_compra=None, margen_pct=None,
                    flujo=CERO)
    b = defaultdict(bucket)
    b[moneda].update(adjudicado_neto=f.subtotal, adjudicado=f.total, sin_facturar=f.total)
    errores = []
    # Igual criterio que el generador de adquisiciones: cantidad adjudicada y
    # envío y otros costos completos por cotización utilizada, una sola vez.
    esperadas = {}
    grupos = set()
    estimado_valido = True
    try:
        originales = {str(r['id']): r for r in f.presentacion.revision.economia.snapshot['filas']}
        for p in f.partidas:
            if p['resultado'] not in ADJUDICADAS:
                continue
            k = str(p['id']); q = D(p['cantidad_adjudicada']); r = originales[k]
            if k in esperadas or not 0 < q <= D(r['cantidad']):
                raise ValueError
            esperadas[k] = q
            m = r['moneda']; cot = r['cotizacion']
            if not m or not cot:
                raise ValueError
            b[m]['estimado'] += money(q * D(r['precio']))
            if cot not in grupos:
                grupos.add(cot)
                b[m]['estimado'] += D(r['envio']) + D(r['otros'])
        if not esperadas:
            raise ValueError
    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
        estimado_valido = False
        errores.append('No se pudo reconstruir íntegramente el costo histórico adjudicado.')
        for v in b.values():
            v['estimado'] = None
    cubierta = defaultdict(lambda: CERO)
    proveedores = []
    conciliable = True
    for a in f.adquisiciones.all():
        v = b[a.moneda]
        pagado = sum((m.importe or CERO for m in a.movimientos_pago.all() if m.accion == 'REPORTAR'), CERO)
        autorizada = a.estado in AUTORIZADAS and a.total is not None and a.impuesto is not None
        saldo = None
        if autorizada:
            v['autorizado_neto'] += a.subtotal
            v['autorizado_total'] += a.total
            saldo = a.total - pagado
            v['saldo_proveedor'] += saldo
            if saldo < 0 or a.subtotal + a.impuesto != a.total:
                conciliable = False
                errores.append('Inconsistencia de importes en adquisición '+str(a.pk)+'.')
            try:
                for r in a.partidas:
                    q = D(r['cantidad'])
                    if q <= 0: raise ValueError
                    cubierta[str(r['id'])] += q
            except (KeyError, TypeError, ValueError, ArithmeticError):
                conciliable = False
        else:
            v['borrador'] += a.subtotal
            if pagado:
                conciliable = False
                errores.append('Hay pagos sin adquisición autorizada: '+str(a.pk)+'.')
        v['pagado'] += pagado
        proveedores.append(dict(folio=e.folio, proveedor=a.proveedor_nombre, moneda=a.moneda,
            estado=a.get_estado_display(), subtotal=a.subtotal, total=a.total,
            pagado=pagado, saldo=saldo))
    completa = bool(estimado_valido and conciliable and esperadas and dict(cubierta) == esperadas
                    and proveedores and all(p['saldo'] is not None for p in proveedores))
    if not completa:
        errores.append('La cobertura de adquisiciones autorizadas todavía no concilia con todas las cantidades adjudicadas.')
    s = getattr(e, 'solicitud_facturacion', None)
    factura = getattr(s, 'factura', None) if s else None
    if factura:
        # RC4-F registra CFDI en MXN exclusivamente; no inferir otro tipo de cambio.
        v = b['MXN']
        v['facturado'] = factura.total
        v['cobrado'] = sum((c.importe for c in factura.cobros.all()), CERO)
        v['saldo_cliente'] = factura.total - v['cobrado']
        if moneda == 'MXN':
            v['sin_facturar'] = f.total - factura.total
        if moneda != 'MXN' or factura.total != f.total or v['saldo_cliente'] < 0:
            errores.append('Los importes de facturación requieren conciliación con el fallo.')
    for m,v in b.items():
        if not estimado_valido: v['estimado'] = None
        if completa and estimado_valido:
            v['diferencia_costos'] = v['autorizado_neto'] - v['estimado']
        v['flujo'] = v['cobrado'] - v['pagado']
    if estimado_valido and len(b) == 1:
        b[moneda]['margen_estimado'] = b[moneda]['adjudicado_neto'] - b[moneda]['estimado']
    if completa and len(b) == 1:
        v = b[moneda]
        v['margen_compra'] = v['adjudicado_neto'] - v['autorizado_neto']
        if v['adjudicado_neto']:
            v['margen_pct'] = money(100*v['margen_compra']/v['adjudicado_neto'])
    elif len(b) > 1:
        errores.append('Hay varias monedas. No se calcula margen global sin tipos de cambio reales confirmados.')
    return dict(expediente=e, filas=[dict(moneda=m, **v) for m,v in sorted(b.items())], proveedores=proveedores,
                completa=completa, errores=errores)
