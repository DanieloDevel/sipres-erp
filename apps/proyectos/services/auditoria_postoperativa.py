from apps.sistema.services.auditoria_operativa import registrar_politica_evento


for accion in (
    "CIERRE_POSTOPERATIVO_PROYECTOS_DECIDIDO",
    "CIERRE_POSTOPERATIVO_DIRECCION_DECIDIDO",
):
    registrar_politica_evento(
        accion,
        antes=("estado",),
        despues=("estado",),
        referencias=("autorizacion_id", "cotizacion_id", "consecutivo_cadena", "expediente_id"),
        metadatos=("decision",),
        anidados={
            "antes": {"estado": ("proyectos", "direccion")},
            "despues": {"estado": ("proyectos", "direccion")},
        },
    )

