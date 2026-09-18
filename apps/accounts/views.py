from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from .forms import CambioPasswordInicialForm


class SiPREsLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        perfil = getattr(
            self.request.user,
            "perfil_sistema",
            None,
        )

        if (
            perfil
            and perfil.debe_cambiar_password
        ):
            return reverse_lazy(
                "accounts:cambiar_password_inicial"
            )

        return reverse_lazy(
            "mi_espacio:index"
        )


class SiPREsLogoutView(LogoutView):
    next_page = reverse_lazy(
        "accounts:login"
    )

    def dispatch(
        self,
        request,
        *args,
        **kwargs,
    ):
        messages.info(
            request,
            "Sesión cerrada correctamente.",
        )

        return super().dispatch(
            request,
            *args,
            **kwargs,
        )


@login_required
def cambiar_password_inicial(request):
    perfil = getattr(
        request.user,
        "perfil_sistema",
        None,
    )

    if (
        not perfil
        or not perfil.debe_cambiar_password
    ):
        return redirect(
            "mi_espacio:index"
        )

    if request.method == "POST":
        form = CambioPasswordInicialForm(
            user=request.user,
            data=request.POST,
        )

        if form.is_valid():
            usuario = form.save()

            perfil.debe_cambiar_password = False

            perfil.save(
                update_fields=[
                    "debe_cambiar_password",
                    "actualizado_en",
                ]
            )

            update_session_auth_hash(
                request,
                usuario,
            )

            messages.success(
                request,
                "Tu contraseña fue actualizada correctamente.",
            )

            return redirect(
                "mi_espacio:index"
            )

    else:
        form = CambioPasswordInicialForm(
            user=request.user,
        )

    return render(
        request,
        "accounts/cambiar_password_inicial.html",
        {
            "form": form,
        },
    )