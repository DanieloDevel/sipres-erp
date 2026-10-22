import unicodedata

from django.db.models import F, Q

from apps.recursos_humanos.models import PersonaOperativa, Trabajador
from apps.recursos_humanos.services.personas_operativas_service import (
    estado_vigencia_operativa,
    roles_efectivos_persona,
)
from apps.sistema.models import RolSistema


AREAS_TECNICAS_INSTALACION = frozenset(
    {
        RolSistema.AreaSistema.TECNICOS,
        RolSistema.AreaSistema.SOPORTE_TECNICO,
    }
)


def claves_roles_tecnicos_instalacion():
    """Claves institucionales exactas habilitadas para instalaciones."""
    return frozenset(
        RolSistema.clave_institucional(area, jerarquia)
        for area in AREAS_TECNICAS_INSTALACION
        for jerarquia, _ in RolSistema.Jerarquia.choices
    )


def roles_tecnicos_instalacion_activos():
    return RolSistema.objects.filter(
        activo=True,
        area__in=AREAS_TECNICAS_INSTALACION,
        clave__in=claves_roles_tecnicos_instalacion(),
    )


def persona_puede_ser_responsable_tecnico(persona):
    if not persona or not persona.pk or not estado_vigencia_operativa(persona).vigente:
        return False
    if not persona.usuario_id or not persona.usuario.is_active:
        return False
    claves = claves_roles_tecnicos_instalacion()
    return any(rol.clave in claves and rol.activo for rol in roles_efectivos_persona(persona))


def personas_activas_para_servicio():
    """Identidades vigentes; no concede por sí misma capacidad técnica."""
    consulta = PersonaOperativa.objects.select_related(
        "trabajador__area", "trabajador__puesto", "trabajador__empresa",
        "personal_externo__area", "personal_externo__puesto",
        "personal_externo__empresa", "usuario__perfil_sistema__rol",
    ).prefetch_related("usuario__perfil_sistema__roles_adicionales")
    return sorted(
        (persona for persona in consulta if estado_vigencia_operativa(persona).vigente),
        key=lambda persona: persona.nombre_completo.casefold(),
    )


def personas_responsables_tecnicos_activas():
    return [
        persona for persona in personas_activas_para_servicio()
        if persona_puede_ser_responsable_tecnico(persona)
    ]


def tecnicos_instaladores_activos():
    """Alias histórico del catálogo central de responsables autorizados."""
    return responsables_tecnicos_servicio_activos()


def trabajadores_activos_para_servicio():
    return (
        Trabajador.objects.select_related("area", "puesto", "perfil_sistema__usuario")
        .filter(activo=True, fecha_baja__isnull=True)
        .exclude(
            estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        )
        .order_by("apellido_paterno", "apellido_materno", "nombre")
    )


def responsables_tecnicos_servicio_activos():
    """Personal autorizado mediante roles técnicos institucionales efectivos.

    Se exige la vinculación coherente Trabajador ↔ Perfil ↔ Usuario y que las
    tres entidades estén activas. El rol puede ser principal o adicional, pero
    debe usar una clave institucional exacta de Técnicos o Soporte Técnico.
    `puede_realizar_instalaciones` se conserva como dato histórico y deja de
    ser una autorización alternativa.
    """
    claves = claves_roles_tecnicos_instalacion()
    return (
        trabajadores_activos_para_servicio()
        .filter(
            usuario__isnull=False,
            usuario__is_active=True,
            perfil_sistema__isnull=False,
            perfil_sistema__activo=True,
            perfil_sistema__usuario_id=F("usuario_id"),
        )
        .filter(
            Q(
                perfil_sistema__rol__activo=True,
                perfil_sistema__rol__clave__in=claves,
            )
            | Q(
                perfil_sistema__roles_adicionales__activo=True,
                perfil_sistema__roles_adicionales__clave__in=claves,
            )
        )
        .distinct()
    )


def trabajador_puede_ser_responsable_tecnico(trabajador):
    return bool(
        trabajador
        and trabajador.pk
        and responsables_tecnicos_servicio_activos().filter(pk=trabajador.pk).exists()
    )


def resolver_persona_instaladora(persona_id=None, nombre=None):
    candidatos = personas_responsables_tecnicos_activas()
    if persona_id:
        return next((item for item in candidatos if item.pk == int(persona_id)), None)
    buscado = _normalizar_nombre(nombre)
    coincidencias = [
        item for item in candidatos
        if _normalizar_nombre(item.nombre_completo) == buscado
    ]
    return coincidencias[0] if len(coincidencias) == 1 else None


def _normalizar_nombre(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "").strip().casefold())
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split())


def resolver_tecnico_instalador(trabajador_id=None, nombre=None):
    candidatos = responsables_tecnicos_servicio_activos()
    if trabajador_id:
        return candidatos.filter(pk=trabajador_id).first()
    buscado = _normalizar_nombre(nombre)
    coincidencias = [t for t in candidatos if _normalizar_nombre(t.nombre_completo) == buscado]
    return coincidencias[0] if len(coincidencias) == 1 else None
