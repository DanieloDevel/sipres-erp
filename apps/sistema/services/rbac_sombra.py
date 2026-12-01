"""Comparación controlada entre el RBAC heredado y el núcleo unificado.

Este módulo no participa en peticiones HTTP. Sus funciones son explícitas,
de solo lectura y conservan separados el permiso base, la política
institucional y el alcance sobre objetos.
"""

from dataclasses import dataclass
from enum import Enum

from .permisos_service import usuario_tiene_permiso, usuario_puede_ver_logs_operativos
from .rbac_autorizacion import (
    DecisionAutorizacion,
    TipoFuentePermiso,
    evaluar_autorizacion,
)
from .rbac_catalogo import (
    EstadoFuncionalAccion,
    P_CONSULTA_GLOBAL_PREFACTURA,
    P_EDICION_PREFACTURA,
    P_FACTURADOR_VENTAS,
    P_REASIGNACION_PREFACTURA,
    P_REPRESENTANTE_LEGAL,
    SensibilidadAccion,
    acciones_especificas,
    obtener_accion_canonica,
)


class NivelAutorizacion(str, Enum):
    PERMISO_BASE = "PERMISO_BASE"
    POLITICA_INSTITUCIONAL = "POLITICA_INSTITUCIONAL"
    ALCANCE_OBJETO = "ALCANCE_OBJETO"


class EstadoComparacion(str, Enum):
    EQUIVALENTE = "EQUIVALENTE"
    CAMBIO_INSTITUCIONAL_PREVISTO = "CAMBIO_INSTITUCIONAL_PREVISTO"
    REGRESION_POTENCIAL = "REGRESION_POTENCIAL"
    CONTEXTO_INSUFICIENTE = "CONTEXTO_INSUFICIENTE"
    ADAPTADOR_PENDIENTE = "ADAPTADOR_PENDIENTE"
    NO_COMPARABLE = "NO_COMPARABLE"

    # Alias temporales para diagnósticos y pruebas creados durante RBAC-01.
    COINCIDE = "EQUIVALENTE"
    DIFIERE = "REGRESION_POTENCIAL"
    REQUIERE_CONTEXTO = "CONTEXTO_INSUFICIENTE"


class RiesgoIntegracion(str, Enum):
    BAJO = "BAJO"
    MEDIO = "MEDIO"
    ALTO = "ALTO"


class PreparacionMigracion(str, Enum):
    CANDIDATA_PILOTO = "CANDIDATA_PILOTO"
    REQUIERE_VALIDACION = "REQUIERE_VALIDACION"
    NO_PREPARADA = "NO_PREPARADA"


@dataclass(frozen=True, slots=True)
class DecisionHeredada:
    permitido: bool | None
    completa: bool
    motivo: str
    niveles_cubiertos: tuple[NivelAutorizacion, ...] = (
        NivelAutorizacion.PERMISO_BASE,
    )


@dataclass(frozen=True, slots=True)
class ComparacionAutorizacion:
    accion: str
    heredada: DecisionHeredada
    nueva: DecisionAutorizacion
    estado: EstadoComparacion
    motivo: str
    niveles_nuevos: tuple[NivelAutorizacion, ...] = ()
    permiso_base_heredado: bool | None = None
    permiso_base_nuevo: bool | None = None

    @property
    def coincide(self):
        if self.estado is EstadoComparacion.EQUIVALENTE:
            return True
        if self.estado in {
            EstadoComparacion.CAMBIO_INSTITUCIONAL_PREVISTO,
            EstadoComparacion.REGRESION_POTENCIAL,
        }:
            return False
        return None

    @property
    def permiso_base_equivalente(self):
        if self.permiso_base_heredado is None or self.permiso_base_nuevo is None:
            return None
        return self.permiso_base_heredado == self.permiso_base_nuevo


@dataclass(frozen=True, slots=True)
class CoberturaAccion:
    accion: str
    mecanismo_heredado: str
    politicas: tuple[str, ...]
    niveles_nuevos: tuple[NivelAutorizacion, ...]
    niveles_heredados: tuple[NivelAutorizacion, ...]
    cobertura_automatizada: bool
    riesgo: RiesgoIntegracion
    preparacion: PreparacionMigracion
    adaptaciones_pendientes: tuple[str, ...]


POLITICAS_DE_ALCANCE = {
    P_EDICION_PREFACTURA,
    P_REASIGNACION_PREFACTURA,
}

POLITICAS_INSTITUCIONALES = {
    P_REPRESENTANTE_LEGAL,
    P_FACTURADOR_VENTAS,
    P_CONSULTA_GLOBAL_PREFACTURA,
    P_REASIGNACION_PREFACTURA,
}

RESTRICCIONES_INSTITUCIONALES_APROBADAS = {
    P_REPRESENTANTE_LEGAL,
    P_FACTURADOR_VENTAS,
    P_CONSULTA_GLOBAL_PREFACTURA,
    P_REASIGNACION_PREFACTURA,
}

MOTIVOS_CAMBIO_INSTITUCIONAL = {
    "REQUIERE_REPRESENTANTE_LEGAL",
    "REQUIERE_FUNCION_VENTAS",
    "FUNCION_INSTITUCIONAL_INSUFICIENTE",
    "REQUIERE_JEFATURA_COMPETENTE",
}


def _niveles_site_survey_nuevo(decision):
    if decision is None:
        return (
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
        )
    tipos = {fuente.tipo for fuente in decision.fuentes}
    if TipoFuentePermiso.PERMISO_DJANGO in tipos:
        return (NivelAutorizacion.PERMISO_BASE,)
    if TipoFuentePermiso.POLITICA_INSTITUCIONAL in tipos:
        return (NivelAutorizacion.POLITICA_INSTITUCIONAL,)
    # Una denegación significa que se descartaron ambas vías. El bypass
    # técnico se mantiene deliberadamente no equiparado con una sola vía.
    return (
        NivelAutorizacion.PERMISO_BASE,
        NivelAutorizacion.POLITICA_INSTITUCIONAL,
    )


def _niveles_nuevos(definicion, decision=None):
    if definicion.clave == "VENTAS.SITE_SURVEY.GESTIONAR":
        return _niveles_site_survey_nuevo(decision)
    niveles = [NivelAutorizacion.PERMISO_BASE]
    if any(politica in POLITICAS_INSTITUCIONALES for politica in definicion.politicas):
        niveles.append(NivelAutorizacion.POLITICA_INSTITUCIONAL)
    if any(politica in POLITICAS_DE_ALCANCE for politica in definicion.politicas):
        niveles.append(NivelAutorizacion.ALCANCE_OBJETO)
    return tuple(niveles)


def _pendiente(motivo, *niveles):
    return DecisionHeredada(
        permitido=None,
        completa=False,
        motivo=motivo,
        niveles_cubiertos=tuple(niveles) or (NivelAutorizacion.PERMISO_BASE,),
    )


def _decision_heredada(permitido, motivo, *niveles):
    return DecisionHeredada(
        permitido=bool(permitido),
        completa=True,
        motivo=motivo,
        niveles_cubiertos=tuple(niveles) or (NivelAutorizacion.PERMISO_BASE,),
    )


def _evaluar_finanzas(usuario, clave, objeto, contexto):
    from apps.finanzas.services.emisores import (
        puede_administrar_configuracion,
        puede_administrar_emisores,
    )
    from apps.finanzas.services.permisos_prefacturas import (
        AlcanceConsultaPrefacturas,
        alcance_consulta_prefacturas,
        puede_confirmar_envio_prefactura,
        puede_crear_prefactura,
        puede_editar_prefactura,
        puede_reasignar_prefactura,
        puede_registrar_aceptacion_prefactura,
    )

    if clave == "FINANZAS.EMISOR.ADMINISTRAR":
        return _decision_heredada(
            puede_administrar_emisores(usuario),
            "EVALUADOR_DOMINIO_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
        )
    if clave == "FINANZAS.CONFIGURACION_FISCAL.ADMINISTRAR":
        return _decision_heredada(
            puede_administrar_configuracion(usuario),
            "EVALUADOR_DOMINIO_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
        )
    if clave == "FINANZAS.PREFACTURA.CREAR":
        return _decision_heredada(
            puede_crear_prefactura(usuario),
            "EVALUADOR_BASE_PREFACTURA_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
        )
    if clave == "FINANZAS.PREFACTURA.CONSULTAR_GLOBAL":
        return _decision_heredada(
            alcance_consulta_prefacturas(usuario) is AlcanceConsultaPrefacturas.TODAS,
            "EVALUADOR_DOMINIO_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
        )
    if clave == "FINANZAS.PREFACTURA.CONFIRMAR_ENVIO":
        return _decision_heredada(
            puede_confirmar_envio_prefactura(usuario),
            "EVALUADOR_BASE_PREFACTURA_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
        )
    if clave == "FINANZAS.PREFACTURA.REGISTRAR_ACEPTACION":
        return _decision_heredada(
            puede_registrar_aceptacion_prefactura(usuario),
            "EVALUADOR_BASE_PREFACTURA_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
        )
    if clave == "FINANZAS.PREFACTURA.REASIGNAR":
        area = (contexto or {}).get("area")
        if area is None and objeto is not None:
            area = getattr(objeto, "area_competente", None)
        if area is None:
            return _pendiente(
                "REQUIERE_AREA_COMPETENTE",
                NivelAutorizacion.PERMISO_BASE,
                NivelAutorizacion.POLITICA_INSTITUCIONAL,
                NivelAutorizacion.ALCANCE_OBJETO,
            )
        return _decision_heredada(
            puede_reasignar_prefactura(usuario, area=area),
            "EVALUADOR_DOMINIO_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
            NivelAutorizacion.ALCANCE_OBJETO,
        )
    if clave == "FINANZAS.PREFACTURA.EDITAR":
        if objeto is None:
            return _pendiente(
                "REQUIERE_PREFACTURA",
                NivelAutorizacion.PERMISO_BASE,
                NivelAutorizacion.ALCANCE_OBJETO,
            )
        if not hasattr(objeto, "responsable_id") or not hasattr(objeto, "estado"):
            return _pendiente(
                "OBJETO_SIN_ATRIBUTOS_DE_ALCANCE",
                NivelAutorizacion.PERMISO_BASE,
                NivelAutorizacion.ALCANCE_OBJETO,
            )
        return _decision_heredada(
            puede_editar_prefactura(usuario)
            and objeto.responsable_id == getattr(usuario, "pk", None)
            and objeto.estado == "BORRADOR",
            "EVALUADOR_DOMINIO_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.ALCANCE_OBJETO,
        )
    return None


def evaluar_mecanismo_heredado(*, usuario, accion, objeto=None, contexto=None):
    definicion = obtener_accion_canonica(accion)
    if definicion is None:
        return DecisionHeredada(None, False, "ACCION_NO_MAPEADA", ())
    clave = definicion.clave
    if clave.startswith("FINANZAS.") and clave != "FINANZAS.MODULO.VER":
        resultado = _evaluar_finanzas(usuario, clave, objeto, contexto)
        if resultado is not None:
            return resultado
    if clave == "VENTAS.SITE_SURVEY.GESTIONAR":
        from apps.ventas.services.bandeja_cotizador import (
            es_coordinacion_ventas,
            puede_gestionar_site_surveys,
        )
        if es_coordinacion_ventas(usuario):
            niveles = (NivelAutorizacion.POLITICA_INSTITUCIONAL,)
        elif (
            usuario_tiene_permiso(usuario, "VENTAS", "ver")
            and usuario.has_perm("ventas.gestionar_site_surveys")
        ):
            niveles = (NivelAutorizacion.PERMISO_BASE,)
        else:
            niveles = (
                NivelAutorizacion.PERMISO_BASE,
                NivelAutorizacion.POLITICA_INSTITUCIONAL,
            )
        return _decision_heredada(
            puede_gestionar_site_surveys(usuario),
            "SERVICIO_SITE_SURVEYS_ACTUAL",
            *niveles,
        )
    if clave == "SISTEMA.LOG_OPERATIVO.VER":
        return _decision_heredada(
            usuario_puede_ver_logs_operativos(usuario),
            "SERVICIO_LOGS_ACTUAL",
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
        )
    if definicion.accion_heredada is None:
        return DecisionHeredada(None, False, "SIN_EVALUADOR_HEREDADO", ())
    return _decision_heredada(
        usuario_tiene_permiso(
            usuario, definicion.modulo, definicion.accion_heredada
        ),
        "USUARIO_TIENE_PERMISO_ACTUAL",
        NivelAutorizacion.PERMISO_BASE,
    )


def _permiso_base_heredado(usuario, definicion):
    if definicion.clave == "VENTAS.SITE_SURVEY.GESTIONAR":
        return bool(
            usuario_tiene_permiso(usuario, "VENTAS", "ver")
            and usuario.has_perm("ventas.gestionar_site_surveys")
        )
    if definicion.accion_heredada is None:
        return None
    return usuario_tiene_permiso(
        usuario,
        definicion.modulo,
        definicion.accion_heredada,
    )


def _permiso_base_nuevo(decision, definicion):
    if definicion.clave == "VENTAS.SITE_SURVEY.GESTIONAR":
        tipos = {fuente.tipo for fuente in decision.fuentes}
        if TipoFuentePermiso.PERMISO_DJANGO in tipos:
            return True
        if tipos & {
            TipoFuentePermiso.POLITICA_INSTITUCIONAL,
            TipoFuentePermiso.SUPERUSUARIO_TECNICO,
        }:
            return None
        return False
    return bool(decision.fuentes) and not decision.prerrequisitos_faltantes


def _es_cambio_institucional_previsto(decision_heredada, decision_nueva):
    return bool(
        decision_heredada.permitido
        and not decision_nueva.permitido
        and (
            decision_nueva.motivo in MOTIVOS_CAMBIO_INSTITUCIONAL
            or decision_nueva.restriccion_institucional
            in RESTRICCIONES_INSTITUCIONALES_APROBADAS
        )
    )


def comparar_autorizacion(*, usuario, accion, objeto=None, contexto=None):
    definicion = obtener_accion_canonica(accion)
    nueva = evaluar_autorizacion(
        usuario=usuario,
        accion=accion,
        objeto=objeto,
        contexto=contexto,
    )
    heredada = evaluar_mecanismo_heredado(
        usuario=usuario,
        accion=accion,
        objeto=objeto,
        contexto=contexto,
    )
    niveles_nuevos = _niveles_nuevos(definicion, nueva) if definicion else ()
    base_heredada = (
        _permiso_base_heredado(usuario, definicion) if definicion else None
    )
    base_nueva = _permiso_base_nuevo(nueva, definicion) if definicion else None
    comunes = {
        "accion": nueva.accion,
        "heredada": heredada,
        "nueva": nueva,
        "niveles_nuevos": niveles_nuevos,
        "permiso_base_heredado": base_heredada,
        "permiso_base_nuevo": base_nueva,
    }

    if heredada.motivo in {"ACCION_NO_MAPEADA", "SIN_EVALUADOR_HEREDADO"}:
        return ComparacionAutorizacion(
            **comunes,
            estado=EstadoComparacion.NO_COMPARABLE,
            motivo=heredada.motivo,
        )
    if not heredada.completa or not nueva.completa:
        return ComparacionAutorizacion(
            **comunes,
            estado=EstadoComparacion.CONTEXTO_INSUFICIENTE,
            motivo="COMPARACION_INCOMPLETA_POR_CONTEXTO",
        )
    if definicion and definicion.adaptaciones_pendientes:
        return ComparacionAutorizacion(
            **comunes,
            estado=EstadoComparacion.ADAPTADOR_PENDIENTE,
            motivo="POLITICA_RELEVANTE_SIN_ADAPTADOR_COMPLETO",
        )
    if heredada.permitido != nueva.permitido:
        cambio_previsto = _es_cambio_institucional_previsto(heredada, nueva)
        return ComparacionAutorizacion(
            **comunes,
            estado=(
                EstadoComparacion.CAMBIO_INSTITUCIONAL_PREVISTO
                if cambio_previsto
                else EstadoComparacion.REGRESION_POTENCIAL
            ),
            motivo=(
                "RESTRICCION_INSTITUCIONAL_APROBADA_NO_ACTIVA"
                if cambio_previsto
                else "RESULTADOS_DIFERENTES_REQUIEREN_INVESTIGACION"
            ),
        )
    if set(heredada.niveles_cubiertos) != set(niveles_nuevos):
        return ComparacionAutorizacion(
            **comunes,
            estado=EstadoComparacion.NO_COMPARABLE,
            motivo="RESULTADO_IGUAL_EN_NIVELES_DE_AUTORIZACION_DISTINTOS",
        )
    return ComparacionAutorizacion(
        **comunes,
        estado=EstadoComparacion.EQUIVALENTE,
        motivo="RESULTADOS_Y_NIVELES_EQUIVALENTES",
    )


def _niveles_heredados_estimados(definicion):
    if definicion.clave in {
        "FINANZAS.EMISOR.ADMINISTRAR",
        "FINANZAS.CONFIGURACION_FISCAL.ADMINISTRAR",
        "FINANZAS.PREFACTURA.CONSULTAR_GLOBAL",
        "SISTEMA.LOG_OPERATIVO.VER",
        "VENTAS.SITE_SURVEY.GESTIONAR",
    }:
        return (
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
        )
    if definicion.clave == "FINANZAS.PREFACTURA.EDITAR":
        return (
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.ALCANCE_OBJETO,
        )
    if definicion.clave == "FINANZAS.PREFACTURA.REASIGNAR":
        return (
            NivelAutorizacion.PERMISO_BASE,
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
            NivelAutorizacion.ALCANCE_OBJETO,
        )
    return (NivelAutorizacion.PERMISO_BASE,)


def _riesgo_y_preparacion(definicion):
    if (
        definicion.estado_funcional is EstadoFuncionalAccion.PREPARADA
        or definicion.adaptaciones_pendientes
    ):
        return RiesgoIntegracion.ALTO, PreparacionMigracion.NO_PREPARADA
    if (
        definicion.sensibilidad is SensibilidadAccion.ORDINARIA
        and definicion.recurso == "MODULO"
        and definicion.operacion == "VER"
    ):
        return RiesgoIntegracion.BAJO, PreparacionMigracion.CANDIDATA_PILOTO
    if definicion.sensibilidad in {
        SensibilidadAccion.SENSIBLE,
        SensibilidadAccion.CRITICA_INSTITUCIONAL,
    }:
        return RiesgoIntegracion.ALTO, PreparacionMigracion.REQUIERE_VALIDACION
    return RiesgoIntegracion.MEDIO, PreparacionMigracion.REQUIERE_VALIDACION


def construir_matriz_cobertura(modulos=()):
    """Devuelve metadatos de cobertura; no consulta ni modifica la base."""
    definiciones = []
    for modulo in tuple(dict.fromkeys(str(item).strip().upper() for item in modulos)):
        for operacion in ("VER", "CREAR", "EDITAR", "ELIMINAR", "AUTORIZAR", "ENVIAR"):
            definicion = obtener_accion_canonica(f"{modulo}.MODULO.{operacion}")
            if definicion:
                definiciones.append(definicion)
    definiciones.extend(acciones_especificas())

    filas = []
    for definicion in {item.clave: item for item in definiciones}.values():
        riesgo, preparacion = _riesgo_y_preparacion(definicion)
        filas.append(CoberturaAccion(
            accion=definicion.clave,
            mecanismo_heredado=(
                definicion.mecanismo.value
                if definicion.accion_heredada is None
                else definicion.accion_heredada
            ),
            politicas=definicion.politicas,
            niveles_nuevos=_niveles_nuevos(definicion),
            niveles_heredados=_niveles_heredados_estimados(definicion),
            cobertura_automatizada=True,
            riesgo=riesgo,
            preparacion=preparacion,
            adaptaciones_pendientes=definicion.adaptaciones_pendientes,
        ))
    return tuple(sorted(filas, key=lambda fila: fila.accion))
