from dataclasses import replace
from datetime import datetime
from decimal import Decimal as D
import unittest
from xml.etree import ElementTree as ET
from apps.finanzas.services.cfdi_nucleo import Concepto, ErrorFiscal, Identidad, Preparacion, xml_preliminar, NS

class NucleoCFDITests(unittest.TestCase):
    def setUp(self):
        self.c = Concepto(1,'43231500','E48','Servicio & equipo <prueba>',D('12'),D('125.458333'),D('1505.50'),D('240.880000'))
        self.doc = Preparacion('prueba',1,Identidad('AAA010101AAA','EMISOR DE PRUEBA','601','91000'),Identidad('BBB010101BBB','RECEPTOR DE PRUEBA','601','91000'),'PUE','03','G03',(self.c,),D('1505.50'),D('240.88'),D('1746.38'))
    def xml(self, doc=None):
        return xml_preliminar(doc or self.doc,fecha_local=datetime(2026,12,1,10),confirmar_no_exportacion=True)
    def test_xml_sin_sello(self):
        root = ET.fromstring(self.xml())
        self.assertEqual(root.tag, f'{{{NS}}}Comprobante')
        self.assertEqual(root.attrib['Total'],'1746.38')
        self.assertNotIn('Sello',root.attrib)
        self.assertNotIn('Certificado',root.attrib)
        c = root.find(f'.//{{{NS}}}Concepto')
        self.assertEqual(c.attrib['Descripcion'],self.c.descripcion)
        self.assertEqual(c.attrib['ValorUnitario'],'125.458333')
        self.assertIn(b'PRELIMINAR',self.xml())
    def test_totales_inconsistentes(self):
        with self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,total=D('1746.39')))
    def test_importe_inconsistente(self):
        with self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,conceptos=(replace(self.c,importe=D('1505.51')),)))
    def test_iva_inconsistente(self):
        with self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,conceptos=(replace(self.c,impuesto=D('240.881')),)))
    def test_float_y_precision(self):
        for valor in (1.0,D('1.0000001'),D('NaN'),D('Infinity')):
            with self.subTest(valor=valor), self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,conceptos=(replace(self.c,precio=valor),)))
    def test_precio_cero(self):
        with self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,conceptos=(replace(self.c,precio=D(0)),)))
    def test_ppd(self):
        root = ET.fromstring(self.xml(replace(self.doc,metodo='PPD',forma='99')))
        self.assertEqual(root.attrib['FormaPago'],'99')
        with self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,metodo='PPD'))
    def test_generico(self):
        with self.assertRaises(ErrorFiscal): self.xml(replace(self.doc,receptor=replace(self.doc.receptor,rfc='XAXX010101000')))
    def test_exportacion_no_confirmada(self):
        with self.assertRaises(ErrorFiscal): xml_preliminar(self.doc,fecha_local=datetime(2026,12,1,10),confirmar_no_exportacion=False)
    def test_suma_impuestos_antes_de_redondeo(self):
        cs = tuple(replace(self.c,numero=i,cantidad=D(1),precio=D('0.03'),importe=D('0.03'),impuesto=D('0.004800')) for i in range(1,4))
        root = ET.fromstring(self.xml(replace(self.doc,conceptos=cs,subtotal=D('0.09'),iva=D('0.01'),total=D('0.10'))))
        self.assertEqual(root.find(f'{{{NS}}}Impuestos').attrib['TotalImpuestosTrasladados'],'0.01')
