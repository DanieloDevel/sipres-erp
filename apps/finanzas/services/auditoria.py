"""Contrato estricto de auditoría para administración fiscal."""

from apps.sistema.services.auditoria_operativa import registrar_politica_evento


for accion in (
    "EMISOR_FISCAL_CREADO", "EMISOR_FISCAL_EDITADO", "EMISOR_FISCAL_DESACTIVADO",
):
    registrar_politica_evento(
        accion,
        antes=("estado",), despues=("estado",),
        referencias=("emisor_id",),
        anidados={
            "antes": {"estado": ("rfc", "alias", "tipo_persona", "activo", "empresa_id", "orden")},
            "despues": {"estado": ("rfc", "alias", "tipo_persona", "activo", "empresa_id", "orden")},
        },
    )

for accion in (
    "CONFIGURACION_FISCAL_CREADA", "CONFIGURACION_FISCAL_EDITADA",
    "CONFIGURACION_FISCAL_ACTIVADA", "CONFIGURACION_FISCAL_RETIRADA",
):
    registrar_politica_evento(
        accion,
        antes=("estado",), despues=("estado",),
        referencias=("emisor_id", "configuracion_id", "version"),
        anidados={
            "antes": {"estado": ("estado", "razon_social", "regimen_fiscal", "codigo_postal_expedicion")},
            "despues": {"estado": ("estado", "razon_social", "regimen_fiscal", "codigo_postal_expedicion")},
        },
    )
