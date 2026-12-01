"""Preparación preliminar de CFDI I/MXN/IVA16. No firma, valida XSD ni timbra."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
import re
from xml.etree import ElementTree as ET

NS = 'http://www.sat.gob.mx/cfd/4'
CENT = Decimal('0.01')
MICRO = Decimal('0.000001')
IVA = Decimal('0.160000')

class ErrorFiscal(ValueError):
    pass


def decimal_exacto(valor, escala, campo, *, positivo=False):
    if not isinstance(valor, Decimal) or not valor.is_finite():
        raise ErrorFiscal(f'{campo}: requiere Decimal finito')
    if valor < 0 or (positivo and valor == 0) or valor >= Decimal('1e16'):
        raise ErrorFiscal(f'{campo}: fuera del alcance')
    with localcontext() as ctx:
        ctx.prec = 50
        if valor != valor.quantize(escala):
            raise ErrorFiscal(f'{campo}: precisión no soportada')
        return valor.quantize(escala)


def texto(valor, campo, maximo):
    if not isinstance(valor, str) or not valor.strip() or len(valor) > maximo:
        raise ErrorFiscal(f'{campo}: texto inválido')
    if any(not (ord(c) in (9,10,13) or 32 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF) for c in valor):
        raise ErrorFiscal(f'{campo}: carácter XML inválido')
    return valor


def codigo(valor, patron, campo):
    if not isinstance(valor, str) or not re.fullmatch(patron, valor, re.ASCII):
        raise ErrorFiscal(f'{campo}: formato inválido')
    return valor

@dataclass(frozen=True)
class Identidad:
    rfc: str
    nombre: str
    regimen: str
    cp: str

    def validar(self):
        codigo(self.rfc, r'[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}', 'RFC')
        if self.rfc in ('XAXX010101000', 'XEXX010101000'):
            raise ErrorFiscal('RFC genérico: fuera del alcance de este incremento')
        texto(self.nombre, 'Nombre fiscal', 254)
        codigo(self.regimen, r'[0-9]{3}', 'Régimen')
        codigo(self.cp, r'[0-9]{5}', 'Código postal')

@dataclass(frozen=True)
class Concepto:
    numero: int
    clave: str
    unidad: str
    descripcion: str
    cantidad: Decimal
    precio: Decimal
    importe: Decimal
    impuesto: Decimal

    def validar(self):
        codigo(self.clave, r'[0-9]{8}', 'Clave SAT')
        codigo(self.unidad, r'[A-Z0-9]{2,3}', 'Unidad SAT')
        texto(self.descripcion, 'Descripción', 1000)
        q = decimal_exacto(self.cantidad, MICRO, 'Cantidad', positivo=True)
        p = decimal_exacto(self.precio, MICRO, 'Precio', positivo=True)
        i = decimal_exacto(self.importe, CENT, 'Importe', positivo=True)
        t = decimal_exacto(self.impuesto, MICRO, 'IVA')
        with localcontext() as ctx:
            ctx.prec = 50
            if (q*p).quantize(CENT, rounding=ROUND_HALF_UP) != i:
                raise ErrorFiscal('Importe comercial inconsistente')
            if (i*IVA).quantize(MICRO, rounding=ROUND_HALF_UP) != t:
                raise ErrorFiscal('IVA por concepto inconsistente')

@dataclass(frozen=True)
class Preparacion:
    origen: str
    version: int
    emisor: Identidad
    receptor: Identidad
    metodo: str
    forma: str
    uso: str
    conceptos: tuple[Concepto, ...]
    subtotal: Decimal
    iva: Decimal
    total: Decimal

    def validar(self):
        self.emisor.validar(); self.receptor.validar()
        if self.metodo not in ('PUE', 'PPD'):
            raise ErrorFiscal('Método de pago no soportado')
        codigo(self.forma, r'[0-9]{2}', 'Forma de pago')
        if (self.metodo == 'PPD') != (self.forma == '99'):
            raise ErrorFiscal('Método y forma de pago incompatibles')
        codigo(self.uso, r'[A-Z][0-9]{2}', 'Uso CFDI')
        if not self.conceptos or tuple(c.numero for c in self.conceptos) != tuple(range(1,len(self.conceptos)+1)):
            raise ErrorFiscal('Partidas ausentes o numeración inconsistente')
        with localcontext() as ctx:
            ctx.prec = 50
            for c in self.conceptos: c.validar()
            s = sum((c.importe for c in self.conceptos), Decimal(0))
            t = sum((c.impuesto for c in self.conceptos), Decimal(0)).quantize(CENT, rounding=ROUND_HALF_UP)
            if (s,t,s+t) != tuple(decimal_exacto(v,CENT,n) for v,n in [(self.subtotal,'Subtotal'),(self.iva,'IVA total'),(self.total,'Total')]):
                raise ErrorFiscal('Totales no coinciden con la prefactura')


def xml_preliminar(doc: Preparacion, *, fecha_local: datetime, confirmar_no_exportacion: bool) -> bytes:
    """XML incompleto deliberadamente: sin sello, certificado, folio ni timbre.

    No utilizar como comprobante emitido. Fecha local explícita de expedición.
    """
    doc.validar()
    if confirmar_no_exportacion is not True:
        raise ErrorFiscal('Debe confirmarse que no es exportación')
    if not isinstance(fecha_local, datetime) or fecha_local.tzinfo is not None or fecha_local.microsecond:
        raise ErrorFiscal('Fecha local sin zona ni microsegundos requerida')
    def f(v, n): return format(v, f'.{n}f')
    def sub(parent, name, **attrs): return ET.SubElement(parent, f'{{{NS}}}{name}', attrs)
    ET.register_namespace('cfdi', NS)
    root = ET.Element(f'{{{NS}}}Comprobante', {
        'Version':'4.0','Fecha':fecha_local.isoformat(timespec='seconds'),
        'FormaPago':doc.forma,'MetodoPago':doc.metodo,'Moneda':'MXN',
        'SubTotal':f(doc.subtotal,2),'Total':f(doc.total,2),
        'TipoDeComprobante':'I','Exportacion':'01','LugarExpedicion':doc.emisor.cp,
    })
    sub(root,'Emisor',Rfc=doc.emisor.rfc,Nombre=doc.emisor.nombre,RegimenFiscal=doc.emisor.regimen)
    sub(root,'Receptor',Rfc=doc.receptor.rfc,Nombre=doc.receptor.nombre,DomicilioFiscalReceptor=doc.receptor.cp,RegimenFiscalReceptor=doc.receptor.regimen,UsoCFDI=doc.uso)
    conceptos = sub(root,'Conceptos')
    for c in doc.conceptos:
        nodo = sub(conceptos,'Concepto',ClaveProdServ=c.clave,ClaveUnidad=c.unidad,Descripcion=c.descripcion,Cantidad=f(c.cantidad,6),ValorUnitario=f(c.precio,6),Importe=f(c.importe,2),ObjetoImp='02')
        sub(sub(sub(nodo,'Impuestos'),'Traslados'),'Traslado',Base=f(c.importe,2),Impuesto='002',TipoFactor='Tasa',TasaOCuota='0.160000',Importe=f(c.impuesto,6))
    sub(sub(sub(root,'Impuestos',TotalImpuestosTrasladados=f(doc.iva,2)),'Traslados'),'Traslado',Base=f(doc.subtotal,2),Impuesto='002',TipoFactor='Tasa',TasaOCuota='0.160000',Importe=f(doc.iva,2))
    root.insert(0, ET.Comment(' PRELIMINAR SIN SELLO NI VALIDEZ FISCAL '))
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
