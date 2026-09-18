from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from apps.recursos_humanos.models import Trabajador
from apps.sistema.models import PerfilUsuarioSistema, RolSistema


User = get_user_model()


class UsuarioSistemaCreateForm(forms.ModelForm):
    password1 = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput
    )

    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput
    )

    rol = forms.ModelChoiceField(
        label='Rol del sistema',
        queryset=RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia'),
        required=True
    )

    trabajador = forms.ModelChoiceField(
        label='Trabajador vinculado',
        queryset=Trabajador.objects.none(),
        required=False,
        help_text='Opcional. Vincula este usuario con un trabajador para Mi espacio.'
    )

    perfil_activo = forms.BooleanField(
        label='Perfil activo',
        required=False,
        initial=True
    )

    class Meta:
        model = User
        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'is_active',
            'is_staff',
        ]

        labels = {
            'username': 'Usuario',
            'first_name': 'Nombre',
            'last_name': 'Apellidos',
            'email': 'Correo electrónico',
            'is_active': 'Usuario activo',
            'is_staff': 'Acceso staff Django',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['trabajador'].queryset = Trabajador.objects.filter(
            perfil_sistema__isnull=True,
            usuario__isnull=True,
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno',
        )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        trabajador = cleaned_data.get('trabajador')

        if password1 and password2 and password1 != password2:
            self.add_error(
                'password2',
                'Las contraseñas no coinciden.'
            )

        if trabajador:
            if trabajador.usuario_id:
                self.add_error(
                    'trabajador',
                    'Este trabajador ya tiene un usuario vinculado.'
                )

            if PerfilUsuarioSistema.objects.filter(
                trabajador=trabajador
            ).exists():
                self.add_error(
                    'trabajador',
                    'Este trabajador ya está vinculado a otro perfil del sistema.'
                )

        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(
            self.cleaned_data['password1']
        )

        if not commit:
            return user

        user.save()

        trabajador = self.cleaned_data.get(
            'trabajador'
        )

        PerfilUsuarioSistema.objects.create(
            usuario=user,
            rol=self.cleaned_data.get('rol'),
            trabajador=trabajador,
            activo=self.cleaned_data.get(
                'perfil_activo',
                True
            ),
        )

        if trabajador:
            trabajador.usuario = user
            trabajador.save(
                update_fields=[
                    'usuario',
                    'actualizado_en',
                ]
            )

        return user


class UsuarioSistemaUpdateForm(forms.ModelForm):
    rol = forms.ModelChoiceField(
        label='Rol del sistema',
        queryset=RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia'),
        required=True
    )

    trabajador = forms.ModelChoiceField(
        label='Trabajador vinculado',
        queryset=Trabajador.objects.none(),
        required=False,
        help_text='Opcional. Vincula este usuario con un trabajador para Mi espacio.'
    )

    perfil_activo = forms.BooleanField(
        label='Perfil activo',
        required=False
    )

    class Meta:
        model = User
        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'is_active',
            'is_staff',
        ]

        labels = {
            'username': 'Usuario',
            'first_name': 'Nombre',
            'last_name': 'Apellidos',
            'email': 'Correo electrónico',
            'is_active': 'Usuario activo',
            'is_staff': 'Acceso staff Django',
        }

    def __init__(self, *args, **kwargs):
        self.usuario_actual = kwargs.get('instance')
        super().__init__(*args, **kwargs)

        perfil = getattr(self.usuario_actual, 'perfil_sistema', None)

        trabajador_actual = None
        if perfil:
            trabajador_actual = perfil.trabajador
            self.fields['rol'].initial = perfil.rol
            self.fields['trabajador'].initial = perfil.trabajador
            self.fields['perfil_activo'].initial = perfil.activo
        else:
            self.fields['perfil_activo'].initial = True

        trabajadores_disponibles = Trabajador.objects.filter(
            perfil_sistema__isnull=True,
            usuario__isnull=True,
        )

        if trabajador_actual:
            trabajadores_disponibles = Trabajador.objects.filter(
                Q(
                    perfil_sistema__isnull=True,
                    usuario__isnull=True,
                )
                | Q(pk=trabajador_actual.pk)
            )

        self.fields['trabajador'].queryset = trabajadores_disponibles.distinct().order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        trabajador = cleaned_data.get(
            'trabajador'
        )

        if not trabajador:
            return cleaned_data

        if (
            trabajador.usuario_id
            and trabajador.usuario_id
            != self.usuario_actual.pk
        ):
            self.add_error(
                'trabajador',
                'Este trabajador ya tiene otro usuario vinculado.'
            )

        existe_otro_perfil = (
            PerfilUsuarioSistema.objects
            .filter(
                trabajador=trabajador
            )
            .exclude(
                usuario=self.usuario_actual
            )
            .exists()
        )

        if existe_otro_perfil:
            self.add_error(
                'trabajador',
                'Este trabajador ya está vinculado a otro perfil del sistema.'
            )

        return cleaned_data

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)

        if not commit:
            return user

        user.save()

        perfil, creado = (
            PerfilUsuarioSistema.objects
            .select_for_update()
            .get_or_create(
                usuario=user
            )
        )

        trabajador_anterior = perfil.trabajador

        trabajador_nuevo = (
            self.cleaned_data.get(
                'trabajador'
            )
        )

        if (
            trabajador_anterior
            and (
                not trabajador_nuevo
                or trabajador_anterior.pk
                != trabajador_nuevo.pk
            )
            and trabajador_anterior.usuario_id
            == user.pk
        ):
            trabajador_anterior.usuario = None
            trabajador_anterior.save(
                update_fields=[
                    'usuario',
                    'actualizado_en',
                ]
            )

        perfil.rol = self.cleaned_data.get(
            'rol'
        )
        perfil.trabajador = trabajador_nuevo
        perfil.activo = self.cleaned_data.get(
            'perfil_activo',
            True
        )
        perfil.save()

        if (
            trabajador_nuevo
            and trabajador_nuevo.usuario_id
            != user.pk
        ):
            trabajador_nuevo.usuario = user
            trabajador_nuevo.save(
                update_fields=[
                    'usuario',
                    'actualizado_en',
                ]
            )

        return user


class UsuarioSistemaPasswordForm(forms.Form):
    password1 = forms.CharField(
        label='Nueva contraseña',
        widget=forms.PasswordInput
    )

    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Las contraseñas no coinciden.')

        return cleaned_data