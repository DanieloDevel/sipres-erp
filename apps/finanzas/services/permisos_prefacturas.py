"""Reglas reutilizables de autorización para la futura prefacturación."""

from enum import Enum

from apps.sistema.models import RolSistema
from apps.sistema.services.permisos_service import (
    roles_efectivos_perfil,
    usuario_tiene_permiso,
)

from ..permissions import (
    ACCION_CONFIRMAR_ENVIO_PREFACTURA,
    ACCION_CONSULTAR_TODAS_PREFACTURAS,
    ACCION_CREAR_PREFACTURA,
    ACCION_EDITAR_PREFACTURA,
    ACCION_REASIGNAR_PREFACTURA,
    ACCION_REGISTRAR_ACEPTACION_PREFACTURA,
    ACCION_VER,
    MODULO_FINANZAS,
)


class AlcanceConsultaPrefacturas(str, Enum):
    NINGUNO = "NINGUNO"
    PROPIAS = "PROPIAS"
    TODAS = "TODAS"


def _perfil_activo(user):
    perfil = getattr(user, "perfil_sistema", None)
    return (
        perfil
        if user
        and user.is_authenticated
        and user.is_active
        and perfil
        and perfil.activo
        else None
    )


def _tiene_accion(user, accion):
    return usuario_tiene_permiso(
        user, MODULO_FINANZAS, ACCION_VER
    ) and usuario_tiene_permiso(user, MODULO_FINANZAS, accion)


def puede_crear_prefactura(user):
    return _tiene_accion(user, ACCION_CREAR_PREFACTURA)


def puede_editar_prefactura(user):
    return _tiene_accion(user, ACCION_EDITAR_PREFACTURA)


def puede_confirmar_envio_prefactura(user):
    return _tiene_accion(user, ACCION_CONFIRMAR_ENVIO_PREFACTURA)


def puede_registrar_aceptacion_prefactura(user):
    return _tiene_accion(user, ACCION_REGISTRAR_ACEPTACION_PREFACTURA)


def puede_gestionar_datos_receptor(user):
    """DF-FIN-007: capacidad auxiliar de un facturador autorizado."""
    return puede_crear_prefactura(user) or puede_editar_prefactura(user)


def puede_preparar_clasificacion_fiscal(user):
    """La preparación exige la facultad financiera de edición de borradores."""
    return puede_editar_prefactura(user)


def puede_aprobar_clasificacion_fiscal(user):
    """Segregación mínima: aprobación solo con ambas facultades sensibles."""
    return puede_crear_prefactura(user) and puede_editar_prefactura(user)


def _rol_habilita_consulta_global(user):
    """DF-FIN-002 sin depender de claves de rol creadas para este módulo."""
    if user and user.is_authenticated and user.is_active and user.is_superuser:
        return True
    perfil = _perfil_activo(user)
    if not perfil:
        return False
    return any(
        rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
        or rol.area in (
            RolSistema.AreaSistema.DIRECCION,
            RolSistema.AreaSistema.CONTADURIA,
        )
        for rol in roles_efectivos_perfil(perfil)
    )


def alcance_consulta_prefacturas(user):
    if not usuario_tiene_permiso(user, MODULO_FINANZAS, ACCION_VER):
        return AlcanceConsultaPrefacturas.NINGUNO
    if (
        _tiene_accion(user, ACCION_CONSULTAR_TODAS_PREFACTURAS)
        and _rol_habilita_consulta_global(user)
    ):
        return AlcanceConsultaPrefacturas.TODAS
    return AlcanceConsultaPrefacturas.PROPIAS


def filtrar_prefacturas_por_alcance(queryset, user, *, campo_responsable="responsable"):
    """Aplica DF-FIN-002 en servidor cuando exista el queryset de prefacturas."""
    alcance = alcance_consulta_prefacturas(user)
    if alcance is AlcanceConsultaPrefacturas.TODAS:
        return queryset
    if alcance is AlcanceConsultaPrefacturas.PROPIAS:
        return queryset.filter(**{f"{campo_responsable}_id": user.pk})
    return queryset.none()


def _es_jefatura_competente(user, area=None):
    if area is None:
        return False
    codigo_area = getattr(area, "area_sistema", area)
    perfil = _perfil_activo(user)
    if not perfil:
        return False
    return any(
        rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
        and rol.area == codigo_area
        for rol in roles_efectivos_perfil(perfil)
    )


def puede_reasignar_prefactura(user, *, area=None):
    """DF-FIN-015: permiso explícito más Jefatura efectiva competente."""
    return _tiene_accion(user, ACCION_REASIGNAR_PREFACTURA) and _es_jefatura_competente(
        user, area
    )
