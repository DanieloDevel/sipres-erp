from django import forms
from .models import Empresa


class EmpresaForm(forms.ModelForm):
    class Meta:
        model = Empresa
        fields = [
            'nombre_comercial',
            'razon_social',
            'rfc',
            'domicilio_fiscal',
            'representante_legal',
            'lugar_firma',
            'activa',
        ]

        labels = {
            'nombre_comercial': 'Nombre comercial',
            'razon_social': 'Razón social',
            'rfc': 'RFC',
            'domicilio_fiscal': 'Domicilio fiscal',
            'representante_legal': 'Representante legal',
            'lugar_firma': 'Lugar de firma',
            'activa': 'Activa',
        }

        widgets = {
            'domicilio_fiscal': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})