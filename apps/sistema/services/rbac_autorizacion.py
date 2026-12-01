"""Motor central explicable del RBAC unificado, aún sin consumidores HTTP."""

from dataclasses import dataclass
from enum import Enum

from django.core.exceptions import ObjectDoesNotExist

from apps.sistema.models import ModuloSistema, PermisoRolModulo, PermisoUsuarioModulo

from .permisos_service import roles_efectivos_perfil
from .rbac_catalogo import MecanismoConcesion, obtener_accion_canonica
from .rbac_politicas import (
    ContextoPolitica,
    EstadoPolitica,
    evaluar_politica,
)


class EstadoDecision(str, Enum):
    PERMITIDA = "PERMITIDA"
    DENEGADA = "DENEGADA"
    REQUIERE_CONTEXTO = "REQUIERE_CONTEXTO"


class EstadoAlcance(str, Enum):
    NO_APLICA = "NO_APLICA"
    VALIDADO = "VALIDADO"
    DENEGADO = "DENEGADO"
    PENDIENTE = "PENDIENTE"


class TipoFuentePermiso(str, Enum):
    SUPERUSUARIO_TECNICO = "SUPERUSUARIO_TECNICO"
    ROL = "ROL"
    INDIVIDUAL = "INDIVIDUAL"
    PERMISO_DJANGO = "PERMISO_DJANGO"
    POLITICA_INSTITUCIONAL = "POLITICA_INSTITUCIONAL"


@dataclass(frozen=True, slots=True)
class MetadatosExcepcionIndividual:
    """Contrato futuro; RBAC-01 no inventa metadatos que aún no existen."""

    motivo: str | None = None
    aprobador_referencia: str | None = None
    vigente_desde: object | None = None
    vigente_hasta: object | None = None
    historicos_disponibles: bool = False


@dataclass(frozen=True, slots=True)
class FuentePermiso:
    tipo: TipoFuentePermiso
    referencia: str
    campo: str | None = None
    excepcion: MetadatosExcepcionIndividual | None = None


@dataclass(frozen=True, slots=True)
class DecisionAutorizacion:
    accion: str
    estado: EstadoDecision
    permitido: bool
    completa: bool
    motivo: str
    fuentes: tuple[FuentePermiso, ...] = ()
    roles_efectivos: tuple[str, ...] = ()
    prerrequisitos_faltantes: tuple[str, ...] = ()
    politicas_evaluadas: tuple[str, ...] = ()
    alcance: EstadoAlcance = EstadoAlcance.NO_APLICA
    restriccion_institucional: str | None = None
    adaptaciones_pendientes: tuple[str, ...] = ()

    @property
    def tiene_concesion_redundante(self):
        tipos = {fuente.tipo for fuente in self.fuentes}
        return TipoFuentePermiso.ROL in tipos and TipoFuentePermiso.INDIVIDUAL in tipos


def _perfil_usuario(usuario):
    try:
        return getattr(usuario, "perfil_sistema", None)
    except ObjectDoesNotExist:
        return None


def _decision(accion, estado, motivo, **kwargs):
    return DecisionAutorizacion(
        accion=accion,
        estado=estado,
        permitido=estado is EstadoDecision.PERMITIDA,
        completa=estado is not EstadoDecision.REQUIERE_CONTEXTO,
        motivo=motivo,
        **kwargs,
    )


def _fuentes_matriz(*, perfil, roles, modulo, campo):
    fuentes = []
    if campo and roles:
        permisos = PermisoRolModulo.objects.select_related("rol").filter(
            rol__in=roles,
            modulo=modulo,
            **{campo: True},
        )
        fuentes.extend(
            FuentePermiso(TipoFuentePermiso.ROL, permiso.rol.clave, campo)
            for permiso in permisos
        )
    if campo and perfil:
        permiso_individual = PermisoUsuarioModulo.objects.filter(
            perfil=perfil,
            modulo=modulo,
            **{campo: True},
        ).first()
        if permiso_individual:
            fuentes.append(
                FuentePermiso(
                    TipoFuentePermiso.INDIVIDUAL,
                    f"PERFIL:{perfil.pk}",
                    campo,
                    excepcion=MetadatosExcepcionIndividual(),
                )
            )
    return fuentes


def _fuentes_site_survey(usuario, roles, pila):
    jefaturas = [
        rol for rol in roles
        if rol.area == "VENTAS" and rol.jerarquia == "JEFE_AREA"
    ]
    if jefaturas:
        return [
            FuentePermiso(
                TipoFuentePermiso.POLITICA_INSTITUCIONAL,
                rol.clave,
                "JEFATURA_VENTAS",
            )
            for rol in jefaturas
        ]
    acceso_ventas = evaluar_autorizacion(
        usuario=usuario,
        accion="VENTAS.MODULO.VER",
        _pila=pila,
    )
    if (
        acceso_ventas.permitido
        and usuario.has_perm("ventas.gestionar_site_surveys")
    ):
        return [
            FuentePermiso(
                TipoFuentePermiso.PERMISO_DJANGO,
                "ventas.gestionar_site_surveys",
            )
        ]
    return []


def _fuentes_logs(usuario, perfil, roles, modulo, campo, pila):
    if perfil and getattr(perfil, "trabajador", None) is not None:
        if not perfil.trabajador.activo:
            return [], "TRABAJADOR_INACTIVO"
    fuentes = _fuentes_matriz(
        perfil=perfil, roles=roles, modulo=modulo, campo=campo,
    )
    roles_direccion = [rol for rol in roles if rol.area == "DIRECCION"]
    if roles_direccion:
        acceso_direccion = evaluar_autorizacion(
            usuario=usuario,
            accion="DIRECCION.MODULO.VER",
            _pila=pila,
        )
        if acceso_direccion.permitido:
            fuentes.extend(
                FuentePermiso(
                    TipoFuentePermiso.POLITICA_INSTITUCIONAL,
                    rol.clave,
                    "DIRECCION_VIGENTE",
                )
                for rol in roles_direccion
            )
    return fuentes, None


def evaluar_autorizacion(*, usuario, accion, objeto=None, contexto=None, _pila=()):
    """Evalúa sin escribir y explica concesión, prerrequisitos y alcance."""
    definicion = obtener_accion_canonica(accion)
    clave = str(accion or "").strip().upper()
    if definicion is None:
        return _decision(clave, EstadoDecision.DENEGADA, "ACCION_NO_REGISTRADA")
    if clave in _pila:
        return _decision(clave, EstadoDecision.DENEGADA, "CICLO_DE_PRERREQUISITOS")
    pila = (*_pila, clave)

    if not usuario or not getattr(usuario, "is_authenticated", False):
        return _decision(clave, EstadoDecision.DENEGADA, "USUARIO_NO_AUTENTICADO")
    if not getattr(usuario, "is_active", False):
        return _decision(clave, EstadoDecision.DENEGADA, "USUARIO_INACTIVO")

    modulo = ModuloSistema.objects.filter(clave=definicion.modulo).first()
    if modulo is None:
        return _decision(clave, EstadoDecision.DENEGADA, "MODULO_NO_REGISTRADO")
    if not modulo.activo:
        return _decision(clave, EstadoDecision.DENEGADA, "MODULO_INACTIVO")

    perfil = _perfil_usuario(usuario)
    if not getattr(usuario, "is_superuser", False):
        if perfil is None:
            return _decision(clave, EstadoDecision.DENEGADA, "PERFIL_INSTITUCIONAL_AUSENTE")
        if not perfil.activo:
            return _decision(clave, EstadoDecision.DENEGADA, "PERFIL_INACTIVO")
    roles = roles_efectivos_perfil(perfil) if perfil else ()
    roles_clave = tuple(rol.clave for rol in roles)

    if getattr(usuario, "is_superuser", False):
        fuentes = [
            FuentePermiso(
                TipoFuentePermiso.SUPERUSUARIO_TECNICO,
                f"USUARIO:{usuario.pk}",
            )
        ]
    elif definicion.mecanismo is MecanismoConcesion.DJANGO_O_JEFATURA_VENTAS:
        fuentes = _fuentes_site_survey(usuario, roles, pila)
    elif definicion.mecanismo is MecanismoConcesion.MATRIZ_O_DIRECCION_LOGS:
        fuentes, restriccion = _fuentes_logs(
            usuario, perfil, roles, modulo, definicion.campo_heredado, pila,
        )
        if restriccion:
            return _decision(
                clave,
                EstadoDecision.DENEGADA,
                restriccion,
                roles_efectivos=roles_clave,
                restriccion_institucional=restriccion,
            )
    else:
        fuentes = _fuentes_matriz(
            perfil=perfil,
            roles=roles,
            modulo=modulo,
            campo=definicion.campo_heredado,
        )

    if not fuentes:
        return _decision(
            clave,
            EstadoDecision.DENEGADA,
            "SIN_CONCESION",
            roles_efectivos=roles_clave,
            adaptaciones_pendientes=definicion.adaptaciones_pendientes,
        )

    faltantes = []
    for prerrequisito in definicion.prerrequisitos:
        decision_previa = evaluar_autorizacion(
            usuario=usuario,
            accion=prerrequisito,
            objeto=objeto,
            contexto=contexto,
            _pila=pila,
        )
        if not decision_previa.permitido:
            faltantes.append(prerrequisito)
    if faltantes:
        return _decision(
            clave,
            EstadoDecision.DENEGADA,
            "PRERREQUISITO_FALTANTE",
            fuentes=tuple(fuentes),
            roles_efectivos=roles_clave,
            prerrequisitos_faltantes=tuple(faltantes),
            adaptaciones_pendientes=definicion.adaptaciones_pendientes,
        )

    politicas_evaluadas = []
    ctx_politica = ContextoPolitica(
        usuario=usuario,
        perfil=perfil,
        roles=roles,
        objeto=objeto,
        contexto=dict(contexto or {}),
    )
    for politica in definicion.politicas:
        resultado = evaluar_politica(politica, ctx_politica)
        politicas_evaluadas.append(politica)
        if resultado.estado is EstadoPolitica.REQUIERE_CONTEXTO:
            return _decision(
                clave,
                EstadoDecision.REQUIERE_CONTEXTO,
                resultado.motivo,
                fuentes=tuple(fuentes),
                roles_efectivos=roles_clave,
                politicas_evaluadas=tuple(politicas_evaluadas),
                alcance=EstadoAlcance.PENDIENTE,
                restriccion_institucional=politica,
                adaptaciones_pendientes=definicion.adaptaciones_pendientes,
            )
        if resultado.estado is EstadoPolitica.DENIEGA:
            return _decision(
                clave,
                EstadoDecision.DENEGADA,
                resultado.motivo,
                fuentes=tuple(fuentes),
                roles_efectivos=roles_clave,
                politicas_evaluadas=tuple(politicas_evaluadas),
                alcance=EstadoAlcance.DENEGADO,
                restriccion_institucional=politica,
                adaptaciones_pendientes=definicion.adaptaciones_pendientes,
            )

    alcance = (
        EstadoAlcance.VALIDADO
        if definicion.politicas
        else EstadoAlcance.NO_APLICA
    )
    return _decision(
        clave,
        EstadoDecision.PERMITIDA,
        "AUTORIZACION_COMPLETA",
        fuentes=tuple(fuentes),
        roles_efectivos=roles_clave,
        politicas_evaluadas=tuple(politicas_evaluadas),
        alcance=alcance,
        adaptaciones_pendientes=definicion.adaptaciones_pendientes,
    )
