"""Políticas de alcance comprobables incorporadas en RBAC-01."""

from dataclasses import dataclass, field
from enum import Enum

from .rbac_catalogo import (
    P_CONSULTA_GLOBAL_PREFACTURA,
    P_EDICION_PREFACTURA,
    P_FACTURADOR_VENTAS,
    P_REASIGNACION_PREFACTURA,
    P_REPRESENTANTE_LEGAL,
)


class EstadoPolitica(str, Enum):
    CUMPLE = "CUMPLE"
    DENIEGA = "DENIEGA"
    REQUIERE_CONTEXTO = "REQUIERE_CONTEXTO"


@dataclass(frozen=True, slots=True)
class ContextoPolitica:
    usuario: object
    perfil: object | None
    roles: tuple
    objeto: object | None = None
    contexto: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ResultadoPolitica:
    politica: str
    estado: EstadoPolitica
    motivo: str


def _resultado(politica, estado, motivo):
    return ResultadoPolitica(politica=politica, estado=estado, motivo=motivo)


def _representante_legal(ctx):
    cumple = any(rol.clave == "DIRECCION_REPRESENTANTE_LEGAL" for rol in ctx.roles)
    return _resultado(
        P_REPRESENTANTE_LEGAL,
        EstadoPolitica.CUMPLE if cumple else EstadoPolitica.DENIEGA,
        "ROL_REPRESENTANTE_LEGAL_PRESENTE" if cumple else "REQUIERE_REPRESENTANTE_LEGAL",
    )


def _facturador_ventas(ctx):
    cumple = any(rol.area == "VENTAS" for rol in ctx.roles)
    return _resultado(
        P_FACTURADOR_VENTAS,
        EstadoPolitica.CUMPLE if cumple else EstadoPolitica.DENIEGA,
        "FUNCION_VENTAS_HABILITADA" if cumple else "REQUIERE_FUNCION_VENTAS",
    )


def _consulta_global_prefactura(ctx):
    if getattr(ctx.usuario, "is_superuser", False):
        return _resultado(
            P_CONSULTA_GLOBAL_PREFACTURA,
            EstadoPolitica.CUMPLE,
            "SUPERUSUARIO_TECNICO_COMPATIBILIDAD",
        )
    cumple = any(
        rol.jerarquia == "JEFE_AREA" or rol.area in {"DIRECCION", "CONTADURIA"}
        for rol in ctx.roles
    )
    return _resultado(
        P_CONSULTA_GLOBAL_PREFACTURA,
        EstadoPolitica.CUMPLE if cumple else EstadoPolitica.DENIEGA,
        "FUNCION_INSTITUCIONAL_HABILITADA" if cumple else "FUNCION_INSTITUCIONAL_INSUFICIENTE",
    )


def _edicion_prefactura(ctx):
    if ctx.objeto is None:
        return _resultado(
            P_EDICION_PREFACTURA,
            EstadoPolitica.REQUIERE_CONTEXTO,
            "REQUIERE_PREFACTURA",
        )
    if not hasattr(ctx.objeto, "responsable_id") or not hasattr(ctx.objeto, "estado"):
        return _resultado(
            P_EDICION_PREFACTURA,
            EstadoPolitica.REQUIERE_CONTEXTO,
            "OBJETO_SIN_ATRIBUTOS_DE_ALCANCE",
        )
    if ctx.objeto.responsable_id != getattr(ctx.usuario, "pk", None):
        return _resultado(
            P_EDICION_PREFACTURA,
            EstadoPolitica.DENIEGA,
            "USUARIO_NO_ES_RESPONSABLE_ACTUAL",
        )
    if ctx.objeto.estado != "BORRADOR":
        return _resultado(
            P_EDICION_PREFACTURA,
            EstadoPolitica.DENIEGA,
            "PREFACTURA_NO_ESTA_EN_BORRADOR",
        )
    return _resultado(
        P_EDICION_PREFACTURA,
        EstadoPolitica.CUMPLE,
        "RESPONSABLE_ACTUAL_Y_BORRADOR",
    )


def _codigo_area(ctx):
    area = ctx.contexto.get("area")
    if area is None and ctx.objeto is not None:
        area = getattr(ctx.objeto, "area_competente", None)
    return getattr(area, "area_sistema", area)


def _reasignacion_prefactura(ctx):
    codigo_area = _codigo_area(ctx)
    if not codigo_area:
        return _resultado(
            P_REASIGNACION_PREFACTURA,
            EstadoPolitica.REQUIERE_CONTEXTO,
            "REQUIERE_AREA_COMPETENTE",
        )
    cumple = any(
        rol.jerarquia == "JEFE_AREA" and rol.area == codigo_area
        for rol in ctx.roles
    )
    return _resultado(
        P_REASIGNACION_PREFACTURA,
        EstadoPolitica.CUMPLE if cumple else EstadoPolitica.DENIEGA,
        "JEFATURA_COMPETENTE" if cumple else "REQUIERE_JEFATURA_COMPETENTE",
    )


POLITICAS = {
    P_REPRESENTANTE_LEGAL: _representante_legal,
    P_FACTURADOR_VENTAS: _facturador_ventas,
    P_CONSULTA_GLOBAL_PREFACTURA: _consulta_global_prefactura,
    P_EDICION_PREFACTURA: _edicion_prefactura,
    P_REASIGNACION_PREFACTURA: _reasignacion_prefactura,
}


def evaluar_politica(clave, contexto):
    evaluador = POLITICAS.get(clave)
    if evaluador is None:
        return _resultado(clave, EstadoPolitica.DENIEGA, "POLITICA_NO_REGISTRADA")
    return evaluador(contexto)
