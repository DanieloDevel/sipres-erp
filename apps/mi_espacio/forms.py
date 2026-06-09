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
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'motivo': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get('fecha_inicio')
        fecha_fin = cleaned_data.get('fecha_fin')
        fecha_reintegro = cleaned_data.get('fecha_reintegro')

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error('fecha_fin', 'La fecha final no puede ser menor que la fecha inicial.')

        if fecha_fin and fecha_reintegro and fecha_reintegro <= fecha_fin:
            self.add_error('fecha_reintegro', 'La fecha de reintegro debe ser posterior al último día solicitado.')

        return cleaned_data