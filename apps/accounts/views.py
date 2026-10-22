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
from django.db import transaction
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

    def _clave_intentos(self):
        username = (self.request.POST.get("username") or "").strip().casefold()
        ip = self.request.META.get("REMOTE_ADDR", "")
        return "login:" + salted_hmac("login-intentos", f"{username}|{ip}").hexdigest()

    def form_invalid(self, form):
        clave = self._clave_intentos()
        intentos = cache.get(clave, 0) + 1
        cache.set(clave, intentos, timeout=900)
        if intentos >= 8:
            form.add_error(None, "Demasiados intentos. Espera unos minutos antes de volver a intentar.")
        return super().form_invalid(form)

    def form_valid(self, form):
        if cache.get(self._clave_intentos(), 0) >= 8:
            form.add_error(None, "Demasiados intentos. Espera unos minutos antes de volver a intentar.")
            return self.form_invalid(form)
        cache.delete(self._clave_intentos())
        return super().form_valid(form)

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
            from apps.sistema.models import EventoOperativo
            from apps.sistema.services.auditoria_administrativa import snapshot_usuario
            from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
            with transaction.atomic():
                usuario = form.save()
                perfil.debe_cambiar_password = False
                perfil.save(update_fields=["debe_cambiar_password", "actualizado_en"])
                registrar_evento_operativo(
                    modulo="SISTEMA", accion="PASSWORD_INICIAL_CAMBIADA",
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion="El usuario completó el cambio obligatorio de contraseña.",
                    entidad_tipo="auth.User", entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=usuario,
                    despues={"estado": snapshot_usuario(usuario)},
                    referencias={"usuario_id": usuario.pk},
                    metadatos={"campos_modificados": ["password", "cambio_credencial_pendiente"]},
                    clave_deduplicacion=f"password-inicial-cambiada-{usuario.pk}",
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
