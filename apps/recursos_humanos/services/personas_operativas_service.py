from dataclasses import dataclass
from typing import Iterable

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.recursos_humanos.models import PersonalExterno, PersonaOperativa, Trabajador


class ErrorIdentidadOperativa(ValueError):
    pass


class IdentidadOperativaAmbigua(ErrorIdentidadOperativa):
    pass


@dataclass(frozen=True)
class EstadoVigenciaOperativa:
    vigente: bool
    trabajador_vigente: bool
    externo_vigente: bool
    motivos: tuple[str, ...]


@dataclass(frozen=True)
class RepresentacionPersonaOperativa:
    clave: str
    nombre: str
    tipo: str
    empresa: str
    area: str
    puesto: str
    vigente: bool


@dataclass(frozen=True)
class CasoVinculacionOperativa:
    origen_tipo: str
    origen_id: int
    estado: str
    motivo: str
    persona_operativa_id: int | None = None


@dataclass(frozen=True)
class ResultadoBackfillPersonasOperativas:
    revisados: int
    existentes: int
    vinculables: int
    creados: int
    revision_manual: int
    conflictos: int


class BackfillPersonasOperativasBloqueado(ErrorIdentidadOperativa):
    """Impide cualquier escritura cuando el plan no es inequívoco."""


def _persona_relacionada(objeto):
    try:
        return objeto.identidad_operativa
    except ObjectDoesNotExist:
        return None


def _resolver_candidatos(candidatos: Iterable[PersonaOperativa], requerida=True):
    personas = {persona.pk: persona for persona in candidatos if persona is not None}
    if len(personas) > 1:
        raise IdentidadOperativaAmbigua(
            "Las relaciones consultadas corresponden a identidades operativas diferentes."
        )
    persona = next(iter(personas.values()), None)
    if requerida and persona is None:
        raise ErrorIdentidadOperativa("La persona todavía no tiene identidad operativa.")
    if persona:
        persona.full_clean()
    return persona


def resolver_desde_trabajador(trabajador, *, requerida=True):
    return _resolver_candidatos([_persona_relacionada(trabajador)], requerida=requerida)


def resolver_desde_personal_externo(personal_externo, *, requerida=True):
    return _resolver_candidatos([_persona_relacionada(personal_externo)], requerida=requerida)


def resolver_desde_usuario(usuario, *, requerida=True):
    candidatos = []
    try:
        candidatos.append(usuario.persona_operativa)
    except ObjectDoesNotExist:
        pass
    try:
        candidatos.append(_persona_relacionada(usuario.trabajador_profile))
    except ObjectDoesNotExist:
        pass
    try:
        candidatos.append(_persona_relacionada(usuario.personal_externo))
    except ObjectDoesNotExist:
        pass
    try:
        perfil = usuario.perfil_sistema
    except ObjectDoesNotExist:
        perfil = None
    if perfil and perfil.trabajador_id:
        candidatos.append(_persona_relacionada(perfil.trabajador))
    return _resolver_candidatos(candidatos, requerida=requerida)


def crear_identidad_multiple_confirmada(
    *, trabajador, personal_externo, usuario, confirmada_por, motivo
):
    """Crea una unión explícita; nunca intenta inferirla mediante nombres."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError({"motivo": "Documenta el motivo de la vinculación."})
    with transaction.atomic():
        persona = PersonaOperativa(
            trabajador=trabajador,
            personal_externo=personal_externo,
            usuario=usuario,
            vinculada_por=confirmada_por,
            vinculacion_multiple_confirmada=True,
            vinculacion_confirmada_por=confirmada_por,
            fecha_confirmacion_vinculacion=timezone.now(),
            metadatos_vinculacion={"motivo": motivo, "origen": "CONFIRMACION_MANUAL"},
        )
        persona.save()
        return persona


def _trabajador_vigente(trabajador):
    return bool(
        trabajador
        and trabajador.activo
        and trabajador.estado_laboral
        not in {Trabajador.EstadoLaboral.BAJA, Trabajador.EstadoLaboral.FINIQUITADO}
        and trabajador.fecha_baja is None
    )


def _externo_vigente(personal_externo, fecha=None):
    if not personal_externo or personal_externo.estado != PersonalExterno.Estado.ACTIVO:
        return False
    fecha = fecha or timezone.localdate()
    return bool(
        personal_externo.fecha_inicio <= fecha
        and (
            personal_externo.fecha_termino is None
            or personal_externo.fecha_termino >= fecha
        )
    )


def estado_vigencia_operativa(persona, *, fecha=None):
    trabajador_vigente = _trabajador_vigente(
        persona.trabajador if persona.trabajador_id else None
    )
    externo_vigente = _externo_vigente(
        persona.personal_externo if persona.personal_externo_id else None,
        fecha=fecha,
    )
    motivos = []
    if persona.trabajador_id and not trabajador_vigente:
        motivos.append("RELACION_LABORAL_NO_VIGENTE")
    if persona.personal_externo_id and not externo_vigente:
        motivos.append("RELACION_EXTERNA_NO_VIGENTE")
    return EstadoVigenciaOperativa(
        vigente=trabajador_vigente or externo_vigente,
        trabajador_vigente=trabajador_vigente,
        externo_vigente=externo_vigente,
        motivos=tuple(motivos),
    )


def roles_efectivos_persona(persona):
    """Roles existentes; consultar esta función nunca concede permisos."""
    if not persona.usuario_id or not persona.usuario.is_active:
        return ()
    try:
        perfil = persona.usuario.perfil_sistema
    except ObjectDoesNotExist:
        return ()
    if not perfil.activo:
        return ()
    roles = []
    if perfil.rol_id and perfil.rol.activo:
        roles.append(perfil.rol)
    roles.extend(perfil.roles_adicionales.filter(activo=True).order_by("clave", "pk"))
    return tuple({rol.pk: rol for rol in roles}.values())


def representacion_publica_persona(persona, *, fecha=None):
    origen = persona.trabajador if persona.trabajador_id else persona.personal_externo
    tipos = []
    if persona.trabajador_id:
        tipos.append("TRABAJADOR")
    if persona.personal_externo_id:
        tipos.append("PERSONAL_EXTERNO")
    vigencia = estado_vigencia_operativa(persona, fecha=fecha)
    return RepresentacionPersonaOperativa(
        clave=str(persona.clave),
        nombre=persona.nombre_completo,
        tipo="+".join(tipos),
        empresa=getattr(getattr(origen, "empresa", None), "nombre_comercial", "") or "",
        area=getattr(getattr(origen, "area", None), "nombre", "") or "",
        puesto=getattr(getattr(origen, "puesto", None), "nombre", "") or "",
        vigente=vigencia.vigente,
    )


def _usuarios_trabajador(trabajador):
    ids = set()
    if trabajador.usuario_id:
        ids.add(trabajador.usuario_id)
    try:
        perfil = trabajador.perfil_sistema
    except ObjectDoesNotExist:
        perfil = None
    if perfil and perfil.usuario_id:
        ids.add(perfil.usuario_id)
    return ids


def construir_plan_vinculacion_operativa():
    """Construye un plan estrictamente de lectura para un futuro backfill."""
    trabajadores = list(Trabajador.objects.select_related("usuario", "perfil_sistema"))
    externos = list(PersonalExterno.objects.select_related("usuario"))
    usuario_a_origenes = {}
    usuarios_por_origen = {}

    for trabajador in trabajadores:
        ids = _usuarios_trabajador(trabajador)
        usuarios_por_origen[("TRABAJADOR", trabajador.pk)] = ids
        for usuario_id in ids:
            usuario_a_origenes.setdefault(usuario_id, []).append(("TRABAJADOR", trabajador.pk))
    for externo in externos:
        ids = {externo.usuario_id} if externo.usuario_id else set()
        usuarios_por_origen[("PERSONAL_EXTERNO", externo.pk)] = ids
        for usuario_id in ids:
            usuario_a_origenes.setdefault(usuario_id, []).append(("PERSONAL_EXTERNO", externo.pk))

    personas_por_usuario = {
        item.usuario_id: item
        for item in PersonaOperativa.objects.exclude(usuario_id=None)
    }
    casos = []
    for tipo, objetos in (("TRABAJADOR", trabajadores), ("PERSONAL_EXTERNO", externos)):
        for objeto in objetos:
            existente = _persona_relacionada(objeto)
            if existente:
                casos.append(CasoVinculacionOperativa(
                    tipo, objeto.pk, "EXISTENTE", "El origen ya tiene identidad operativa.",
                    existente.pk,
                ))
                continue
            usuarios = usuarios_por_origen[(tipo, objeto.pk)]
            if len(usuarios) > 1:
                casos.append(CasoVinculacionOperativa(
                    tipo, objeto.pk, "CONFLICTO",
                    "El origen tiene más de una vinculación de usuario.",
                ))
                continue
            usuario_id = next(iter(usuarios), None)
            origenes_usuario = usuario_a_origenes.get(usuario_id, []) if usuario_id else []
            if usuario_id and usuario_id in personas_por_usuario:
                casos.append(CasoVinculacionOperativa(
                    tipo, objeto.pk, "CONFLICTO",
                    "La cuenta ya pertenece a otra identidad operativa.",
                    personas_por_usuario[usuario_id].pk,
                ))
            elif len(origenes_usuario) > 1:
                casos.append(CasoVinculacionOperativa(
                    tipo, objeto.pk, "REVISION_MANUAL",
                    "La cuenta aparece en más de un expediente; no se fusionará automáticamente.",
                ))
            else:
                casos.append(CasoVinculacionOperativa(
                    tipo, objeto.pk, "VINCULABLE",
                    "El origen puede vincularse inequívocamente.",
                ))
    return tuple(casos)


def _resumen_backfill(casos, *, creados=0):
    conteos = {}
    for caso in casos:
        conteos[caso.estado] = conteos.get(caso.estado, 0) + 1
    return ResultadoBackfillPersonasOperativas(
        revisados=len(casos),
        existentes=conteos.get("EXISTENTE", 0),
        vinculables=conteos.get("VINCULABLE", 0),
        creados=creados,
        revision_manual=conteos.get("REVISION_MANUAL", 0),
        conflictos=conteos.get("CONFLICTO", 0),
    )


def validar_plan_backfill_personas_operativas(casos=None):
    """Valida el plan sin escribir ni intentar resolver identidades ambiguas."""
    casos = tuple(casos if casos is not None else construir_plan_vinculacion_operativa())
    resultado = _resumen_backfill(casos)
    if resultado.revision_manual or resultado.conflictos:
        raise BackfillPersonasOperativasBloqueado(
            "Existen identidades ambiguas o inconsistentes; el lote completo fue bloqueado."
        )
    return resultado


def validar_integridad_personas_operativas():
    """Comprueba la integridad posterior sin divulgar datos personales."""
    errores = []
    personas = list(
        PersonaOperativa.objects.select_related(
            "trabajador", "personal_externo", "usuario"
        ).order_by("pk")
    )
    claves = {persona.clave for persona in personas}
    if len(claves) != len(personas):
        errores.append("Se detectaron UUID duplicados.")

    for persona in personas:
        try:
            persona.full_clean()
        except ValidationError:
            errores.append(
                f"La identidad operativa interna #{persona.pk} es inconsistente."
            )

    trabajadores_sin_identidad = Trabajador.objects.filter(
        identidad_operativa__isnull=True
    ).count()
    externos_sin_identidad = PersonalExterno.objects.filter(
        identidad_operativa__isnull=True
    ).count()
    return {
        "identidades": len(personas),
        "trabajadores_vinculados": Trabajador.objects.filter(
            identidad_operativa__isnull=False
        ).count(),
        "externos_vinculados": PersonalExterno.objects.filter(
            identidad_operativa__isnull=False
        ).count(),
        "trabajadores_sin_identidad": trabajadores_sin_identidad,
        "externos_sin_identidad": externos_sin_identidad,
        "errores": tuple(errores),
    }


def ejecutar_backfill_personas_operativas(*, actor):
    """Crea identidades simples en un único lote atómico e idempotente.

    La protección del entorno pertenece al comando de administración. Este
    servicio contiene la operación transaccional para poder probarla sobre la
    base temporal de Django sin relajar la protección de bases operativas.
    """
    if not actor or not actor.pk or not actor.is_active:
        raise BackfillPersonasOperativasBloqueado(
            "La aplicación requiere un actor activo e identificable."
        )

    try:
        with transaction.atomic():
            # Bloquear primero los orígenes hace que dos lotes concurrentes se
            # serialicen incluso cuando todavía no existe PersonaOperativa.
            list(Trabajador.objects.select_for_update().order_by("pk"))
            list(PersonalExterno.objects.select_for_update().order_by("pk"))
            list(PersonaOperativa.objects.select_for_update().order_by("pk"))

            casos = construir_plan_vinculacion_operativa()
            validar_plan_backfill_personas_operativas(casos)
            trabajadores = {
                item.pk: item
                for item in Trabajador.objects.select_related(
                    "usuario", "perfil_sistema"
                ).filter(
                    pk__in=[
                        caso.origen_id for caso in casos
                        if caso.estado == "VINCULABLE"
                        and caso.origen_tipo == "TRABAJADOR"
                    ]
                )
            }
            externos = {
                item.pk: item
                for item in PersonalExterno.objects.select_related("usuario").filter(
                    pk__in=[
                        caso.origen_id for caso in casos
                        if caso.estado == "VINCULABLE"
                        and caso.origen_tipo == "PERSONAL_EXTERNO"
                    ]
                )
            }
            creados = 0
            for caso in casos:
                if caso.estado != "VINCULABLE":
                    continue
                if caso.origen_tipo == "TRABAJADOR":
                    trabajador = trabajadores[caso.origen_id]
                    usuarios = _usuarios_trabajador(trabajador)
                    PersonaOperativa.objects.create(
                        trabajador=trabajador,
                        usuario_id=next(iter(usuarios), None),
                        vinculada_por=actor,
                        metadatos_vinculacion={
                            "origen": "BACKFILL_CONTROLADO",
                            "tipo_origen": "TRABAJADOR",
                        },
                    )
                else:
                    externo = externos[caso.origen_id]
                    PersonaOperativa.objects.create(
                        personal_externo=externo,
                        usuario_id=externo.usuario_id,
                        vinculada_por=actor,
                        metadatos_vinculacion={
                            "origen": "BACKFILL_CONTROLADO",
                            "tipo_origen": "PERSONAL_EXTERNO",
                        },
                    )
                creados += 1

            integridad = validar_integridad_personas_operativas()
            if integridad["errores"]:
                raise BackfillPersonasOperativasBloqueado(
                    "La validación posterior detectó vínculos inconsistentes."
                )
            return _resumen_backfill(casos, creados=creados)
    except IntegrityError as exc:
        raise BackfillPersonasOperativasBloqueado(
            "Una operación concurrente produjo un conflicto; se revirtió el lote."
        ) from exc
