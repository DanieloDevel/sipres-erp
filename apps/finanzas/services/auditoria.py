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
    "CATALOGO_SAT_CARGADO_STAGING", "CATALOGO_SAT_VALIDADO",
    "CATALOGO_SAT_APROBADO", "CATALOGO_SAT_PROMOVIDO_SIN_ACTIVAR",
):
    registrar_politica_evento(
        accion,
        despues=("estado",),
        referencias=("lote_sat_id", "sha256"),
        metadatos=("tipo", "version", "total", "invalidos", "creadas_inactivas"),
        anidados={"despues": {"estado": ("estado",)}},
    )


registrar_politica_evento(
    "CLASIFICACION_FISCAL_PARTIDA_GUARDADA",
    antes=("estado",), despues=("estado",),
    referencias=("cotizacion_id", "cotizacion_detalle_id", "clasificacion_id"),
    anidados={
        "antes": {"estado": ("clave_snapshot", "unidad_snapshot", "lote_clave_id", "lote_unidad_id")},
        "despues": {"estado": ("clave", "unidad", "lote_clave_id", "lote_unidad_id")},
    },
)

registrar_politica_evento(
    "CLASIFICACION_FISCAL_COTIZACION_APROBADA",
    despues=("estado",),
    referencias=("cotizacion_id", "cotizacion_detalle_id", "clasificacion_id"),
    anidados={"despues": {"estado": ("estado", "partidas")}},
)


registrar_politica_evento(
    "DATOS_FISCALES_RECEPTOR_VERSIONADOS",
    antes=("estado",),
    despues=("estado",),
    referencias=("cliente_id", "cliente_fiscal_id", "version_datos_fiscales_id"),
    metadatos=("procedencia",),
    anidados={
        "antes": {"estado": ("version_id", "version")},
        "despues": {"estado": ("version_id", "version")},
    },
)

registrar_politica_evento(
    "PREFACTURA_REASIGNADA",
    antes=("estado",),
    despues=("estado",),
    referencias=(
        "prefactura_id",
        "creador_original_id",
        "responsable_anterior_id",
        "responsable_nuevo_id",
    ),
    metadatos=("area",),
    anidados={
        "antes": {"estado": ("responsable_id",)},
        "despues": {"estado": ("responsable_id",)},
    },
)

for accion in (
    "PREFACTURA_BORRADOR_CREADA",
    "PREFACTURA_BORRADOR_EDITADA",
    "PREFACTURA_COMPLETADA",
    "PREFACTURA_VINCULADA_CREADA",
):
    registrar_politica_evento(
        accion,
        antes=("estado",),
        despues=("estado",),
        referencias=(
            "prefactura_id", "expediente_id", "emisor_id", "configuracion_id",
            "version_receptor_id", "responsable_id", "area_id", "cotizacion_id",
            "consecutivo_cadena",
        ),
        anidados={
            "antes": {"estado": ("estado", "version")},
            "despues": {
                "estado": ("estado", "version", "subtotal", "impuestos", "total", "metodo_pago", "forma_pago", "uso_cfdi", "lista_revision")
            },
        },
    )


registrar_politica_evento(
    "PREFACTURA_EMISOR_CAMBIADO",
    antes=("estado",),
    despues=("estado",),
    referencias=(
        "prefactura_id", "expediente_id", "cotizacion_id", "consecutivo_cadena",
    ),
    anidados={
        "antes": {"estado": ("emisor_id", "configuracion_id")},
        "despues": {"estado": ("emisor_id", "configuracion_id")},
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

registrar_politica_evento(
    "PREFACTURA_CONDICIONES_EDITADAS", antes=("estado",), despues=("estado",),
    referencias=("prefactura_id",),
    anidados={lado: {"estado": ("version", "metodo_pago", "forma_pago", "uso_cfdi")}
              for lado in ("antes", "despues")},
)
