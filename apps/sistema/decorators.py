from functools import wraps

from django.shortcuts import render

from apps.sistema.services.permisos_service import usuario_tiene_permiso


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