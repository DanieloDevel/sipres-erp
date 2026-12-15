"""Informe interno de Dirección; no concede acceso a documentos fiscales."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_safe
from apps.licitaciones.models import ExpedienteLicitacion
from apps.licitaciones.services.permisos import exigir_direccion
from apps.licitaciones.services.rentabilidad import calcular
from apps.licitaciones.views_exportacion import cabecera, descargar, texto
from openpyxl import Workbook

CAMPOS = [('moneda','Moneda'), ('estimado','Costo estimado sin IVA'), ('borrador','Compras sin autorizar sin IVA'),
 ('autorizado_neto','Compras autorizadas sin IVA'), ('diferencia_costos','Variación de costo sin IVA'),
 ('autorizado_total','Compras autorizadas con IVA'), ('pagado','Pagado a proveedores'), ('saldo_proveedor','Saldo autorizado proveedores'),
 ('adjudicado_neto','Adjudicado sin IVA'), ('adjudicado','Adjudicado total'), ('facturado','CFDI registrado'),
 ('sin_facturar','Adjudicado pendiente de facturar'), ('cobrado','Cobrado'), ('saldo_cliente','Saldo de CFDI'),
 ('flujo','Flujo cobros menos pagos'), ('margen_estimado','Diferencia adjudicado menos costo estimado sin IVA'), ('margen_compra','Diferencia adjudicado menos compras sin IVA'), ('margen_pct','Margen sobre adjudicado (%)')]


def datos():
    qs = ExpedienteLicitacion.objects.filter(fallo_oficial__resultado__in=('ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL')).select_related(
        'empresa','dependencia','fallo_oficial__presentacion__revision__economia','solicitud_facturacion__factura').prefetch_related(
        'fallo_oficial__adquisiciones__movimientos_pago','solicitud_facturacion__factura__cobros').order_by('-pk')
    return [calcular(e) for e in qs]


def escribir(ws, fila, valores):
    from decimal import Decimal
    for i,v in enumerate(valores,1):
        c=ws.cell(fila,i)
        if isinstance(v,Decimal) and len(v.normalize().as_tuple().digits)<=15:
            c.value=v; c.number_format='#,##0.00;[Red](#,##0.00)'
        else:
            texto(c,'No disponible' if v is None else v)


@login_required
@require_safe
def rentabilidad(request):
    exigir_direccion(request.user)
    registros=datos()
    if request.GET.get('formato')=='xlsx':
        wb=Workbook(); ws=wb.active; ws.title='Conciliación'
        cabecera(ws,['Expediente','Empresa','Dependencia','Estado']+[label for _,label in CAMPOS]+['Observaciones'],[20,25,34,25]+[24]*len(CAMPOS)+[75])
        prov=wb.create_sheet('Adquisiciones');cabecera(prov,['Expediente','Proveedor','Moneda','Estado','Subtotal','Total','Pagado','Saldo autorizado'],[20,35,12,35,20,20,20,20])
        n=2; p=2
        for d in registros:
            e=d['expediente']
            for r in d['filas']:
                escribir(ws,n,[e.folio,str(e.empresa),str(e.dependencia),e.get_estado_display()]+[r[k] for k,_ in CAMPOS]+['; '.join(d['errores'])]);n+=1
            for r in d['proveedores']:
                escribir(prov,p,[r[k] for k in ('folio','proveedor','moneda','estado','subtotal','total','pagado','saldo')]);p+=1
        ws.auto_filter.ref=ws.dimensions;prov.auto_filter.ref=prov.dimensions
        notas=wb.create_sheet('Criterios');cabecera(notas,['Concepto','Criterio'],[32,110])
        for i,row in enumerate([
            ('Uso','Informe interno. No sustituye contabilidad ni conciliación bancaria.'),
            ('Estimación','Precios históricos por cantidades adjudicadas; gastos completos por cotización una vez.'),
            ('Costos autorizados','Importes de adquisiciones autorizadas; no equivale a pagos ni costo contable devengado.'),
            ('Margen','Diferencia contra adjudicado sin IVA, solo con cobertura completa y moneda única; excluye mano de obra, fianzas, ISR y otros gastos no registrados.'),
            ('Flujo','Cobros registrados menos transferencias registradas a proveedores, por moneda; no es utilidad.'),
            ('Facturación','Solo CFDI externo registrado, no prefacturas. No certifica vigencia fiscal.'),
            ('Monedas','Sin conversiones ni suma de monedas diferentes.'),
            ('Variación','Costo autorizado sin IVA menos costo histórico estimado; positivo significa sobrecosto.')],2):escribir(notas,i,row)
        return descargar(wb,'licitaciones-conciliacion-interna.xlsx')
    response=render(request,'direccion/autorizaciones/licitaciones/rentabilidad.html',{'registros':registros})
    response['Cache-Control']='private, no-store'
    return response
