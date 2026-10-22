from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.contrib import messages
from django.shortcuts import redirect

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import registrar_evento_no_bloqueante
from apps.sistema.services import auditoria_administrativa  # registra políticas
from apps.sistema.services.permisos_service import (
    usuario_puede_ver_logs_operativos,
    usuario_tiene_permiso,
)


def _registrar_rechazo(request, *, permiso, operacion, objetivo_id=None, motivo):
    if not getattr(request.user, 'is_authenticated', False):
        return
    registrar_evento_no_bloqueante(
        modulo='SISTEMA', accion='OPERACION_ADMINISTRATIVA_RECHAZADA',
        resultado=EventoOperativo.Resultado.RECHAZADO,
        descripcion='Se rechazó una operación administrativa de Sistema.',
        entidad_tipo='sistema.OperacionAdministrativa',
        entidad_id=str(objetivo_id or ''), actor=request.user,
        referencias={'usuario_objetivo_id': objetivo_id},
        metadatos={
            'permiso_requerido': permiso,
            'motivo': motivo,
            'operacion': operacion,
        }, origen='WEB',
    )


def permiso_modulo_required(clave_modulo, accion='ver'):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not usuario_tiene_permiso(request.user, clave_modulo, accion):
                if clave_modulo == 'SISTEMA' and request.method not in ('GET', 'HEAD', 'OPTIONS'):
                    _registrar_rechazo(
                        request,
                        permiso=f'{clave_modulo}/{accion}',
                        operacion=request.resolver_match.url_name if request.resolver_match else '',
                        objetivo_id=kwargs.get('pk'),
                        motivo='permiso_insuficiente',
                    )
                acepta_json = (
                    request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                    or 'application/json' in request.headers.get('Accept', '')
                )
                if acepta_json:
                    return JsonResponse(
                        {
                            'ok': False,
                            'codigo': 'PERMISO_DENEGADO',
                            'error': (
                                f'No tienes permiso {clave_modulo}/{accion} '
                                'para realizar esta operación.'
                            ),
                        },
                        status=403,
                    )
                return render(
                    request,
                    'sistema/acceso_denegado.html',
                    status=403
                )

            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def auditar_errores_administrativos(operacion):
    """Registra rechazos y errores una vez que cualquier atomic interno revirtió."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            try:
                return view_func(request, *args, **kwargs)
            except Http404:
                raise
            except PermissionDenied:
                _registrar_rechazo(
                    request, permiso='SISTEMA/seguridad_administrativa',
                    operacion=operacion, objetivo_id=kwargs.get('pk'),
                    motivo='operacion_no_autorizada',
                )
                raise
            except Exception as exc:
                registrar_evento_no_bloqueante(
                    modulo='SISTEMA', accion='ERROR_ADMINISTRATIVO_SISTEMA',
                    resultado=EventoOperativo.Resultado.ERROR,
                    descripcion='Una operación administrativa falló y fue revertida.',
                    entidad_tipo='sistema.OperacionAdministrativa',
                    entidad_id=str(kwargs.get('pk') or ''), actor=request.user,
                    referencias={'usuario_objetivo_id': kwargs.get('pk')},
                    metadatos={
                        'operacion': operacion,
                        'tipo_error': exc.__class__.__name__,
                    }, origen='WEB',
                )
                raise
        return wrapper
    return decorator




def permiso_cualquier_modulo_required(modulos_permisos, *, denegar_con_403=False):
    """
    Permite entrar si el usuario tiene permiso en cualquiera de los módulos indicados.

    Uso:
    @permiso_cualquier_modulo_required([
        ('RRHH', 'ver'),
        ('DIRECCION', 'ver'),
    ])
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            usuario = request.user

            if usuario.is_superuser:
                return view_func(request, *args, **kwargs)

            for modulo, permiso in modulos_permisos:
                perfil = getattr(usuario, 'perfil_sistema', None)

                if perfil and perfil.tiene_permiso(modulo, permiso):
                    return view_func(request, *args, **kwargs)

            if denegar_con_403:
                return render(
                    request,
                    'sistema/acceso_denegado.html',
                    status=403,
                )

            messages.error(request, 'No tienes permiso para acceder a este módulo.')
            return redirect('/mi-espacio/')

        return wrapper

    return decorator


def acceso_logs_operativos_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not usuario_puede_ver_logs_operativos(request.user):
            return render(request, 'sistema/acceso_denegado.html', status=403)
        return view_func(request, *args, **kwargs)
    return wrapper
