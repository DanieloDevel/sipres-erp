from decimal import Decimal
from pathlib import Path
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from ..models import AdquisicionLicitacion, ExpedienteLicitacion, MovimientoPagoLicitacion
from .permisos import exigir_direccion
from .logistica import activar
from .avisos_adquisiciones import cerrar_avisos

ESTADOS_COMPRAS = ('PAGO_AUTORIZADO','PAGO_PARCIAL','PAGO_REPORTADO','SIN_PAGO')


def importes(a):
    pagado = a.movimientos_pago.filter(accion='REPORTAR').aggregate(n=Sum('importe'))['n'] or Decimal('0')
    return pagado, max(Decimal('0'), (a.total or Decimal('0'))-pagado)


def snapshot(a):
    return dict(expediente=a.fallo.expediente.folio, empresa_id=a.fallo.expediente.empresa_id, proveedor=a.proveedor_nombre,
                cotizacion_id=a.cotizacion_id, moneda=a.moneda, partidas=a.partidas, envio=str(a.envio), otros=str(a.otros_costos),
                subtotal=str(a.subtotal), impuesto=str(a.impuesto), total=str(a.total), referencia=a.referencia,
                fecha_cotizacion=str(a.fecha_cotizacion), entrega=a.entrega, condiciones=a.condiciones, notas=a.notas,
                evidencia_id=a.evidencia_id, solicitado_por=a.solicitado_por_id, solicitado_en=str(a.solicitado_en))


@transaction.atomic
def resolver(*, actor, pk, version, accion, motivo):
    actor=exigir_direccion(actor)
    anterior=AdquisicionLicitacion.objects.get(pk=pk)
    exp=ExpedienteLicitacion.objects.select_for_update().get(pk=anterior.fallo.expediente_id)
    a=AdquisicionLicitacion.objects.select_for_update().get(pk=pk)
    if exp.estado!='EN_CUMPLIMIENTO' or a.estado!='PENDIENTE_PAGO' or a.version!=version:
        raise ValidationError('La solicitud cambió o ya se resolvió. Recarga la página.')
    if a.solicitado_por_id==actor.pk: raise PermissionDenied('No puedes resolver tu propia solicitud.')
    if accion not in ('AUTORIZAR','DEVOLVER') or not motivo.strip(): raise ValidationError('Indica una decisión y su motivo.')
    if accion=='AUTORIZAR' and (a.total is None or a.total<0 or a.impuesto is None or not a.evidencia_id):
        raise ValidationError('La solicitud no tiene importe confirmado y evidencia.')
    MovimientoPagoLicitacion.objects.create(adquisicion=a,accion=accion,version_solicitud=a.version,snapshot=snapshot(a),motivo=motivo,registrado_por=actor)
    a.estado = ('SIN_PAGO' if a.total==0 else 'PAGO_AUTORIZADO') if accion=='AUTORIZAR' else 'BORRADOR'
    a.version+=1; a.actualizado_por=actor
    a.save(update_fields=['estado','version','actualizado_por','actualizado_en'])
    cerrar_avisos(a)
    activar(a,actor)


@transaction.atomic
def reportar(*,actor,pk,version,importe,fecha_pago,referencia,comprobante,motivo):
    actor=exigir_direccion(actor)
    if not usuario_tiene_permiso(actor,'DIRECCION','registrar_pago'): raise PermissionDenied('Se requiere permiso de registro de pagos.')
    anterior=AdquisicionLicitacion.objects.get(pk=pk)
    exp=ExpedienteLicitacion.objects.select_for_update().get(pk=anterior.fallo.expediente_id)
    a=AdquisicionLicitacion.objects.select_for_update().get(pk=pk)
    if exp.estado!='EN_CUMPLIMIENTO' or a.estado not in ('PAGO_AUTORIZADO','PAGO_PARCIAL') or a.version!=version:
        raise ValidationError('El registro cambió o ya no admite pagos.')
    autorizacion=a.movimientos_pago.filter(accion='AUTORIZAR').first()
    if not autorizacion or a.total is None or Decimal(autorizacion.snapshot['total'])!=a.total or autorizacion.snapshot['moneda']!=a.moneda:
        raise ValidationError('No existe una autorización económica vigente.')
    _,saldo=importes(a)
    if not 0<importe<=saldo: raise ValidationError('El importe debe ser positivo y no exceder el saldo autorizado.')
    if fecha_pago>timezone.localdate() or fecha_pago<timezone.localtime(autorizacion.registrado_en).date():
        raise ValidationError('La fecha debe corresponder a una transferencia realizada desde la autorización y no puede ser futura.')
    if a.movimientos_pago.filter(accion='REPORTAR',referencia__iexact=referencia).exists(): raise ValidationError('Esta referencia de operación ya está registrada.')
    MovimientoPagoLicitacion.objects.create(adquisicion=a,accion='REPORTAR',version_solicitud=autorizacion.version_solicitud,
        snapshot={'autorizacion_id':autorizacion.pk,'moneda':a.moneda,'saldo_previo':str(saldo)},importe=importe,fecha_pago=fecha_pago,
        referencia=referencia,comprobante=comprobante,nombre_original=Path(comprobante.name).name[:255],motivo=motivo,registrado_por=actor)
    a.estado='PAGO_REPORTADO' if importe==saldo else 'PAGO_PARCIAL'
    a.version+=1; a.actualizado_por=actor
    a.save(update_fields=['estado','version','actualizado_por','actualizado_en'])
    activar(a,actor)
