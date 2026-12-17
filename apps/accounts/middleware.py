from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse, resolve, Resolver404


class ForzarCambioPasswordMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        if request.user.is_authenticated:

            perfil = getattr(
                request.user,
                "perfil_sistema",
                None,
            )

            if (
                perfil
                and perfil.debe_cambiar_password
            ):
                url_cambio = reverse(
                    "accounts:cambiar_password_inicial"
                )

                url_logout = reverse(
                    "accounts:logout"
                )

                rutas_permitidas = {
                    url_cambio,
                    url_logout,
                }
                try:
                    ruta = resolve(request.path_info)
                    es_recuperacion = ruta.namespace == "accounts" and ruta.url_name in {
                        "recuperar_password", "recuperacion_enviada",
                        "restablecer_password", "recuperacion_completa",
                    }
                except Resolver404:
                    es_recuperacion = False

                es_estatico = (
                    settings.STATIC_URL
                    and request.path.startswith(
                        settings.STATIC_URL
                    )
                )

                if (
                    request.path not in rutas_permitidas
                    and not es_estatico
                    and not es_recuperacion
                ):
                    return redirect(
                        url_cambio
                    )

        return self.get_response(
            request
        )


class LimitarAutenticacionMiddleware:
    """Aplica el mismo límite al login institucional y al de Django Admin."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        reserva = getattr(request, "_sec04_reserva", None)
        if reserva and response.status_code in (302, 303) and request.user.is_authenticated:
            # La reserva correcta no debe contarse como un fallo.
            from django.db import DatabaseError
            from .limites import liberar
            try:
                if not request._sec04_preautenticado or request.user.pk != request._sec04_preautenticado:
                    liberar(*reserva)
            except DatabaseError:
                pass  # Conservar el intento es más seguro que perder el límite.
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method != "POST" or request.resolver_match is None:
            return None
        ruta = request.resolver_match.view_name
        if ruta not in ("accounts:login", "admin:login"):
            return None
        if ruta == "accounts:login" and request.user.is_authenticated:
            return None
        from django.db import DatabaseError
        from django.http import HttpResponse
        from .limites import reservar_login
        try:
            reserva = reservar_login(request)
        except DatabaseError:
            response = HttpResponse("No se puede iniciar sesión en este momento. Intenta más tarde.", status=503)
            response["Cache-Control"] = "no-store"
            return response
        if reserva is None:
            response = HttpResponse("Demasiados intentos. Espera hasta 15 minutos antes de volver a intentar.", status=429)
            response["Retry-After"] = "900"
            response["Cache-Control"] = "no-store"
            return response
        request._sec04_preautenticado = request.user.pk if request.user.is_authenticated else None
        request._sec04_reserva = reserva
        return None


class CachePrivadaAutenticacionMiddleware:
    """Las respuestas de una sesión no deben conservarse en cachés HTTP."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils.cache import patch_cache_control, patch_vary_headers
        autenticado_antes = bool(request.user.is_authenticated)
        response = self.get_response(request)
        if autenticado_antes or request.user.is_authenticated:
            patch_cache_control(response, private=True, no_store=True)
            patch_vary_headers(response, ("Cookie",))
        return response
