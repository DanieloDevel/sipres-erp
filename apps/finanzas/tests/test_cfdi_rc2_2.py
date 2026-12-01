"""Pruebas criptográficas con identidad ficticia y recursos sintéticos explícitos."""
import hashlib,json,tempfile,unittest
from datetime import datetime,timezone,timedelta
from decimal import Decimal as D
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ObjectIdentifier,NameOID
from apps.finanzas.services.cfdi_nucleo import Concepto,Identidad,Preparacion,ErrorFiscal
from apps.finanzas.services.cfdi_sellado import Normativa,XSD,XSLT,sellar_prueba,verificar_sello,url_sat

FECHA=datetime(2026,12,1,12,tzinfo=timezone(timedelta(hours=-6)))
PASSWORD=b'solo-prueba-sintetica'

def documento():
    c=Concepto(1,'43231500','E48','Servicio prueba',D('12'),D('125.458333'),D('1505.50'),D('240.880000'))
    return Preparacion('prueba',1,Identidad('AAA010101AAA','EMISOR DE PRUEBA','601','91000'),Identidad('BBB010101BB1','RECEPTOR DE PRUEBA','601','91000'),'PUE','03','G03',(c,),D('1505.50'),D('240.88'),D('1746.38'))

def certificado(rfc='AAA010101AAA', vencido=False):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    nombre=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'CERTIFICADO SINTETICO SIN VALIDEZ'),x509.NameAttribute(ObjectIdentifier('2.5.4.45'),rfc)])
    cert=(x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre).public_key(key.public_key()).serial_number(int.from_bytes(b'30001000000500000001','big')).not_valid_before(FECHA-timedelta(days=10)).not_valid_after(FECHA+timedelta(days=-1 if vencido else 10)).add_extension(x509.KeyUsage(True,False,False,False,False,False,False,False,False),critical=True).sign(key,hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER),key.private_bytes(serialization.Encoding.DER,serialization.PrivateFormat.PKCS8,serialization.BestAvailableEncryption(PASSWORD))

def ejecutar(normativa,cer,key,password=PASSWORD):
    return sellar_prueba(documento(),fecha=FECHA,confirmar_no_exportacion=True,cer=cer,key=key,password=password,normativa=normativa)

class SelladoRC22Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cer,cls.key=certificado()
        cls.temp=tempfile.TemporaryDirectory(); cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name)
        # Estos archivos NO son SAT; únicamente permiten probar criptografía y resolución local.
        recursos={XSD:b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="http://www.sat.gob.mx/cfd/4"><xs:element name="Comprobante" type="xs:anyType"/></xs:schema>',XSLT:b'<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"><xsl:output method="text"/><xsl:template match="/">||<xsl:value-of select="/*/@Total"/>|<xsl:value-of select="/*/@NoCertificado"/>||</xsl:template></xsl:stylesheet>'}
        cls.manifest={}
        for url,data in recursos.items():
            h=hashlib.sha256(data).hexdigest(); (cls.root/(h+'.xml')).write_bytes(data); cls.manifest[url]=h
        (cls.root/'manifest.json').write_text(json.dumps(cls.manifest))
        cls.norma=Normativa(cls.root)
    def test_sello(self):
        xml=ejecutar(self.norma,self.cer,self.key)
        self.assertTrue(verificar_sello(xml,normativa=self.norma,fecha=FECHA))
    def test_alteracion(self):
        xml=ejecutar(self.norma,self.cer,self.key).replace(b'Total="1746.38"',b'Total="1746.39"')
        with self.assertRaises(ErrorFiscal): verificar_sello(xml,normativa=self.norma,fecha=FECHA)
    def test_rfc(self):
        cer,key=certificado('BBB010101BB1')
        with self.assertRaises(ErrorFiscal): ejecutar(self.norma,cer,key)
    def test_vencido(self):
        cer,key=certificado(vencido=True)
        with self.assertRaises(ErrorFiscal): ejecutar(self.norma,cer,key)
    def test_llave_distinta(self):
        _,key=certificado()
        with self.assertRaises(ErrorFiscal): ejecutar(self.norma,self.cer,key)
    def test_password(self):
        with self.assertRaises(ErrorFiscal): ejecutar(self.norma,self.cer,self.key,b'no-coincide')
    def test_url(self):
        for url in ('file:///etc/passwd','https://example.com/x.xsd','https://www.sat.gob.mx/sitio_internet/cfd/../x.xsd'):
            with self.assertRaises(ErrorFiscal): url_sat(url)
    def test_huella(self):
        p=self.root/(self.manifest[XSLT]+'.xml'); original=p.read_bytes()
        try:
            p.write_bytes(original+b' ')
            with self.assertRaises(ErrorFiscal): Normativa(self.root)
        finally: p.write_bytes(original)
