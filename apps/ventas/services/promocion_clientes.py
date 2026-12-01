"""Promoción comercial a cliente frecuente por tres EXPEDIENTES concluidos.

No computa visitas ni versiones como servicios nuevos; no consulta saldos,
no cambia cotizaciones históricas y no equivale a autorización fiscal.
"""
from django.db import transaction
from django.utils import timezone

from apps.sistema.services.auditoria_ventas import registrar_evento_ventas
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio

UMBRAL_EXPEDIENTES = 3


def expedientes_concluidos_para_promocion(cliente_id, *, limite=UMBRAL_EXPEDIENTES):
    """Consulta hasta `limite` expedientes con evaluación operativa favorable.

    Elige la última versión de la cotización NORMAL de cada expediente.
    El evaluador exige aceptación, aprobaciones comerciales, conciliación y
    conclusión técnica; no exige liquidación ni autorización para facturar.
    """
    from apps.proyectos.services.evaluacion_facturacion import (
        evaluar_preparacion_autorizacion,
    )

    candidatos = (
        Cotizacion.objects.filter(
            cliente_id=cliente_id,
            expediente__cliente_id=cliente_id,
            expediente__activo=True,
            tipo_cotizacion=Cotizacion.TipoCotizacion.NORMAL,
        )
        .exclude(expediente__estado=ExpedienteServicio.EstadoExpediente.CANCELADO)
        .order_by('expediente_id', '-version', '-pk')
        .values_list('pk', 'expediente_id')
    )
    revisados = set()
    concluidos = []
    for cotizacion_id, expediente_id in candidatos.iterator():
        if expediente_id in revisados:
            continue
        revisados.add(expediente_id)
        evaluacion = evaluar_preparacion_autorizacion(cotizacion_id)
        if evaluacion.preparada_para_revision:
            concluidos.append(expediente_id)
            if len(concluidos) >= limite:
                break
    return tuple(concluidos)


@transaction.atomic
def promover_cliente_si_corresponde(cliente_id, *, actor):
    """Promueve una sola vez. Bloqueo de fila y auditoría en la transacción.

    Retorna los IDs evidenciados si hubo promoción; si no, tupla vacía.
    Una categoría GOBIERNO o FRECUENTE nunca se sobreescribe.
    """
    cliente = Cliente.objects.select_for_update().get(pk=cliente_id)
    if not cliente.activo or cliente.tipo_cliente != Cliente.TipoCliente.NUEVO:
        return ()

    ids = expedientes_concluidos_para_promocion(cliente.pk)
    if len(ids) < UMBRAL_EXPEDIENTES:
        return ()

    cliente.tipo_cliente = Cliente.TipoCliente.FRECUENTE
    cliente.save(update_fields=['tipo_cliente', 'actualizado_en'])
    registrar_evento_ventas(
        accion='CLIENTE_PROMOVIDO_FRECUENTE',
        descripcion='Cliente reclasificado automáticamente tras tres expedientes concluidos y conciliados.',
        entidad_tipo='ventas.Cliente',
        entidad_id=cliente.pk,
        entidad_etiqueta=cliente.nombre_comercial,
        actor=actor,
        antes={'atributos': {'tipo': Cliente.TipoCliente.NUEVO}},
        despues={'atributos': {'tipo': Cliente.TipoCliente.FRECUENTE}},
        referencias={'cliente_id': cliente.pk},
        metadatos={
            'expedientes_evidencia_ids': list(ids),
            'umbral_servicios': UMBRAL_EXPEDIENTES,
        },
    )
    return ids
