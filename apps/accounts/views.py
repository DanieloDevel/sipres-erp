from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from .forms import CambioPasswordInicialForm
from .forms import RecuperacionTrabajadorForm, RestablecerPasswordForm
from .tokens import token_recuperacion
from django.contrib.auth.views import PasswordResetView, PasswordResetConfirmView
from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.utils.crypto import salted_hmac


class RecuperarPasswordView(PasswordResetView):
    template_name = "accounts/recuperar_password.html"
    form_class = RecuperacionTrabajadorForm
    email_template_name = "accounts/recuperacion_email.txt"
    subject_template_name = "accounts/recuperacion_asunto.txt"
    success_url = reverse_lazy("accounts:recuperacion_enviada")
    token_generator = token_recuperacion

    def form_valid(self, form):
        correo = form.cleaned_data["email"].strip().casefold()
        origen = self.request.META.get("REMOTE_ADDR", "")
        clave_correo = "reset-correo:" + salted_hmac("reset", correo).hexdigest()
        clave_ip = "reset-ip:" + salted_hmac("reset", origen).hexdigest()
        cache.add(clave_ip, 0, timeout=900)
        try:
            intentos = cache.incr(clave_ip)
        except ValueError:
            intentos = 1
            cache.set(clave_ip, intentos, timeout=900)
        if intentos > 10 or not cache.add(clave_correo, True, timeout=60):
            return HttpResponseRedirect(self.get_success_url())
        return super().form_valid(form)


class RestablecerPasswordView(PasswordResetConfirmView):
    template_name = "accounts/restablecer_password.html"
    form_class = RestablecerPasswordForm
    success_url = reverse_lazy("accounts:recuperacion_completa")
    token_generator = token_recuperacion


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
