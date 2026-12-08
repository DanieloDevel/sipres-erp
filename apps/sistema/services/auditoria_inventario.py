"""Contrato de auditoría para operaciones independientes de Almacén.

EventoOperativo resume la operación; los movimientos y historiales propios de
Almacén continúan siendo la fuente cuantitativa y documental.
"""

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)


ACCIONES = (
    "ENTRADA_MANUAL_INVENTARIO", "AJUSTE_INVENTARIO", "TRASLADO_INVENTARIO",
    "POSICION_VISIBILIDAD_CAMBIADA", "PRODUCTO_ALMACEN_CREADO",
    "PRODUCTO_ALMACEN_EDITADO", "UBICACION_ALMACEN_CREADA",
    "UBICACION_ALMACEN_EDITADA", "PAQUETE_RECIBIDO",
    "PAQUETE_IDENTIFICACION_ACTUALIZADA", "PAQUETE_INGRESADO_INVENTARIO",
    "PAQUETE_ENTREGADO", "ENTREGA_INTERNA_REGISTRADA",
    "CUARENTENA_RESUELTA", "INCIDENCIA_INVENTARIO_RESUELTA",
    "BAJA_INVENTARIO_SOLICITADA", "BAJA_INVENTARIO_APLICADA",
    "CORRECCION_DEVOLUCION_SOLICITADA", "CORRECCION_DEVOLUCION_RESUELTA",
    "CAPTURA_DEVOLUCION_REVERTIDA", "COMPRA_EXTERNA_REGISTRADA",
    "COMPRA_EXTERNA_CONCILIADA", "SOBRANTE_COMPRA_RECIBIDO",
    "RESERVA_MATERIAL_REGISTRADA", "RESERVA_MATERIAL_LIBERADA",
)

REFERENCIAS_INVENTARIO = (
    "producto_id", "existencia_id", "ubicacion_id",
    "existencia_origen_id", "existencia_destino_id",
    "ubicacion_origen_id", "ubicacion_destino_id", "movimiento_id",
    "movimiento_origen_id", "movimiento_destino_id", "paquete_id",
    "contenido_ids", "entrega_id", "cuarentena_id", "incidencia_id",
    "baja_id", "historial_id", "correccion_id", "devolucion_id",
    "detalle_devolucion_id", "detalle_vale_id", "vale_id",
    "preparacion_id", "requisicion_id", "expediente_id",
    "compra_externa_id", "reserva_ids", "existencia_ids",
    "detalle_preparacion_id",
)

REFERENCIAS_ENTRADA_MANUAL = REFERENCIAS_INVENTARIO + (
    "detalle_requisicion_id",
    "validacion_id",
    "partida_recepcion_id",
)

for accion in ACCIONES:
    registrar_politica_evento(
        accion,
        antes=("estado", "saldos", "atributos"),
        despues=("estado", "saldos", "atributos"),
        referencias=(
            REFERENCIAS_ENTRADA_MANUAL
            if accion == "ENTRADA_MANUAL_INVENTARIO"
            else REFERENCIAS_INVENTARIO
        ),
        metadatos=(
            "cantidad", "delta", "tipo", "origen", "campos_modificados",
            "posicion_creada", "motivo_registrado", "total_partidas",
            "ocultar_origen_vacio", "accion_resolucion", "trabajador_id",
            "decision", "cantidad_utilizada", "cantidad_sobrante", "cantidad_merma",
            "cantidad_objetivo", "cantidad_reservada", "cantidad_pendiente",
            "total_reservas", "estado_anterior", "estado_nuevo",
        ),
        anidados={
            "antes": {
                "estado": ("codigo", "anulada", "vale", "incidencia", "correccion"),
                "saldos": ("total", "reservado", "origen_total", "destino_total",
                           "cantidad_devuelta", "cantidad_utilizada", "cantidad_sobrante",
                           "cantidad_merma"),
                "atributos": ("codigo", "nombre", "activo", "ubicacion_predeterminada_id",
                              "almacen_id", "oculta_en_listado", "origen_oculto") + (
                    ("modalidad_inventario", "control_longitudinal", "unidad_id")
                    if accion in ("PRODUCTO_ALMACEN_CREADO", "PRODUCTO_ALMACEN_EDITADO") else ()
                ),
            },
            "despues": {
                "estado": ("codigo", "anulada", "vale", "incidencia", "correccion"),
                "saldos": ("total", "reservado", "origen_total", "destino_total",
                           "cantidad_devuelta", "cantidad_utilizada", "cantidad_sobrante",
                           "cantidad_merma"),
                "atributos": ("codigo", "nombre", "activo", "ubicacion_predeterminada_id",
                              "almacen_id", "oculta_en_listado", "origen_oculto") + (
                    ("modalidad_inventario", "control_longitudinal", "unidad_id")
                    if accion in ("PRODUCTO_ALMACEN_CREADO", "PRODUCTO_ALMACEN_EDITADO") else ()
                ),
            },
        },
    )


def registrar_evento_inventario(*, accion, descripcion, entidad_tipo,
                                entidad_id, entidad_etiqueta="", actor=None,
                                documento_referencia="", antes=None,
                                despues=None, referencias=None, metadatos=None,
                                clave_deduplicacion=None, correlacion_id=None,
                                expediente_id=None):
    return registrar_evento_operativo(
        modulo="ALMACEN", accion=accion,
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion=descripcion, entidad_tipo=entidad_tipo,
        entidad_id=str(entidad_id), entidad_etiqueta=entidad_etiqueta,
        actor=actor, documento_referencia=documento_referencia,
        antes=antes or {}, despues=despues or {},
        referencias=referencias or {}, metadatos=metadatos or {},
        clave_deduplicacion=clave_deduplicacion,
        correlacion_id=correlacion_id,
        expediente_id=expediente_id,
    )
