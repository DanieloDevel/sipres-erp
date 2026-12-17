from django.contrib.auth.forms import SetPasswordForm, PasswordResetForm
from django.db import transaction
from .tokens import usuarios_elegibles_recuperacion


class RecuperacionTrabajadorForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.update({
            "autocomplete": "email",
            "placeholder": "correo@empresa.com",
        })

    def get_users(self, email):
        return usuarios_elegibles_recuperacion(email)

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
