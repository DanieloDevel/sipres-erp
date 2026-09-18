from django.contrib.auth import get_user_model
import unicodedata

from apps.sistema.models import PerfilUsuarioSistema, RolSistema


User = get_user_model()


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


def obtener_cotizadores_ventas():
    ids = perfiles_ventas_activos().exclude(
        rol__jerarquia=RolSistema.Jerarquia.JEFE_AREA,
    ).values_list("usuario_id", flat=True)
    return User.objects.filter(pk__in=ids).order_by("first_name", "last_name", "username")


def _normalizar_nombre(valor):
    valor = unicodedata.normalize("NFKD", str(valor or ""))
    return " ".join(valor.encode("ascii", "ignore").decode().lower().split())


def resolver_cotizador_por_nombre(nombre):
    buscado = _normalizar_nombre(nombre)
    if not buscado:
        return None
    coincidencias = []
    for usuario in obtener_cotizadores_ventas():
        nombres = {
            _normalizar_nombre(usuario.get_full_name()),
            _normalizar_nombre(usuario.username),
        }
        trabajador = getattr(usuario, "trabajador_profile", None)
        if trabajador:
            nombres.add(_normalizar_nombre(trabajador.nombre_completo))
        if buscado in nombres:
            coincidencias.append(usuario)
    return coincidencias[0] if len(coincidencias) == 1 else None
