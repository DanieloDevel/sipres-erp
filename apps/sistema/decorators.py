from functools import wraps

from django.shortcuts import render

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect


def permiso_modulo_required(clave_modulo, accion='ver'):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not usuario_tiene_permiso(request.user, clave_modulo, accion):
                return render(
                    request,
                    'sistema/acceso_denegado.html',
                    status=403
                )

            return view_func(request, *args, **kwargs)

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
