"""Políticas y fachada de auditoría para RRHH, Mi Espacio y Reglamento."""

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)


ACCIONES = (
    "TRABAJADOR_CREADO", "TRABAJADOR_EDITADO", "BAJA_LABORAL_CONFIRMADA",
    "BAJA_LABORAL_CANCELADA", "RENUNCIA_RECIBIDA",
    "VACACIONES_SOLICITADAS", "VACACIONES_AUTORIZADAS",
    "VACACIONES_RECHAZADAS", "VACACIONES_CANCELADAS",
    "PERMISO_LABORAL_REGISTRADO", "PERMISO_LABORAL_ESTADO_CAMBIADO",
    "INCAPACIDAD_REGISTRADA", "INCAPACIDAD_EDITADA",
    "INCAPACIDAD_CANCELADA", "INCAPACIDAD_REINCORPORACION_CONFIRMADA",
    "DOCUMENTO_LABORAL_CREADO", "DOCUMENTO_LABORAL_EDITADO",
    "DOCUMENTO_LABORAL_GENERADO", "DOCUMENTO_LABORAL_FIRMADO",
    "DOCUMENTO_LABORAL_CANCELADO", "RESGUARDO_MOVIMIENTO_REGISTRADO",
    "RESGUARDO_CERRADO", "ASISTENCIA_IMPORTADA",
    "REGLAMENTO_PUBLICADO", "CHECKLIST_INDUCCION_CREADO",
    "CHECKLIST_INDUCCION_ACTUALIZADO", "CHECKLIST_INDUCCION_DOCUMENTO_GENERADO",
    "CHECKLIST_INDUCCION_FIRMADO",
    "CREDITO_INFONAVIT_DECLARADO", "CREDITO_INFONAVIT_VERIFICADO",
    "AVISO_INFONAVIT_REGISTRADO", "DESCUENTO_INFONAVIT_CONFIRMADO",
    "DESCUENTO_INFONAVIT_OMITIDO",
    "PERSONAL_EXTERNO_CREADO", "PERSONAL_EXTERNO_EDITADO",
    "PERSONAL_EXTERNO_FINALIZADO",
    "OPERACION_RRHH_RECHAZADA", "ERROR_RRHH_OPERATIVO",
)

for accion in ACCIONES:
    registrar_politica_evento(
        accion,
        antes=("estado", "atributos"),
        despues=("estado", "atributos"),
        referencias=(
            "trabajador_id", "solicitud_id", "permiso_id", "incapacidad_id",
            "documento_id", "resguardo_id", "movimiento_id", "importacion_id",
            "reglamento_id", "checklist_id", "empresa_id", "area_id",
            "puesto_id", "usuario_id",
            "credito_infonavit_id", "aviso_infonavit_id",
            "descuento_infonavit_id", "avisos_sustituidos_ids",
            "personal_externo_id",
        ),
        metadatos=(
            "canal", "tipo_documento", "campos_modificados", "cantidad",
            "total_registros", "resultado_operacion", "motivo_registrado",
            "estado_documento", "parcial",
            "tipo_aviso", "descuentos_cancelados", "descuentos_generados",
            "version",
            "operacion", "codigo_error",
        ),
        anidados={
            "antes": {
                "estado": ("codigo", "estado_laboral", "activo", "estado_expediente"),
                "atributos": ("estado_laboral", "activo", "empresa_id", "area_id", "puesto_id", "estado_expediente", "estado", "modalidad", "usuario_id", "supervisor_id", "supervisor_trabajador_legacy_id", "fecha_inicio", "fecha_termino"),
            },
            "despues": {
                "estado": ("codigo", "estado_laboral", "activo", "estado_expediente"),
                "atributos": ("estado_laboral", "activo", "empresa_id", "area_id", "puesto_id", "estado_expediente", "estado", "modalidad", "usuario_id", "supervisor_id", "supervisor_trabajador_legacy_id", "fecha_inicio", "fecha_termino"),
            },
        },
    )


def registrar_evento_rrhh(*, accion, descripcion, entidad_tipo, entidad_id,
                          entidad_etiqueta="", actor=None, antes=None,
                          despues=None, referencias=None, metadatos=None,
                          clave_deduplicacion=None, modulo="RRHH",
                          documento_referencia="", resultado=None):
    return registrar_evento_operativo(
        modulo=modulo, accion=accion,
        resultado=resultado or EventoOperativo.Resultado.EXITOSO,
        descripcion=descripcion, entidad_tipo=entidad_tipo,
        entidad_id=str(entidad_id), entidad_etiqueta=entidad_etiqueta,
        actor=actor, antes=antes or {}, despues=despues or {},
        referencias=referencias or {}, metadatos=metadatos or {},
        clave_deduplicacion=clave_deduplicacion,
        documento_referencia=documento_referencia,
    )
