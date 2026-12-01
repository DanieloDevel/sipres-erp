"""Contrato compacto de auditoría para operaciones comerciales de Ventas."""

from decimal import Decimal

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)


ACCIONES = (
    'CLIENTE_CREADO', 'CLIENTE_EDITADO',
    'EXPEDIENTE_CREADO', 'EXPEDIENTE_EDITADO', 'EXPEDIENTE_ESTADO_CAMBIADO',
    'EXPEDIENTE_COTIZADOR_REASIGNADO',
    'COTIZACION_CREADA', 'COTIZACION_NUEVA_VERSION', 'COTIZACION_EDITADA',
    'COTIZACION_AJUSTE_CLIENTE_SOLICITADO',
    'COTIZACION_PARTIDAS_MODIFICADAS', 'COTIZACION_ENVIADA_REVISION',
    'COTIZACION_REVISION_APROBADA', 'COTIZACION_CORRECCION_SOLICITADA',
    'COTIZACION_CORRECCION_ATENDIDA', 'COTIZACION_ENVIADA_CLIENTE',
    'COTIZACION_RESPUESTA_CLIENTE', 'PAGO_COTIZACION_REGISTRADO',
    'CONTROL_ANTICIPO_ACTUALIZADO', 'SOLICITUD_INICIO_OPERACION_CREADA',
    'SOLICITUD_INICIO_OPERACION_DECIDIDA', 'OPERACION_SERVICIO_ACTIVADA',
    'REQUISICION_INICIAL_GENERADA',
    'SITE_SURVEY_RECIBIDO', 'SITE_SURVEY_REVISADO',
    'SITE_SURVEY_VINCULADO_EXPEDIENTE',
    'SITE_SURVEY_IMPORTADO_ARCHIVO', 'SITE_SURVEY_PROPUESTA_IMPORTADA',
    'SITE_SURVEY_PROPUESTA_LIBERADA', 'SITE_SURVEY_COTIZADOR_ASIGNADO',
    'ADICIONAL_OPERATIVO_GENERADO',
    'ADICIONAL_PROYECTOS_REVISADO', 'ADICIONAL_COTIZACION_IMPORTADO',
    'COTIZACION_ADICIONAL_CREADA',
)

for accion in ACCIONES:
    registrar_politica_evento(
        accion,
        antes=('estado', 'atributos', 'totales'),
        despues=('estado', 'atributos', 'totales'),
        referencias=(
            'cliente_id', 'expediente_id', 'cotizacion_id',
            'cotizacion_origen_id', 'cotizacion_anterior_id', 'revision_id',
            'correccion_id', 'pago_id', 'control_anticipo_id', 'solicitud_id',
            'requisicion_id', 'site_survey_id', 'expediente_anterior_id',
            'expediente_nuevo_id', 'concepto_adicional_id',
            'detalle_id', 'preparacion_id', 'visita_id',
        ) + (
            ('cotizador_anterior_id', 'cotizador_nuevo_id')
            if accion in ('SITE_SURVEY_COTIZADOR_ASIGNADO', 'EXPEDIENTE_COTIZADOR_REASIGNADO') else ()
        ),
        metadatos=(
            'campos_modificados', 'causa', 'etapa', 'decision', 'medio',
            'cantidad', 'unidad', 'importe', 'porcentaje_requerido',
            'sistema_origen', 'folio_externo', 'tipo_cotizacion',
            'numero_version', 'conceptos_ids', 'detalles_ids',
            'resultado_idempotente', 'origen_referencia',
        ) + (
            # Solo COTIZACION_CREADA registra la asignación al crear una cotización.
            ('creacion_fuera_asignacion', 'cotizador_responsable_id')
            if accion == 'COTIZACION_CREADA' else ()
        ) + (
            ('tipo_asignacion',)
            if accion == 'SITE_SURVEY_COTIZADOR_ASIGNADO' else (('comentario',) if accion == 'EXPEDIENTE_COTIZADOR_REASIGNADO' else ())
        ),
        anidados={
            'antes': {
                'estado': ('codigo', 'estado', 'estado_envio', 'version', 'tipo'),
                'atributos': ('tipo', 'activo', 'estado_control', 'monto_recibido',
                              'porcentaje_requerido', 'cantidad', 'unidad', 'sin_costo') + (
                                  ('cotizador_id',)
                                  if accion in ('SITE_SURVEY_COTIZADOR_ASIGNADO', 'EXPEDIENTE_COTIZADOR_REASIGNADO') else ()
                              ),
                'totales': ('subtotal', 'iva', 'total', 'costo_total', 'ganancia_total'),
            },
            'despues': {
                'estado': ('codigo', 'estado', 'estado_envio', 'version', 'tipo'),
                'atributos': ('tipo', 'activo', 'estado_control', 'monto_recibido',
                              'porcentaje_requerido', 'cantidad', 'unidad', 'sin_costo') + (
                                  ('cotizador_id',)
                                  if accion in ('SITE_SURVEY_COTIZADOR_ASIGNADO', 'EXPEDIENTE_COTIZADOR_REASIGNADO') else ()
                              ),
                'totales': ('subtotal', 'iva', 'total', 'costo_total', 'ganancia_total'),
            },
        },
    )

registrar_politica_evento(
    'CLIENTE_PROMOVIDO_FRECUENTE',
    antes=('atributos',), despues=('atributos',),
    referencias=('cliente_id',),
    metadatos=('expedientes_evidencia_ids', 'umbral_servicios'),
    anidados={
        'antes': {'atributos': ('tipo',)},
        'despues': {'atributos': ('tipo',)},
    },
)


for accion in ('OPERACION_VENTAS_RECHAZADA', 'ERROR_OPERACION_VENTAS'):
    registrar_politica_evento(
        accion,
        referencias=('expediente_id', 'cotizacion_id', 'site_survey_id'),
        metadatos=('operacion', 'motivo', 'tipo_error'),
    )

for accion in (
    'FOLIO_RESERVADO_MANUAL', 'FOLIO_ASIGNADO_SIPRES',
    'FOLIO_HISTORICO_REGISTRADO', 'FOLIO_MARCADO_UTILIZADO',
    'FOLIO_CANCELADO', 'FOLIO_DATOS_CORREGIDOS',
):
    registrar_politica_evento(
        accion,
        antes=(
            'folio', 'estado', 'origen', 'descripcion', 'cotizador_id',
            'expediente_id', 'cotizacion_id', 'es_historico',
        ),
        despues=(
            'folio', 'estado', 'origen', 'descripcion', 'cotizador_id',
            'expediente_id', 'cotizacion_id', 'es_historico',
        ),
        referencias=('registro_folio_id', 'cotizacion_id', 'expediente_id'),
    )

registrar_politica_evento(
    'FOLIO_SERIE_CONCILIADA',
    antes=(
        'ultimo_consecutivo_protegido', 'siguiente_consecutivo',
        'conciliada', 'confirmacion_administrativa',
    ),
    despues=(
        'ultimo_consecutivo_protegido', 'siguiente_consecutivo',
        'conciliada', 'confirmacion_administrativa',
    ),
    referencias=('serie_folio_id',),
    metadatos=('observaciones',),
)

registrar_politica_evento(
    'FOLIO_SERIE_FORMATO_CORREGIDO',
    antes=('ancho_numerico', 'siguiente_consecutivo', 'siguiente_folio'),
    despues=('ancho_numerico', 'siguiente_consecutivo', 'siguiente_folio'),
    referencias=('serie_folio_id',),
    metadatos=('motivo',),
)


def decimal_seguro(valor):
    return format(Decimal(valor or '0.00'), 'f')


def estado_expediente(expediente):
    return {'codigo': expediente.estado}


def estado_cotizacion(cotizacion):
    return {
        'estado': cotizacion.estado,
        'estado_envio': cotizacion.estado_envio,
        'version': cotizacion.version,
        'tipo': cotizacion.tipo_cotizacion,
    }


def totales_cotizacion(cotizacion):
    return {
        'subtotal': decimal_seguro(cotizacion.subtotal),
        'iva': decimal_seguro(cotizacion.iva),
        'total': decimal_seguro(cotizacion.total),
        'costo_total': decimal_seguro(cotizacion.costo_total),
        'ganancia_total': decimal_seguro(cotizacion.ganancia_total),
    }


def registrar_evento_ventas(*, accion, descripcion, entidad_tipo, entidad_id,
                            entidad_etiqueta='', actor=None, expediente=None,
                            cotizacion=None, antes=None, despues=None,
                            referencias=None, metadatos=None, actor_tipo=None,
                            actor_identificador='', origen=None,
                            clave_deduplicacion=None, documento_referencia=''):
    refs = dict(referencias or {})
    if expediente:
        refs.setdefault('expediente_id', expediente.pk)
    if cotizacion:
        refs.setdefault('cotizacion_id', cotizacion.pk)
        expediente = expediente or cotizacion.expediente
        refs.setdefault('expediente_id', cotizacion.expediente_id)
    return registrar_evento_operativo(
        modulo='VENTAS', accion=accion,
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion=descripcion, entidad_tipo=entidad_tipo,
        entidad_id=str(entidad_id), entidad_etiqueta=entidad_etiqueta,
        actor=actor, actor_tipo=actor_tipo,
        actor_identificador=actor_identificador,
        expediente_id=expediente.pk if expediente else None,
        documento_referencia=(documento_referencia or
            getattr(cotizacion, 'folio', '') or getattr(expediente, 'folio', '')
        ),
        antes=antes or {}, despues=despues or {}, referencias=refs,
        metadatos=metadatos or {}, origen=origen,
        clave_deduplicacion=clave_deduplicacion,
    )
