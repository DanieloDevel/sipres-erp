from django import forms

from apps.recursos_humanos.models import SolicitudVacaciones


class SolicitudVacacionesEmpleadoForm(forms.ModelForm):
    class Meta:
        model = SolicitudVacaciones
        fields = [
            'fecha_inicio',
            'fecha_fin',
            'fecha_reintegro',
            'dias_solicitados',
            'motivo',
        ]

        widgets = {
            'fecha_inicio': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_fin': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_reintegro': forms.DateInput(
                attrs={
                    'type': 'date',
                    'readonly': 'readonly',
                },
                format='%Y-%m-%d'
            ),
            'dias_solicitados': forms.NumberInput(
                attrs={
                    'readonly': 'readonly',
                    'min': '0',
                    'step': '1',
                }
            ),
            'motivo': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})

        self.fields['fecha_reintegro'].required = False
        self.fields['dias_solicitados'].required = False

        self.fields['fecha_reintegro'].widget.attrs.update({
            'readonly': 'readonly',
        })

        self.fields['dias_solicitados'].widget.attrs.update({
            'readonly': 'readonly',
        })

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get('fecha_inicio')
        fecha_fin = cleaned_data.get('fecha_fin')

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error(
                'fecha_fin',
                'La fecha final no puede ser menor que la fecha inicial.'
            )

        return cleaned_data 