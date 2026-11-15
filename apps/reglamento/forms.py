from django import forms
from django.utils import timezone

from apps.recursos_humanos.models import Area, Puesto

from .models import ChecklistInduccion, ReglamentoInterno
from .services.checklist_induccion_service import obtener_empresa_induccion_gds


class ChecklistInduccionCreateForm(forms.Form):
    nombre_persona = forms.CharField(
        label='Nombre completo de la persona',
        max_length=220,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej. Juan Pérez Hernández',
            'autocomplete': 'off',
        })
    )

    area = forms.ModelChoiceField(
        label='Área',
        queryset=Area.objects.none(),
        empty_label='Selecciona un área',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    puesto = forms.ModelChoiceField(
        label='Puesto',
        queryset=Puesto.objects.none(),
        empty_label='Selecciona un puesto',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    fecha_induccion = forms.DateField(
        label='Fecha de inducción',
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date',
        }, format='%Y-%m-%d'),
        input_formats=['%Y-%m-%d'],
    )

    observaciones = forms.CharField(
        label='Observaciones',
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Observaciones internas sobre la inducción, si aplica.',
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and 'fecha_induccion' not in self.initial:
            # Se evalúa al construir cada formulario, respetando la zona horaria
            # activa de Django y el formato requerido por input[type="date"].
            self.initial['fecha_induccion'] = timezone.localdate()
        self.fields['area'].queryset = Area.objects.filter(
            activa=True,
        ).order_by('nombre')
        self.fields['puesto'].queryset = Puesto.objects.filter(
            activo=True,
        ).order_by('nombre')
        self.empresa_institucional = None

    def clean_nombre_persona(self):
        nombre_persona = self.cleaned_data.get('nombre_persona', '').strip()

        if not nombre_persona:
            raise forms.ValidationError('Debes escribir el nombre completo de la persona.')

        partes = nombre_persona.split()

        if len(partes) < 2:
            raise forms.ValidationError('Escribe el nombre completo, no solo el nombre.')

        checklist_abierto = ChecklistInduccion.objects.filter(
            nombre_persona__iexact=nombre_persona,
            estado=ChecklistInduccion.EstadoChecklist.EN_PROCESO,
            activo=True,
        ).exists()

        if checklist_abierto:
            raise forms.ValidationError(
                'Ya existe un checklist de inducción en proceso para esta persona.'
            )

        return nombre_persona

    def clean(self):
        cleaned_data = super().clean()
        try:
            self.empresa_institucional = obtener_empresa_induccion_gds()
        except forms.ValidationError as error:
            self.add_error(None, error)
        return cleaned_data


class ChecklistInduccionFirmadoForm(forms.ModelForm):
    class Meta:
        model = ChecklistInduccion
        fields = [
            'documento_firmado',
        ]

        widgets = {
            'documento_firmado': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.jpg,.jpeg,.png',
            }),
        }

        labels = {
            'documento_firmado': 'Documento firmado físicamente',
        }

    def clean_documento_firmado(self):
        archivo = self.cleaned_data.get('documento_firmado')

        if not archivo:
            raise forms.ValidationError('Debes subir el documento firmado físicamente.')

        nombre = archivo.name.lower()

        extensiones_permitidas = [
            '.pdf',
            '.jpg',
            '.jpeg',
            '.png',
        ]

        if not any(nombre.endswith(extension) for extension in extensiones_permitidas):
            raise forms.ValidationError(
                'Solo se permiten archivos PDF, JPG, JPEG o PNG.'
            )

        limite_mb = 10
        limite_bytes = limite_mb * 1024 * 1024

        if archivo.size > limite_bytes:
            raise forms.ValidationError(
                f'El archivo no debe superar los {limite_mb} MB.'
            )

        return archivo
    
class ReglamentoInternoForm(forms.ModelForm):
    class Meta:
        model = ReglamentoInterno
        fields = [
            'titulo',
            'version',
            'descripcion',
            'archivo',
            'estado',
            'fecha_vigencia',
            'activo',
        ]

        labels = {
            'titulo': 'Título',
            'version': 'Versión',
            'descripcion': 'Descripción',
            'archivo': 'Archivo del reglamento',
            'estado': 'Estado',
            'fecha_vigencia': 'Fecha de vigencia',
            'activo': 'Activo',
        }

        widgets = {
            'titulo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej. Reglamento Interno de Trabajo'
            }),
            'version': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ej. 2026, V1, Enero 2026'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Descripción breve del reglamento interno.'
            }),
            'archivo': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.doc,.docx'
            }),
            'estado': forms.Select(attrs={
                'class': 'form-select'
            }),
            'fecha_vigencia': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }
