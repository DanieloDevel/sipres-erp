"""Adaptador de lectura RC1. Sin rutas HTTP, escrituras ni emisión."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from apps.finanzas.models import Prefactura
from .condiciones_pago import normalizar_condiciones
from .permisos_prefacturas import puede_editar_prefactura, filtrar_prefacturas_por_alcance
from .cfdi_nucleo import Concepto, ErrorFiscal, Identidad, Preparacion, IVA
from .receptores import snapshot_receptor_para_prefactura

@transaction.atomic
def preparar_desde_prefactura(*, actor, prefactura_id, version_esperada):
    if not puede_editar_prefactura(actor):
        raise PermissionDenied('Sin permiso de preparación fiscal')
    pf = filtrar_prefacturas_por_alcance(Prefactura.objects.all(), actor).select_for_update().filter(pk=prefactura_id).first()
    if pf is None:
        raise PermissionDenied('Prefactura no accesible')
    if pf.version_contenido != version_esperada or not pf.es_prefactura_completa:
        raise ErrorFiscal('Prefactura incompleta o versión modificada')
    if pf.moneda != 'MXN':
        raise ErrorFiscal('Moneda fuera del alcance')
    config = pf.configuracion_emisor
    if config.emisor_id != pf.emisor_id or not pf.emisor.activo or config.estado != 'VIGENTE':
        raise ErrorFiscal('Configuración del emisor no vigente')
    if pf.receptor_snapshot != snapshot_receptor_para_prefactura(pf.receptor_version) or pf.receptor_hash != pf.receptor_version.huella_contenido:
        raise ErrorFiscal('Snapshot del receptor inconsistente')
    r = pf.receptor_snapshot
    condiciones = normalizar_condiciones(pf.condiciones_pago,r,completas=True)
    conceptos = []
    for c in pf.conceptos.prefetch_related('impuestos').order_by('numero','pk'):
        impuestos = list(c.impuestos.all())
        if c.tratamiento_fiscal != 'IVA_16' or c.objeto_impuesto != '02' or len(impuestos) != 1:
            raise ErrorFiscal('Tratamiento fiscal no soportado')
        i = impuestos[0]
        if (i.impuesto,i.tipo_factor,i.tasa_cuota,i.base) != ('002','Tasa',IVA,c.importe):
            raise ErrorFiscal('Impuesto almacenado inconsistente')
        conceptos.append(Concepto(c.numero,c.clave_sat,c.unidad_sat,c.descripcion,c.cantidad,c.valor_unitario,c.importe,i.importe))
    doc = Preparacion(str(pf.uuid),pf.version_contenido,Identidad(pf.emisor.rfc,config.razon_social,config.regimen_fiscal,config.codigo_postal_expedicion),Identidad(r['rfc'],r['razon_social'],r['regimen_fiscal'],r['codigo_postal_fiscal']),condiciones['metodo_pago'],condiciones['forma_pago'],condiciones['uso_cfdi'],tuple(conceptos),pf.subtotal,pf.total_impuestos_trasladados,pf.total)
    doc.validar()
    return doc
