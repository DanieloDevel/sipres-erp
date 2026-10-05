from django.urls import path
from django.contrib.auth.views import PasswordResetDoneView, PasswordResetCompleteView
from .views import RecuperarPasswordView, RestablecerPasswordView

from .views import (
    SiPREsLoginView,
    SiPREsLogoutView,
    cambiar_password_inicial,
)


app_name = "accounts"


urlpatterns = [
    path("recuperar-password/", RecuperarPasswordView.as_view(), name="recuperar_password"),
    path("recuperar-password/enviado/", PasswordResetDoneView.as_view(
        template_name="accounts/recuperacion_enviada.html"), name="recuperacion_enviada"),
    path("restablecer-password/<uidb64>/<token>/", RestablecerPasswordView.as_view(),
         name="restablecer_password"),
    path("recuperar-password/completo/", PasswordResetCompleteView.as_view(
        template_name="accounts/recuperacion_completa.html"), name="recuperacion_completa"),
    path(
        "login/",
        SiPREsLoginView.as_view(),
        name="login",
    ),
    path(
        "logout/",
        SiPREsLogoutView.as_view(),
        name="logout",
    ),
    path(
        "cambiar-password-inicial/",
        cambiar_password_inicial,
        name="cambiar_password_inicial",
    ),
]
