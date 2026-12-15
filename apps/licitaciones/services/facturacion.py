from decimal import Decimal as D, ROUND_HALF_UP, InvalidOperation
from uuid import UUID
from datetime import datetime
from xml.etree import ElementTree as ET
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.db.models import Sum
from apps.sistema.services.permisos_service import usuario_tiene_permiso, roles_efectivos_perfil, obtener_perfil_usuario

# LIC-UX-LIC-21: origen fiscal reservado al área institucional, no a permisos globales.
def acceso_finanzas_licitacion(actor):
    if not getattr(actor, 'is_authenticated', False) or not actor.is_active:
        return False
    if not usuario_tiene_permiso(actor, 'FINANZAS', 'ver'):
        return False
    return any(r.area == 'LICITACIONES' for r in roles_efectivos_perfil(obtener_perfil_usuario(actor)))


CENT = D('0.01')
IVA = D('0.16')

def dinero(v): return v.quantize(CENT, rounding=ROUND_HALF_UP)

def normal(s): return ' '.join(str(s or '').split())

def preparar_partidas(fallo, contrato):
    # No infiere una autorización de facturación parcial ni una condición fiscal.
    if not fallo or fallo.resultado not in ('ADJUDICADA_TOTAL','ADJUDICADA_PARCIAL') or not contrato: raise ValidationError('Registra el fallo adjudicado y el contrato firmado.')
    if fallo.moneda != 'MXN': raise ValidationError('El facturador vigente solo admite MXN.')
    from ..views_cumplimiento import partidas
    filas = partidas(fallo, contrato)
    if not filas or any(r['pendiente'] != 0 for r in filas): raise ValidationError('Esta fase requiere la entrega completa de las partidas adjudicadas.')
    resultado=[]; sub=D(0); iva=D(0)
    for r in filas:
        q=r['adjudicada']; importe=D(r['subtotal']); impuesto=D(r['impuesto'])
        if q <= 0 or importe <= 0 or q >= D('1000000000000') or len(normal(r['descripcion']))>4000 or not normal(r['descripcion']): raise ValidationError('Existe una partida sin cantidad, descripción o importe positivo.')
        precio=(importe/q).quantize(D('0.000001'),rounding=ROUND_HALF_UP)
        if precio >= D('1000000000000') or precio<=0 or dinero(q*precio)!=importe or dinero(importe*IVA)!=impuesto: raise ValidationError('Una partida no concilia con la precisión o IVA 16 % del facturador vigente. No se alterará el fallo.')
        resultado.append(dict(id=r['clave'],numero=r['numero'],descripcion=normal(r['descripcion']),unidad=r['unidad'],cantidad=str(q),valor_unitario=str(precio),subtotal=str(importe),impuesto=str(impuesto)))
        sub+=importe; iva+=importe*IVA
    if (sub,dinero(iva),dinero(sub+iva))!=(fallo.subtotal,fallo.impuesto,fallo.total): raise ValidationError('El cálculo fiscal no concilia exactamente con el fallo; requiere revisión.')
    return resultado

def validar_prefactura(s,config,version,conceptos,subtotal,impuesto,total):
    if s.expediente.estado!='EN_CUMPLIMIENTO': raise ValidationError('El expediente no está abierto para facturación.')
    if config.emisor.empresa_id != s.expediente.empresa_id: raise ValidationError('El emisor fiscal debe estar vinculado a la empresa adjudicada.')
    if normal(version.datos_snapshot().get('rfc')).upper()!=s.rfc_receptor: raise ValidationError('El RFC del receptor no coincide con el confirmado en la solicitud.')
    if len(conceptos)!=len(s.partidas): raise ValidationError('Deben conservarse todas las partidas adjudicadas.')
    for c,r in zip(conceptos,s.partidas):
        if (normal(c['descripcion']),c['cantidad'],c['valor_unitario'],c['importe'])!=(r['descripcion'],D(r['cantidad']),D(r['valor_unitario']),D(r['subtotal'])):
            raise ValidationError('No se permite cambiar descripción, cantidades, precios ni el orden de las partidas adjudicadas.')
    if (subtotal,impuesto,total)!=(s.subtotal,s.impuesto,s.total): raise ValidationError('Los totales deben coincidir exactamente con el fallo adjudicado.')

def saldo(f):
    return f.total-(f.cobros.aggregate(s=Sum('importe'))['s'] or D(0))

def resumen(s):
    f=getattr(s,'factura',None) if s else None
    pendiente=saldo(f) if f else D(0)
    if not s: estado='Pendiente de solicitud'
    elif not s.prefactura_id: estado='Lista para preparar factura'  # LIC-UX-LIC-20
    elif not f: estado='Prefactura en revisión' if s.prefactura.lista_revision else 'Borrador fiscal'
    elif pendiente==0: estado='Liquidada'
    elif s.fecha_limite<timezone.localdate(): estado='Cobro vencido'
    elif pendiente<f.total: estado='Parcialmente cobrada'
    else: estado='Pendiente de cobro'
    pendientes_rep=f.cobros.filter(complemento__isnull=True).count() if f and s.prefactura_id and s.prefactura.condiciones_pago.get('metodo_pago')=='PPD' else 0
    return dict(factura=f,saldo=pendiente,cobrado=f.total-pendiente if f else D(0),facturado=f.total if f else D(0),estado=estado,complementos_pendientes=pendientes_rep)

CF='{http://www.sat.gob.mx/cfd/4}'
TF='{http://www.sat.gob.mx/TimbreFiscalDigital}'

def leer_xml(archivo,pf):
    # Validación estructural y conciliación local. No certifica firmas ni vigencia SAT.
    if not archivo.name.lower().endswith('.xml') or archivo.size>2*1024*1024: raise ValidationError('Adjunta un XML CFDI de hasta 2 MB.')
    raw=archivo.read(); archivo.seek(0)
    try:
        txt=raw.decode('utf-8-sig')
        if '<!DOCTYPE' in txt.upper() or '<!ENTITY' in txt.upper(): raise ValueError()
        root=ET.fromstring(txt)
        em=root.find(CF+'Emisor'); re=root.find(CF+'Receptor'); timbre=root.find(CF+'Complemento/'+TF+'TimbreFiscalDigital')
        if root.tag!=CF+'Comprobante' or root.get('Version')!='4.0' or root.get('TipoDeComprobante')!='I' or root.get('Moneda')!='MXN' or timbre is None or em is None or re is None: raise ValueError()
        uid=UUID(timbre.attrib['UUID']); fecha=datetime.fromisoformat(root.attrib['Fecha']).date()
        if not all(timbre.get(k) for k in ('SelloCFD','SelloSAT','NoCertificadoSAT','FechaTimbrado')): raise ValueError()
        if em.get('Rfc')!=pf.emisor.rfc or re.get('Rfc')!=pf.receptor_snapshot.get('rfc'): raise ValueError()
        if em.get('RegimenFiscal')!=pf.configuracion_emisor.regimen_fiscal or re.get('RegimenFiscalReceptor')!=pf.receptor_snapshot.get('regimen_fiscal') or re.get('DomicilioFiscalReceptor')!=pf.receptor_snapshot.get('codigo_postal_fiscal'): raise ValueError()
        if D(root.attrib['SubTotal'])!=pf.subtotal or D(root.attrib['Total'])!=pf.total or D(root.get('Descuento','0'))!=0: raise ValueError()
        for x,y in [('MetodoPago','metodo_pago'),('FormaPago','forma_pago')]:
            if root.get(x)!=pf.condiciones_pago.get(y): raise ValueError()
        if re.get('UsoCFDI')!=pf.condiciones_pago.get('uso_cfdi'): raise ValueError()
        conceptos=root.findall(CF+'Conceptos/'+CF+'Concepto'); propios=list(pf.conceptos.order_by('numero'))
        if len(conceptos)!=len(propios): raise ValueError()
        for x,c in zip(conceptos,propios):
            if (x.get('ClaveProdServ'),x.get('ClaveUnidad'),normal(x.get('Descripcion')),D(x.attrib['Cantidad']),D(x.attrib['ValorUnitario']),D(x.attrib['Importe']))!=(c.clave_sat,c.unidad_sat,normal(c.descripcion),c.cantidad,c.valor_unitario,c.importe): raise ValueError()
            if D(x.get('Descuento','0'))!=0 or x.get('ObjetoImp')!='02': raise ValueError()
            tras=x.findall(CF+'Impuestos/'+CF+'Traslados/'+CF+'Traslado'); ret=x.findall(CF+'Impuestos/'+CF+'Retenciones/'+CF+'Retencion')
            if len(tras)!=1 or ret: raise ValueError()
            t=tras[0]; i=c.impuestos.get()
            if (t.get('Impuesto'),t.get('TipoFactor'),D(t.attrib['TasaOCuota']),D(t.attrib['Base']),D(t.attrib['Importe']))!=('002','Tasa',IVA,i.base,i.importe): raise ValueError()
        imp=root.find(CF+'Impuestos')
        if imp is None or D(imp.get('TotalImpuestosTrasladados','0'))!=pf.total_impuestos_trasladados or D(imp.get('TotalImpuestosRetenidos','0'))!=0: raise ValueError()
        return uid,normal((root.get('Serie','')+' '+root.get('Folio','')).strip())[:180],fecha
    except (ValueError,KeyError,TypeError,InvalidOperation,ET.ParseError,UnicodeError,OverflowError):
        raise ValidationError('El XML no es un CFDI de ingreso 4.0 compatible o no concilia con la prefactura. Revisa RFC, conceptos, impuestos, condiciones y totales.')

P20='{http://www.sat.gob.mx/Pagos20}'

def leer_complemento(archivo,factura,cobro,pf):
    if not archivo.name.lower().endswith('.xml') or not 0<archivo.size<=2*1024*1024:raise ValidationError('Adjunta el XML del complemento de hasta 2 MB.')
    raw=archivo.read();archivo.seek(0)
    try:
        txt=raw.decode('utf-8-sig')
        if '<!DOCTYPE' in txt.upper() or '<!ENTITY' in txt.upper():raise ValueError()
        root=ET.fromstring(txt); em=root.find(CF+'Emisor');re=root.find(CF+'Receptor');t=root.find(CF+'Complemento/'+TF+'TimbreFiscalDigital');pagos=root.find(CF+'Complemento/'+P20+'Pagos')
        if root.tag!=CF+'Comprobante' or root.get('Version')!='4.0' or root.get('TipoDeComprobante')!='P' or root.get('Moneda')!='XXX' or D(root.get('Total','-1'))!=0 or em is None or re is None or t is None or pagos is None or pagos.get('Version')!='2.0':raise ValueError()
        if em.get('Rfc')!=pf.emisor.rfc or re.get('Rfc')!=pf.receptor_snapshot.get('rfc') or re.get('UsoCFDI')!='CP01':raise ValueError()
        if not all(t.get(k) for k in ('SelloCFD','SelloSAT','NoCertificadoSAT','FechaTimbrado')):raise ValueError()
        uid=UUID(t.attrib['UUID']);dia=datetime.fromisoformat(root.attrib['Fecha']).date()
        if uid==factura.uuid_cfdi or dia<cobro.fecha or dia>timezone.localdate():raise ValueError()
        anterior=factura.total; numero=0
        for pago in factura.cobros.order_by('fecha','pk'):
            numero+=1
            if pago.pk==cobro.pk:break
            anterior-=pago.importe
        else:raise ValueError()
        coincidencias=[]
        for pago in pagos.findall(P20+'Pago'):
            if pago.get('MonedaP')!='MXN' or datetime.fromisoformat(pago.attrib['FechaPago']).date()!=cobro.fecha:continue
            for doc in pago.findall(P20+'DoctoRelacionado'):
                if doc.get('IdDocumento','').upper()!=str(factura.uuid_cfdi).upper():continue
                if doc.get('MonedaDR')=='MXN' and D(doc.get('EquivalenciaDR','1'))==1 and int(doc.attrib['NumParcialidad'])==numero and D(doc.attrib['ImpSaldoAnt'])==anterior and D(doc.attrib['ImpPagado'])==cobro.importe and D(doc.attrib['ImpSaldoInsoluto'])==anterior-cobro.importe:
                    coincidencias.append(doc)
        if len(coincidencias)!=1:raise ValueError()
        return uid,numero,dia
    except (ValueError,KeyError,TypeError,InvalidOperation,ET.ParseError,UnicodeError,OverflowError):
        raise ValidationError('El complemento 2.0 no coincide con la factura, el cobro, la parcialidad o los saldos registrados.')
