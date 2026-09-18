from django.contrib.auth.forms import SetPasswordForm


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