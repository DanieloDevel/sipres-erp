from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, PersonalExterno, Trabajador
from apps.sistema.models import PerfilUsuarioSistema, RolSistema


User = get_user_model()

TIPOS_PERSONA = (
    ('TRABAJADOR', 'Trabajador contratado'),
    ('PERSONAL_EXTERNO', 'Personal externo'),
    ('USUARIO_SISTEMA', 'Usuario de sistema sin expediente laboral'),
)


class AsignacionRolesAdicionalesForm(forms.Form):
    roles_adicionales = forms.ModelMultipleChoiceField(
        label='Roles adicionales',
        queryset=RolSistema.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, perfil, **kwargs):
        self.perfil = perfil
        super().__init__(*args, **kwargs)
        consulta = RolSistema.objects.filter(activo=True).order_by(
            'area', 'jerarquia', 'nombre', 'clave'
        )
        if perfil.rol_id:
            consulta = consulta.exclude(pk=perfil.rol_id)
        self.fields['roles_adicionales'].queryset = consulta
        if not self.is_bound:
            self.initial['roles_adicionales'] = perfil.roles_adicionales.filter(
                activo=True
            )

    def clean_roles_adicionales(self):
        roles = self.cleaned_data['roles_adicionales']
        if self.perfil.rol_id and roles.filter(pk=self.perfil.rol_id).exists():
            raise forms.ValidationError(
                'El rol principal no debe duplicarse como rol adicional.'
            )
        if roles.filter(activo=False).exists():
            raise forms.ValidationError('No se pueden asignar roles inactivos.')
        return roles


class PersonaAdscripcionSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instancia = getattr(value, 'instance', None)
        if instancia is not None:
            option['attrs']['data-empresa-id'] = str(getattr(instancia, 'empresa_id', '') or '')
            option['attrs']['data-area-id'] = str(getattr(instancia, 'area_id', '') or '')
        return option


def _normalizar_seleccion_persona(data):
    """Conserva el valor no vacío si una plantilla antigua envía el campo duplicado."""
    if data is None or not hasattr(data, 'getlist'):
        return data
    normalizada = data.copy()
    for campo in ('trabajador', 'personal_externo'):
        valores = [str(valor).strip() for valor in data.getlist(campo) if str(valor).strip()]
        if valores:
            normalizada[campo] = valores[-1]
    return normalizada


def _filtrar_por_adscripcion(queryset, data):
    if data is None:
        return queryset
    empresa_id = str(data.get('empresa') or '').strip()
    area_id = str(data.get('area') or '').strip()
    if empresa_id.isdigit():
        queryset = queryset.filter(empresa_id=empresa_id)
    if area_id.isdigit():
        queryset = queryset.filter(area_id=area_id)
    return queryset


class UsuarioSistemaCreateForm(forms.ModelForm):
    tipo_persona = forms.ChoiceField(label='Tipo de persona', choices=TIPOS_PERSONA, required=False)
    empresa = forms.ModelChoiceField(label='Empresa', queryset=Empresa.objects.filter(activa=True), required=False)
    area = forms.ModelChoiceField(label='Área', queryset=Area.objects.filter(activa=True), required=False)
    password1 = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        strip=False, max_length=256
    )

    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        strip=False, max_length=256
    )

    rol = forms.ModelChoiceField(
        label='Rol del sistema',
        queryset=RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia', 'nombre'),
        required=True
    )

    trabajador = forms.ModelChoiceField(
        label='Trabajador vinculado',
        queryset=Trabajador.objects.none(),
        required=False,
        help_text='Opcional. Vincula este usuario con un trabajador para Mi espacio.',
        widget=PersonaAdscripcionSelect,
    )
    personal_externo = forms.ModelChoiceField(
        label='Personal externo vinculado', queryset=PersonalExterno.objects.none(),
        required=False, help_text='Opcional solo para el tipo Personal externo.',
        widget=PersonaAdscripcionSelect,
    )

    perfil_activo = forms.BooleanField(
        label='Perfil activo',
        required=False,
        initial=True
    )
    debe_cambiar_password = forms.BooleanField(
        label='Exigir cambio de contraseña en el primer acceso',
        required=False,
        initial=True,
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
        if args:
            args = (_normalizar_seleccion_persona(args[0]), *args[1:])
        elif 'data' in kwargs:
            kwargs['data'] = _normalizar_seleccion_persona(kwargs['data'])
        super().__init__(*args, **kwargs)

        self.fields['debe_cambiar_password'].disabled = True
        trabajadores = Trabajador.objects.filter(
            perfil_sistema__isnull=True, usuario__isnull=True,
        )
        trabajador_enviado = self.data.get('trabajador') if self.is_bound else None
        if trabajador_enviado and str(trabajador_enviado).isdigit():
            trabajadores = Trabajador.objects.filter(
                Q(perfil_sistema__isnull=True, usuario__isnull=True)
                | Q(pk=trabajador_enviado)
            )
        trabajadores = _filtrar_por_adscripcion(trabajadores, self.data if self.is_bound else None)
        self.fields['trabajador'].queryset = trabajadores.distinct().order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno',
        )
        self.fields['personal_externo'].queryset = PersonalExterno.objects.filter(
            usuario__isnull=True,
        )
        self.fields['personal_externo'].queryset = _filtrar_por_adscripcion(
            self.fields['personal_externo'].queryset,
            self.data if self.is_bound else None,
        ).select_related('empresa', 'area', 'puesto').order_by('nombre', 'apellido_paterno')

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
        externo = cleaned_data.get('personal_externo')
        tipo = cleaned_data.get('tipo_persona') or (
            'TRABAJADOR' if trabajador else 'PERSONAL_EXTERNO' if externo else 'USUARIO_SISTEMA'
        )
        cleaned_data['tipo_persona'] = tipo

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
            if PerfilUsuarioSistema.objects.filter(trabajador=trabajador).exists():
                self.add_error(
                    'trabajador',
                    'Este trabajador ya está vinculado a otro perfil del sistema.'
                )

        if tipo == 'TRABAJADOR' and not trabajador:
            self.add_error('trabajador', 'Selecciona el trabajador que corresponde a la cuenta.')
        if tipo == 'PERSONAL_EXTERNO' and not externo:
            self.add_error('personal_externo', 'Selecciona el expediente externo que corresponde a la cuenta.')
        if tipo == 'USUARIO_SISTEMA' and (trabajador or externo):
            self.add_error('tipo_persona', 'Un usuario de sistema no debe vincularse con un expediente.')
        if trabajador and externo:
            self.add_error(None, 'Una cuenta no puede vincularse con trabajador y personal externo simultáneamente.')
        persona = trabajador or externo
        if persona:
            cleaned_data['empresa'] = persona.empresa
            cleaned_data['area'] = persona.area
        elif not cleaned_data.get('empresa') or not cleaned_data.get('area'):
            self.add_error('empresa', 'Selecciona la empresa y el área del usuario de sistema.')

        return cleaned_data

    def _post_clean(self):
        super()._post_clean()
        password = self.cleaned_data.get('password1')
        if password:
            try:
                validate_password(password, self.instance)
            except ValidationError as exc:
                self.add_error('password1', exc)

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
        externo = self.cleaned_data.get('personal_externo')

        PerfilUsuarioSistema.objects.create(
            usuario=user,
            rol=self.cleaned_data.get('rol'),
            trabajador=trabajador,
            empresa=self.cleaned_data.get('empresa'),
            area=self.cleaned_data.get('area'),
            activo=self.cleaned_data.get(
                'perfil_activo',
                True
            ),
            debe_cambiar_password=True,
        )

        if trabajador:
            trabajador.usuario = user
            trabajador.save(
                update_fields=[
                    'usuario',
                    'actualizado_en',
                ]
            )
        if externo:
            externo.usuario = user
            externo.save(update_fields=['usuario', 'actualizado_en'])

        return user


class UsuarioSistemaUpdateForm(forms.ModelForm):
    tipo_persona = forms.ChoiceField(label='Tipo de persona', choices=TIPOS_PERSONA, required=False)
    empresa = forms.ModelChoiceField(label='Empresa', queryset=Empresa.objects.filter(activa=True), required=False)
    area = forms.ModelChoiceField(label='Área', queryset=Area.objects.filter(activa=True), required=False)
    rol = forms.ModelChoiceField(
        label='Rol del sistema',
        queryset=RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia', 'nombre'),
        required=True
    )

    trabajador = forms.ModelChoiceField(
        label='Trabajador vinculado',
        queryset=Trabajador.objects.none(),
        required=False,
        help_text='Opcional. Vincula este usuario con un trabajador para Mi espacio.',
        widget=PersonaAdscripcionSelect,
    )
    personal_externo = forms.ModelChoiceField(
        label='Personal externo vinculado', queryset=PersonalExterno.objects.none(), required=False,
        widget=PersonaAdscripcionSelect,
    )

    perfil_activo = forms.BooleanField(
        label='Perfil activo',
        required=False
    )
    debe_cambiar_password = forms.BooleanField(
        label='Exigir cambio de contraseña en el primer acceso', required=False,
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
        if args:
            args = (_normalizar_seleccion_persona(args[0]), *args[1:])
        elif 'data' in kwargs:
            kwargs['data'] = _normalizar_seleccion_persona(kwargs['data'])
        super().__init__(*args, **kwargs)

        perfil = getattr(self.usuario_actual, 'perfil_sistema', None)

        trabajador_actual = None
        externo_actual = getattr(self.usuario_actual, 'personal_externo', None)
        if perfil:
            trabajador_actual = perfil.trabajador
            self.fields['rol'].initial = perfil.rol
            self.fields['trabajador'].initial = perfil.trabajador
            self.fields['perfil_activo'].initial = perfil.activo
            self.fields['debe_cambiar_password'].initial = perfil.debe_cambiar_password
            self.fields['empresa'].initial = perfil.empresa
            self.fields['area'].initial = perfil.area
            self.fields['tipo_persona'].initial = perfil.tipo_persona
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

        trabajadores_disponibles = _filtrar_por_adscripcion(
            trabajadores_disponibles, self.data if self.is_bound else None
        )

        self.fields['trabajador'].queryset = trabajadores_disponibles.distinct().order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )
        externos = PersonalExterno.objects.filter(usuario__isnull=True)
        if externo_actual:
            externos = PersonalExterno.objects.filter(Q(usuario__isnull=True) | Q(pk=externo_actual.pk))
            self.fields['personal_externo'].initial = externo_actual
        externos = _filtrar_por_adscripcion(externos, self.data if self.is_bound else None)
        self.fields['personal_externo'].queryset = externos.distinct().order_by('nombre', 'apellido_paterno')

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
        externo = cleaned_data.get('personal_externo')
        tipo = cleaned_data.get('tipo_persona') or (
            'TRABAJADOR' if trabajador else 'PERSONAL_EXTERNO' if externo else 'USUARIO_SISTEMA'
        )
        cleaned_data['tipo_persona'] = tipo
        if tipo == 'TRABAJADOR' and not trabajador:
            self.add_error('trabajador', 'Selecciona el trabajador que corresponde a la cuenta.')
        if tipo == 'PERSONAL_EXTERNO' and not externo:
            self.add_error('personal_externo', 'Selecciona el expediente externo que corresponde a la cuenta.')
        if tipo == 'USUARIO_SISTEMA' and (trabajador or externo):
            self.add_error('tipo_persona', 'Un usuario de sistema no debe vincularse con un expediente.')
        if trabajador and externo:
            self.add_error(None, 'Una cuenta no puede vincularse con trabajador y personal externo simultáneamente.')
        persona = trabajador or externo
        if persona:
            cleaned_data['empresa'] = persona.empresa
            cleaned_data['area'] = persona.area
        elif not cleaned_data.get('empresa') or not cleaned_data.get('area'):
            perfil_actual = getattr(self.usuario_actual, 'perfil_sistema', None)
            if not perfil_actual:
                self.add_error('empresa', 'Selecciona la empresa y el área del usuario de sistema.')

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
        externo_anterior = getattr(user, 'personal_externo', None)

        trabajador_nuevo = (
            self.cleaned_data.get(
                'trabajador'
            )
        )
        externo_nuevo = self.cleaned_data.get('personal_externo')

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
        perfil.empresa = self.cleaned_data.get('empresa')
        perfil.area = self.cleaned_data.get('area')
        perfil.activo = self.cleaned_data.get(
            'perfil_activo',
            True
        )
        perfil.debe_cambiar_password = self.cleaned_data.get('debe_cambiar_password', False)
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

        if externo_anterior and externo_anterior != externo_nuevo:
            externo_anterior.usuario = None
            externo_anterior.save(update_fields=['usuario', 'actualizado_en'])
        if externo_nuevo and externo_nuevo.usuario_id != user.pk:
            externo_nuevo.usuario = user
            externo_nuevo.save(update_fields=['usuario', 'actualizado_en'])

        return user


class UsuarioSistemaPasswordForm(forms.Form):
    password1 = forms.CharField(
        label='Nueva contraseña',
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        strip=False, max_length=256
    )

    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        strip=False, max_length=256
    )

    def __init__(self, *args, usuario, **kwargs):
        self.usuario = usuario
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Las contraseñas no coinciden.')

        if password1:
            try:
                validate_password(password1, self.usuario)
                from django.contrib.auth.hashers import check_password
                if check_password(password1, self.usuario.password):
                    raise ValidationError('La nueva contraseña debe ser diferente de la actual.')
            except ValidationError as exc:
                self.add_error('password1', exc)
        return cleaned_data
