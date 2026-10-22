"""Auditoría compacta para mantenimiento legítimo desde Django Admin."""

from apps.sistema.services.auditoria_operativa import registrar_politica_evento


ACCIONES = (
    "ADMIN_REGISTRO_CREADO",
    "ADMIN_REGISTRO_EDITADO",
    "ADMIN_REGISTRO_ELIMINADO",
)

for accion in ACCIONES:
    registrar_politica_evento(
        accion,
        antes=("atributos",),
        despues=("atributos",),
        metadatos=("campos_modificados", "modelo"),
        anidados={
            "antes": {"atributos": ("activo",)},
            "despues": {"atributos": ("activo",)},
        },
    )
