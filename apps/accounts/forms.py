from django.contrib.auth.forms import SetPasswordForm, PasswordResetForm
from django.db import transaction


class RecuperacionTrabajadorForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.update({
            "autocomplete": "email",
            "placeholder": "correo@empresa.com",
        })

    def get_users(self, email):
        from apps.recursos_humanos.models import Trabajador

        trabajadores = list(Trabajador.objects.select_related(
            "usuario", "usuario__perfil_sistema"
        ).filter(correo__iexact=email.strip(), usuario__isnull=False,
                 activo=True, usuario__is_active=True).exclude(
                     estado_laboral__in=["BAJA", "FINIQUITADO"]
                 )[:2])
        # Un correo compartido requiere aclarar la identidad con RH.
        if len(trabajadores) != 1:
            return []
        trabajador = trabajadores[0]
        usuario = trabajador.usuario
        perfil = getattr(usuario, "perfil_sistema", None)
        if (not trabajador.activo or trabajador.estado_laboral in ("BAJA", "FINIQUITADO")
                or not usuario.is_active or not usuario.has_usable_password()
                or (perfil and not perfil.activo)):
            return []
        return [usuario]

    def send_mail(self, subject_template_name, email_template_name, context,
                  from_email, to_email, html_email_template_name=None):
        # No cambiar User.email en memoria: participa en la firma del token.
        destino = context["user"].trabajador_profile.correo.strip()
        context["email"] = destino
        return super().send_mail(subject_template_name, email_template_name,
                                 context, from_email, destino, html_email_template_name)


class RestablecerPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.update({"autocomplete": "new-password"})

    @transaction.atomic
    def save(self, commit=True):
        usuario = super().save(commit=commit)
        if commit:
            from apps.sistema.models import PerfilUsuarioSistema
            PerfilUsuarioSistema.objects.filter(usuario=usuario).update(
                debe_cambiar_password=False,
            )
        return usuario


class CambioPasswordInicialForm(SetPasswordForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["new_password1"].label = "Nueva contraseña"
        self.fields["new_password2"].label = "Confirmar nueva contraseña"

        for field in self.fields.values():
            field.widget.attrs.update({
                "class": "form-control",
                "autocomplete": "new-password",
            })
