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

                es_media = (
                    settings.MEDIA_URL
                    and request.path.startswith(
                        settings.MEDIA_URL
                    )
                )

                if (
                    request.path not in rutas_permitidas
                    and not es_estatico
                    and not es_media
                    and not es_recuperacion
                ):
                    return redirect(
                        url_cambio
                    )

        return self.get_response(
            request
        )
