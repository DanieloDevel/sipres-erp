"""SEC-03: separación entre gestión de cuentas y concesión de autoridad."""
from django.core.exceptions import PermissionDenied
from apps.sistema.models import PermisoRolModulo, PermisoUsuarioModulo
from apps.sistema.services.permisos_service import usuario_tiene_permiso, roles_efectivos_perfil
from apps.sistema.services.rbac_catalogo import MAPA_ACCIONES_HEREDADAS


def exigir_superusuario(actor):
    if not (actor.is_authenticated and actor.is_active and actor.is_superuser):
        raise PermissionDenied("La administración de privilegios requiere un superusuario autorizado.")


def _denegar():
    raise PermissionDenied("La cuenta o rol está fuera de tu alcance administrativo.")


def _actor_activo(actor):
    if not actor.is_authenticated or not actor.is_active:
        _denegar()


def _validar_roles(actor, roles):
    # Una facultad puede depender también del área o de la jerarquía, no
    # únicamente de la matriz. Exigir pertenencia al mismo rol exacto.
    propios = {r.pk for r in roles_efectivos_perfil(getattr(actor, 'perfil_sistema', None))}
    for rol in roles:
        if not rol.activo or rol.pk not in propios:
            _denegar()
        if rol.area == 'DIRECCION' or rol.jerarquia == 'JEFE_AREA':
            _denegar()
        for p in PermisoRolModulo.objects.filter(rol=rol).select_related('modulo'):
            _validar_permiso(actor, p)


def _validar_permiso(actor, p):
    for accion, campo in MAPA_ACCIONES_HEREDADAS.items():
        if not getattr(p, campo, False):
            continue
        if p.modulo.clave == 'SISTEMA' and accion != 'ver':
            _denegar()
        if not usuario_tiene_permiso(actor, p.modulo.clave, accion):
            _denegar()


def exigir_gestion_cuenta(actor, objetivo):
    _actor_activo(actor)
    if actor.pk == objetivo.pk:
        # El propio usuario no puede elevarse o deshabilitarse por esta vía.
        _denegar()
    if actor.is_superuser:
        return
    if objetivo.is_superuser or objetivo.is_staff or objetivo.groups.exists() or objetivo.user_permissions.exists():
        _denegar()
    perfil = getattr(objetivo, 'perfil_sistema', None)
    if not perfil or not perfil.rol_id:
        _denegar()
    roles = [perfil.rol, *perfil.roles_adicionales.all()]
    _validar_roles(actor, roles)
    for p in PermisoUsuarioModulo.objects.filter(perfil=perfil).select_related('modulo'):
        _validar_permiso(actor, p)


def exigir_alta_o_edicion(actor, datos, objetivo=None):
    _actor_activo(actor)
    if actor.is_superuser:
        return
    if datos.get('is_staff'):
        _denegar()
    rol = datos.get('rol')
    if not rol:
        _denegar()
    _validar_roles(actor, [rol])
    if objetivo is not None:
        perfil = getattr(objetivo, 'perfil_sistema', None)
        if not perfil or rol.pk != perfil.rol_id:
            _denegar()
        # No transferir identidad, adscripción ni quitar el cambio obligatorio.
        for campo in ('trabajador', 'empresa', 'area'):
            if getattr(datos.get(campo), 'pk', None) != getattr(perfil, campo+'_id'):
                _denegar()
        if getattr(datos.get('personal_externo'), 'pk', None) != getattr(getattr(objetivo, 'personal_externo', None), 'pk', None):
            _denegar()
        if perfil.debe_cambiar_password and not datos.get('debe_cambiar_password'):
            _denegar()
