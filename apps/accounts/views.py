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
from django.db import transaction
from django.http import HttpResponseRedirect
from django.db import DatabaseError
from .limites import permitir_recuperacion


class RecuperarPasswordView(PasswordResetView):
    template_name = "accounts/recuperar_password.html"
    form_class = RecuperacionTrabajadorForm
    email_template_name = "accounts/recuperacion_email.txt"
    subject_template_name = "accounts/recuperacion_asunto.txt"
    success_url = reverse_lazy("accounts:recuperacion_enviada")
    token_generator = token_recuperacion

    def form_valid(self, form):
        correo = form.cleaned_data["email"].strip().casefold()
        try:
            permitido = permitir_recuperacion(self.request, correo)
        except DatabaseError:
            # No enviar correo si el control de seguridad no está disponible.
            permitido = False
        if not permitido:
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

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "Sesión cerrada correctamente.")
        return response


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
