from dataclasses import dataclass
import unicodedata

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.recursos_humanos.models import PersonalExterno, Trabajador
from apps.recursos_humanos.services.personas_operativas_service import estado_vigencia_operativa
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso


User = get_user_model()


@dataclass(frozen=True)
class ResolucionCotizador:
    usuario: object | None
    estado: str


def perfiles_ventas_activos():
    return PerfilUsuarioSistema.objects.filter(
        activo=True,
        usuario__is_active=True,
        rol__activo=True,
        rol__area=RolSistema.AreaSistema.VENTAS,
    ).select_related("usuario", "rol", "trabajador")


def obtener_responsable_ventas_fijo():
    perfiles = perfiles_ventas_activos().filter(
        rol__jerarquia=RolSistema.Jerarquia.JEFE_AREA,
    )
    return perfiles.first().usuario if perfiles.count() == 1 else None


def _trabajador_vigente(trabajador):
    return bool(
        trabajador
        and trabajador.activo
        and trabajador.fecha_baja is None
        and trabajador.estado_laboral
        not in {Trabajador.EstadoLaboral.BAJA, Trabajador.EstadoLaboral.FINIQUITADO}
    )


def _externo_vigente(externo):
    hoy = timezone.localdate()
    return bool(
        externo
        and externo.estado == PersonalExterno.Estado.ACTIVO
        and externo.fecha_inicio <= hoy
        and (externo.fecha_termino is None or externo.fecha_termino >= hoy)
    )


def _identidad_cotizador_vigente(usuario):
    """Valida orígenes vinculados sin exigir que toda cuenta tenga trabajador."""
    perfil = getattr(usuario, "perfil_sistema", None)
    if not perfil or not perfil.activo:
        return False

    trabajador_perfil = perfil.trabajador
    trabajador_usuario = getattr(usuario, "trabajador_profile", None)
    externo_usuario = getattr(usuario, "personal_externo", None)
    persona = getattr(usuario, "persona_operativa", None)

    if trabajador_perfil or trabajador_usuario:
        if not trabajador_perfil or not trabajador_usuario:
            return False
        if trabajador_perfil.pk != trabajador_usuario.pk:
            return False
        if trabajador_perfil.usuario_id != usuario.pk:
            return False

    if persona:
        if persona.usuario_id != usuario.pk or not estado_vigencia_operativa(persona).vigente:
            return False
        if trabajador_perfil and persona.trabajador_id != trabajador_perfil.pk:
            return False
        if externo_usuario and persona.personal_externo_id != externo_usuario.pk:
            return False
        return True

    if trabajador_perfil and externo_usuario:
        return False
    if trabajador_perfil:
        return _trabajador_vigente(trabajador_perfil)
    if externo_usuario:
        return _externo_vigente(externo_usuario)
    return True


def obtener_cotizadores_ventas():
    """Usuarios con autorización efectiva VENTAS/crear e identidad vigente."""
    candidatos = (
        User.objects.filter(is_active=True, perfil_sistema__activo=True)
        .select_related(
            "perfil_sistema__rol", "perfil_sistema__trabajador",
            "trabajador_profile", "personal_externo",
            "persona_operativa__trabajador", "persona_operativa__personal_externo",
        )
        .prefetch_related("perfil_sistema__roles_adicionales")
        .order_by("first_name", "last_name", "username")
    )
    ids = [
        usuario.pk
        for usuario in candidatos
        if usuario_tiene_permiso(usuario, "VENTAS", "crear")
        and _identidad_cotizador_vigente(usuario)
    ]
    return User.objects.filter(pk__in=ids).order_by("first_name", "last_name", "username")


def _normalizar_nombre(valor):
    valor = unicodedata.normalize("NFKD", str(valor or ""))
    return " ".join(valor.encode("ascii", "ignore").decode().lower().split())


def _nombres_identidad_cotizador(usuario):
    nombres = {
        _normalizar_nombre(usuario.get_full_name()),
        _normalizar_nombre(usuario.username),
    }
    perfil = getattr(usuario, "perfil_sistema", None)
    trabajador = getattr(perfil, "trabajador", None) if perfil else None
    externo = getattr(usuario, "personal_externo", None)
    persona = getattr(usuario, "persona_operativa", None)
    for origen in (trabajador, externo, persona):
        if origen:
            nombres.add(_normalizar_nombre(origen.nombre_completo))
    nombres.discard("")
    return nombres


def resolver_cotizador_por_nombre_detallado(nombre, queryset=None):
    buscado = _normalizar_nombre(nombre)
    if not buscado:
        return ResolucionCotizador(None, "SIN_NOMBRE")
    coincidencias = [
        usuario
        for usuario in (queryset if queryset is not None else obtener_cotizadores_ventas())
        if buscado in _nombres_identidad_cotizador(usuario)
    ]
    if len(coincidencias) == 1:
        return ResolucionCotizador(coincidencias[0], "COINCIDENCIA_EXACTA")
    if len(coincidencias) > 1:
        return ResolucionCotizador(None, "AMBIGUO")
    return ResolucionCotizador(None, "NO_ENCONTRADO")


def resolver_cotizador_por_nombre(nombre):
    return resolver_cotizador_por_nombre_detallado(nombre).usuario
