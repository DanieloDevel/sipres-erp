from collections import defaultdict
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP, localcontext
from hashlib import sha256
import json
from django.core.exceptions import ValidationError
from django.utils import timezone
from ..models.mercado import OfertaPartidaLicitacion

D = Decimal
CENT = D('0.01')


def money(v):
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def serial(v):
    if isinstance(v, Decimal): return str(v)
    if isinstance(v, dict): return {str(k): serial(x) for k,x in v.items()}
    if isinstance(v, (list, tuple)): return [serial(x) for x in v]
    return v


def mercado(expediente):
    filas, errores = [], []
    hoy = timezone.localdate()
    for p in expediente.partidas_mercado.prefetch_related('ofertas__cotizacion').order_by('pk'):
        seleccionadas = [o for o in p.ofertas.all() if o.seleccionada]
        fila = dict(id=p.pk, numero=p.numero, descripcion=p.descripcion, unidad=p.unidad, cantidad=p.cantidad)
        if len(seleccionadas) != 1:
            errores.append(f'Partida {p.numero}: selecciona exactamente una oferta.')
        else:
            o = seleccionadas[0]; c = o.cotizacion
            if c.expediente_id != expediente.pk or not c.activa:
                errores.append(f'Partida {p.numero}: cotización no disponible.')
            if c.vigencia_hasta and c.vigencia_hasta < hoy:
                errores.append(f'Partida {p.numero}: cotización vencida.')
            fila.update(oferta=o.pk, cotizacion=c.pk, proveedor=c.nombre_proveedor, referencia=c.referencia,
                        moneda=c.moneda, precio=o.precio_unitario, importe=money(p.cantidad*o.precio_unitario),
                        envio=c.envio, otros=c.otros_costos, vigencia=str(c.vigencia_hasta or ''),
                        activa=c.activa, condiciones=c.condiciones, entrega=c.entrega, evidencia=c.evidencia_id)
        filas.append(fila)
    if not filas: errores.append('Registra partidas en Investigación de mercado.')
    huella = sha256(json.dumps(serial(filas),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return filas, errores, huella


def distribuir(total, filas):
    # Repartir cada extra una sola vez: proporcional al importe, o por igual si todos valen cero.
    pesos=[r['importe'] for r in filas]; suma=sum(pesos,D(0))
    if not suma: pesos=[D(1)]*len(filas); suma=D(len(filas))
    crudos=[total*p/suma for p in pesos]
    valores=[x.quantize(CENT,rounding=ROUND_DOWN) for x in crudos]
    centavos=int((total-sum(valores,D(0)))/CENT)
    orden=sorted(range(len(filas)),key=lambda i:(-(crudos[i]-valores[i]),filas[i]['id']))
    for i in orden[:centavos]: valores[i]+=CENT
    return valores


def calcular(filas, parametros):
    with localcontext() as ctx:
        ctx.prec=60
        return _calcular(filas, parametros)


def _calcular(filas, parametros):
    grupos=defaultdict(list)
    for r in filas: grupos[r['cotizacion']].append(r)
    extras={}
    for grupo in grupos.values():
        for r,env,otro in zip(grupo,distribuir(grupo[0]['envio'],grupo),distribuir(grupo[0]['otros'],grupo)):
            extras[r['id']]=(env,otro)
    tasas={'MXN':D(1),'USD':D(parametros['usd'] or '0'),'EUR':D(parametros['eur'] or '0')}
    moneda=parametros['moneda']; salida=tasas[moneda]
    if salida<=0: raise ValidationError('Indica el tipo de cambio de la moneda de la propuesta.')
    resultado=[]
    for r in filas:
        tasa=tasas.get(r['moneda'],D(0))
        if tasa<=0: raise ValidationError(f'Indica el tipo de cambio de {r["moneda"]}.')
        envio,otros=extras[r['id']]
        costo=money((r['importe']+envio+otros)*tasa/salida)
        exc=parametros['excepciones'].get(str(r['id']),{})
        utilidad=D(exc.get('utilidad',parametros['utilidad'])); iva=D(exc.get('iva',parametros['iva']))
        if parametros['metodo']=='MARGEN':
            if utilidad>=100: raise ValidationError('El margen sobre venta debe ser menor a 100%.')
            objetivo=costo/(1-utilidad/100)
        else: objetivo=costo*(1+utilidad/100)
        # El total comercial deriva del precio unitario visible, con cuatro decimales.
        unitario=(objetivo/r['cantidad']).quantize(D('0.0001'),rounding=ROUND_HALF_UP)
        subtotal=money(unitario*r['cantidad']); impuesto=money(subtotal*iva/100)
        resultado.append({**r,'envio_asignado':envio,'otros_asignados':otros,'costo':costo,'utilidad_pct':utilidad,'iva_pct':iva,
                          'precio_venta':unitario,'subtotal':subtotal,'impuesto':impuesto,'total':subtotal+impuesto,'ganancia':subtotal-costo})
    totales={k:sum((r[k] for r in resultado),D(0)) for k in ('costo','subtotal','impuesto','total','ganancia')}
    return serial({'filas':resultado,'totales':totales,'moneda':moneda})
