"""Contrato de auditoría para Dirección, Proyectos y ciclo operativo."""

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)


ACCIONES = (
    "VISITA_PROGRAMADA", "VISITA_REPROGRAMADA", "VISITA_SUCESIVA_CREADA",
    "DECISION_TECNICA_PROYECTOS", "DECISIONES_PROYECTOS_CONFIRMADAS",
    "PREPARACION_INICIADA", "PREPARACION_LISTA_ENTREGA", "VALE_GENERADO", "ENTREGA_FISICA_CONFIRMADA",
    "DEVOLUCION_REGISTRADA", "VISITA_CONCILIADA", "PERSONAL_LIBERADO",
    "VISITA_CONCLUIDA", "SERVICIO_CERRADO", "REQUISICION_VALIDADA",
)

for accion in ACCIONES:
    registrar_politica_evento(
        accion,
        antes=("estado", "atributos"),
        despues=("estado", "atributos"),
        referencias=(
            "expediente_id", "requisicion_id", "preparacion_id", "visita_anterior_id",
            "vale_id", "devolucion_id", "conclusion_id", "validacion_id",
        ),
        metadatos=(
            "fecha_anterior", "fecha_nueva", "hora_anterior", "hora_nueva",
            "responsables_ids", "participantes_ids", "liberados_ids",
            "permanecen_ids", "numero_visita", "decision", "cantidad",
            "total_partidas", "total_incidencias", "causa", "parcial",
        ),
        anidados={
            "antes": {
                "estado": ("codigo", "decision", "revision_confirmada"),
                "atributos": ("fecha", "hora", "responsables_ids", "participantes_ids",
                              "liberados_ids", "permanecen_ids"),
            },
            "despues": {
                "estado": ("codigo", "decision", "revision_confirmada"),
                "atributos": ("fecha", "hora", "responsables_ids", "participantes_ids",
                              "liberados_ids", "permanecen_ids"),
            },
        },
    )

registrar_politica_evento(
    "REPROGRAMACION_SOLICITADA",
    despues=("atributos",),
    referencias=("expediente_id", "requisicion_id", "preparacion_id"),
    anidados={
        "despues": {
            "atributos": (
                "horario_vigente",
                "horario_solicitado",
                "horario_minimo",
            ),
        },
    },
)

for accion in ("OPERACION_SERVICIO_RECHAZADA", "ERROR_OPERACION_SERVICIO"):
    registrar_politica_evento(
        accion,
        referencias=("expediente_id", "requisicion_id", "preparacion_id", "vale_id"),
        metadatos=("operacion", "motivo", "tipo_error"),
    )


def registrar_evento_servicio(*, modulo, accion, descripcion, entidad_tipo,
                              entidad_id, entidad_etiqueta="", actor=None,
                              expediente=None, antes=None, despues=None,
                              referencias=None, metadatos=None,
                              clave_deduplicacion=None):
    refs = dict(referencias or {})
    if expediente:
        refs.setdefault("expediente_id", expediente.pk)
    return registrar_evento_operativo(
        modulo=modulo, accion=accion,
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion=descripcion, entidad_tipo=entidad_tipo,
        entidad_id=str(entidad_id), entidad_etiqueta=entidad_etiqueta,
        actor=actor, expediente_id=expediente.pk if expediente else None,
        documento_referencia=getattr(expediente, "folio", ""),
        antes=antes or {}, despues=despues or {}, referencias=refs,
        metadatos=metadatos or {}, clave_deduplicacion=clave_deduplicacion,
    )


def registrar_rechazo_servicio(*, modulo, operacion, motivo, entidad_tipo,
                               entidad_id="", entidad_etiqueta="", actor=None,
                               expediente=None, referencias=None):
    refs = dict(referencias or {})
    if expediente:
        refs.setdefault("expediente_id", expediente.pk)
    return registrar_evento_operativo(
        modulo=modulo, accion="OPERACION_SERVICIO_RECHAZADA",
        resultado=EventoOperativo.Resultado.RECHAZADO,
        descripcion=f"Se rechazó la operación {operacion.lower()}.",
        entidad_tipo=entidad_tipo, entidad_id=str(entidad_id),
        entidad_etiqueta=entidad_etiqueta, actor=actor,
        expediente_id=expediente.pk if expediente else None,
        documento_referencia=getattr(expediente, "folio", ""),
        referencias=refs,
        metadatos={"operacion": operacion, "motivo": str(motivo)[:300]},
    )
