from .reservas import (
    ErrorReservaMaterial,
    ResultadoReservaMaterial,
    liberar_reservas_detalle,
    reservar_material_detalle,
)
from .preparaciones import (
    ErrorCierrePreparacion,
    ResultadoCierrePreparacion,
    cerrar_preparacion_para_entrega,
)
from .entregas import (
    ErrorEntregaAlmacen,
    ResultadoEntregaAlmacen,
    confirmar_entrega_preparacion,
    asignaciones_instaladores_preparacion,
    evidencias_faltantes,
    generar_vale_preparacion,
    instaladores_disponibles,
    registrar_impresion_vale,
)
from .devoluciones import (
    cantidad_consumida_detalle,
    ErrorDevolucionAlmacen,
    cantidad_devuelta_detalle,
    cantidad_pendiente_detalle,
    cantidad_perdida_reportada_detalle,
    registrar_devolucion_vale,
    cantidad_disponible_devolucion_detalle,
)
from .incidencias import ErrorResolucionAlmacen, resolver_cuarentena, resolver_incidencia
from .bajas import ErrorBajaAlmacen, solicitar_baja, generar_formato_baja, cargar_formato_baja, aplicar_baja
from .visitas import ErrorConclusionVisita, crear_preparacion_siguiente_visita, registrar_conclusion_visita, cerrar_servicio_desde_visita
from .correcciones_devolucion import ErrorCorreccionDevolucion, solicitar_correccion_devolucion, resolver_correccion_devolucion
from .historial import construir_historial_almacen

__all__ = [
    "ErrorReservaMaterial",
    "ResultadoReservaMaterial",
    "liberar_reservas_detalle",
    "reservar_material_detalle",
    "ErrorCierrePreparacion",
    "ResultadoCierrePreparacion",
    "cerrar_preparacion_para_entrega",

    "ErrorEntregaAlmacen",
    "ResultadoEntregaAlmacen",
    "confirmar_entrega_preparacion",
    "asignaciones_instaladores_preparacion",
    "evidencias_faltantes",
    "generar_vale_preparacion",
    "instaladores_disponibles",
    "registrar_impresion_vale",
    "ErrorDevolucionAlmacen",
    "cantidad_devuelta_detalle",
    "cantidad_consumida_detalle",
    "cantidad_disponible_devolucion_detalle",
    "registrar_devolucion_vale",

    "cantidad_pendiente_detalle",
    "cantidad_perdida_reportada_detalle",
    "ErrorResolucionAlmacen",
    "resolver_cuarentena",
    "resolver_incidencia",
    "ErrorBajaAlmacen",
    "solicitar_baja",
    "generar_formato_baja",
    "cargar_formato_baja",
    "aplicar_baja",
    "ErrorConclusionVisita",
    "crear_preparacion_siguiente_visita",
    "registrar_conclusion_visita",
    "cerrar_servicio_desde_visita",
    "ErrorCorreccionDevolucion",
    "solicitar_correccion_devolucion",
    "resolver_correccion_devolucion",
    "construir_historial_almacen",
]
