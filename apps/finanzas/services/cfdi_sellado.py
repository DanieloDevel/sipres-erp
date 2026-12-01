"""Sellado offline de laboratorio; no autoriza emisión ni acredita CSD SAT."""
import base64
import hashlib
import json
from datetime import timezone
from pathlib import Path
from urllib.parse import urlsplit
from lxml import etree
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.x509.oid import ObjectIdentifier
from cryptography.exceptions import InvalidSignature
from .cfdi_nucleo import ErrorFiscal, NS, xml_preliminar

BASE = 'https://www.sat.gob.mx/sitio_internet/cfd/'
XSD = BASE + '4/cfdv40.xsd'
XSLT = BASE + '4/cadenaoriginal_4_0/cadenaoriginal_4_0.xslt'

def url_sat(url):
    u = urlsplit(url)
    if u.scheme not in ('http','https') or u.netloc != 'www.sat.gob.mx' or not u.path.startswith('/sitio_internet/cfd/') or u.query or u.fragment or '%' in u.path or any(p in ('.','..') for p in u.path.split('/')) or not u.path.endswith(('.xsd','.xslt')):
        raise ErrorFiscal('Recurso normativo fuera de la lista permitida')
    return 'https://www.sat.gob.mx' + u.path

class _Resolver(etree.Resolver):
    def __init__(self, recursos): self.recursos = recursos
    def resolve(self, url, pubid, context):
        clave = url_sat(url)
        if clave not in self.recursos: raise ErrorFiscal('Dependencia normativa no registrada')
        return self.resolve_string(self.recursos[clave], context, base_url=clave)

class Normativa:
    def __init__(self, directorio):
        root = Path(directorio)
        manifest = json.loads((root/'manifest.json').read_text())
        if not isinstance(manifest, dict) or len(manifest)>250: raise ErrorFiscal('Manifiesto normativo inválido')
        recursos = {}
        for url, digest in manifest.items():
            if url_sat(url)!=url or not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest): raise ErrorFiscal('Manifiesto normativo inválido')
            p=root/(digest+'.xml')
            if p.is_symlink() or p.stat().st_size>40*1024*1024: raise ErrorFiscal('Recurso normativo inválido')
            data=p.read_bytes()
            if hashlib.sha256(data).hexdigest()!=digest: raise ErrorFiscal('Huella normativa no coincide')
            recursos[url]=data
        parser=etree.XMLParser(resolve_entities=False,load_dtd=False,no_network=True)
        parser.resolvers.add(_Resolver(recursos))
        for url in recursos:
            node=etree.fromstring(recursos[url],parser,base_url=url)
            if node.getroottree().docinfo.doctype: raise ErrorFiscal('DTD no permitido')
        self.esquema=etree.XMLSchema(etree.fromstring(recursos[XSD],parser,base_url=XSD))
        self.transformacion=etree.XSLT(etree.fromstring(recursos[XSLT],parser,base_url=XSLT),access_control=etree.XSLTAccessControl.DENY_ALL)
    def cadena(self, raiz):
        cadena=str(self.transformacion(raiz))
        if not cadena.startswith('||') or not cadena.endswith('||'): raise ErrorFiscal('Cadena original inválida')
        return cadena.encode('utf-8')
    def validar(self, raiz):
        if not self.esquema.validate(raiz): raise ErrorFiscal('XML rechazado por esquema CFDI 4.0')

def _raiz(xml):
    if not isinstance(xml, bytes) or len(xml)>10*1024*1024: raise ErrorFiscal('XML fuera de alcance')
    r=etree.fromstring(xml,etree.XMLParser(resolve_entities=False,load_dtd=False,no_network=True))
    if r.getroottree().docinfo.doctype or r.tag!=f'{{{NS}}}Comprobante': raise ErrorFiscal('XML inválido')
    return r

def _certificado(cer, rfc, instante):
    if instante.tzinfo is None or instante.utcoffset() is None: raise ErrorFiscal('Fecha de expedición requiere zona horaria')
    try:
        cert=x509.load_der_x509_certificate(cer)
        serie=cert.serial_number.to_bytes((cert.serial_number.bit_length()+7)//8,'big').decode('ascii')
        ids=cert.subject.get_attributes_for_oid(ObjectIdentifier('2.5.4.45'))
        # En certificados SAT el identificador fiscal puede incluir RFC / RFC representante.
        if len(ids)!=1 or ids[0].value.split('/')[0].strip()!=rfc: raise ErrorFiscal('RFC del certificado no coincide')
        if len(serie)!=20 or not serie.isascii() or not serie.isdigit(): raise ErrorFiscal('Serie de certificado inválida')
        momento=instante.astimezone(timezone.utc)
        desde=getattr(cert,'not_valid_before_utc',None) or cert.not_valid_before.replace(tzinfo=timezone.utc)
        hasta=getattr(cert,'not_valid_after_utc',None) or cert.not_valid_after.replace(tzinfo=timezone.utc)
        if not desde<=momento<=hasta: raise ErrorFiscal('Certificado fuera de vigencia')
        pub=cert.public_key()
        if not isinstance(pub,rsa.RSAPublicKey) or pub.key_size<2048: raise ErrorFiscal('Llave RSA no soportada')
        uso=cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not uso.digital_signature: raise ErrorFiscal('Certificado sin uso de firma')
        return cert,serie,pub
    except ErrorFiscal: raise
    except (ValueError,TypeError,UnicodeError,x509.ExtensionNotFound) as exc: raise ErrorFiscal('Certificado inválido') from exc

def sellar_prueba(doc, *, fecha, confirmar_no_exportacion, cer, key, password, normativa):
    """Solo uso técnico offline. No comprueba cadena de confianza SAT, LCO ni reglas completas."""
    cert,serie,pub=_certificado(cer,doc.emisor.rfc,fecha)
    if not isinstance(password,bytes) or not password: raise ErrorFiscal('Contraseña de llave requerida')
    try: privada=serialization.load_der_private_key(key,password=password)
    except (ValueError,TypeError) as exc: raise ErrorFiscal('Llave o contraseña inválida') from exc
    if not isinstance(privada,rsa.RSAPrivateKey) or privada.public_key().public_numbers()!=pub.public_numbers(): raise ErrorFiscal('Llave no corresponde al certificado')
    raiz=_raiz(xml_preliminar(doc,fecha_local=fecha.replace(tzinfo=None),confirmar_no_exportacion=confirmar_no_exportacion))
    for comentario in raiz.xpath('comment()'): raiz.remove(comentario)
    raiz.set('NoCertificado',serie)
    raiz.set('Certificado',base64.b64encode(cer).decode('ascii'))
    raiz.set('Sello',base64.b64encode(privada.sign(normativa.cadena(raiz),padding.PKCS1v15(),hashes.SHA256())).decode('ascii'))
    normativa.validar(raiz)
    xml=etree.tostring(raiz,encoding='UTF-8',xml_declaration=True)
    verificar_sello(xml,normativa=normativa,fecha=fecha)
    return xml

def verificar_sello(xml, *, normativa, fecha):
    raiz=_raiz(xml); normativa.validar(raiz)
    emisor=raiz.find(f'{{{NS}}}Emisor')
    try:
        if raiz.get('Fecha')!=fecha.replace(tzinfo=None).isoformat(timespec='seconds'): raise ErrorFiscal('Fecha XML no coincide')
        cer=base64.b64decode(raiz.get('Certificado',''),validate=True)
        _,serie,pub=_certificado(cer,emisor.get('Rfc'),fecha)
        if raiz.get('NoCertificado')!=serie: raise ErrorFiscal('Serie no coincide')
        pub.verify(base64.b64decode(raiz.get('Sello',''),validate=True),normativa.cadena(raiz),padding.PKCS1v15(),hashes.SHA256())
    except (InvalidSignature,ValueError,TypeError) as exc: raise ErrorFiscal('Sello o certificado no verificable') from exc
    return True
