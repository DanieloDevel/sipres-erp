from django.urls import path

from .views import (
    SiPREsLoginView,
    SiPREsLogoutView,
    cambiar_password_inicial,
)


app_name = "accounts"


urlpatterns = [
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