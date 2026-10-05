from django import forms
from .models import (
    ConfiguracionSalarioContractual,
    Empresa,
    SalarioMinimoGeneral,
)
from pathlib import Path

from django.core.exceptions import ValidationError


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


class OrganigramaEmpresaForm(forms.ModelForm):
    class Meta:
        model = Empresa
        fields = [
            'organigrama_pdf',
        ]

        labels = {
            'organigrama_pdf': 'Archivo PDF del organigrama',
        }

        widgets = {
            'organigrama_pdf': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': 'application/pdf,.pdf',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['organigrama_pdf'].required = True

    def clean_organigrama_pdf(self):
        archivo = self.files.get('organigrama_pdf')

        if not archivo:
            raise ValidationError(
                'Debes seleccionar un archivo PDF.'
            )

        extension = Path(archivo.name).suffix.lower()

        if extension != '.pdf':
            raise ValidationError(
                'El organigrama debe ser un archivo PDF.'
            )

        if archivo.size > 15 * 1024 * 1024:
            raise ValidationError(
                'El archivo no puede superar los 15 MB.'
            )

        encabezado = archivo.read(5)
        archivo.seek(0)

        if encabezado != b'%PDF-':
            raise ValidationError(
                'El archivo seleccionado no contiene '
                'una estructura PDF válida.'
            )

        return archivo

class ConfiguracionSalarioContractualForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionSalarioContractual
        fields = [
            'nombre', 'monto_diario', 'vigencia_inicio', 'vigencia_fin',
            'fundamento_observaciones', 'activa',
        ]
        widgets = {
            'vigencia_inicio': forms.DateInput(attrs={'type': 'date'}),
            'vigencia_fin': forms.DateInput(attrs={'type': 'date'}),
            'fundamento_observaciones': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean(self):
        cleaned_data = super().clean()
        if not self.instance.pk or not self.instance.contratos.exists():
            return cleaned_data

        original = ConfiguracionSalarioContractual.objects.get(pk=self.instance.pk)
        for field_name in ('monto_diario', 'vigencia_inicio'):
            if cleaned_data.get(field_name) != getattr(original, field_name):
                self.add_error(
                    field_name,
                    'Este valor ya fue aplicado a contratos y no puede modificarse. '
                    'Crea una nueva vigencia.',
                )

        vigencia_fin = cleaned_data.get('vigencia_fin')
        ultima_fecha_contrato = self.instance.contratos.order_by(
            '-fecha_inicio'
        ).values_list('fecha_inicio', flat=True).first()
        if vigencia_fin and ultima_fecha_contrato and vigencia_fin < ultima_fecha_contrato:
            self.add_error(
                'vigencia_fin',
                'La vigencia no puede terminar antes de un contrato que ya utilizó este valor.',
            )
        return cleaned_data


class SalarioMinimoGeneralForm(forms.ModelForm):
    class Meta:
        model = SalarioMinimoGeneral
        fields = [
            'anio',
            'monto_diario',
            'vigencia_inicio',
            'vigencia_fin',
            'fuente_referencia',
            'observaciones',
            'activo',
        ]
        widgets = {
            'vigencia_inicio': forms.DateInput(attrs={'type': 'date'}),
            'vigencia_fin': forms.DateInput(attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = 'form-check-input'
            else:
                field.widget.attrs['class'] = 'form-control'

    def clean(self):
        cleaned_data = super().clean()
        if not self.instance.pk or not self.instance.contratos_validados.exists():
            return cleaned_data

        original = SalarioMinimoGeneral.objects.get(pk=self.instance.pk)
        for field_name in (
            'anio',
            'monto_diario',
            'vigencia_inicio',
            'vigencia_fin',
        ):
            if cleaned_data.get(field_name) != getattr(original, field_name):
                self.add_error(
                    field_name,
                    'Este valor ya fue utilizado para validar contratos y no puede '
                    'modificarse. Registra una nueva vigencia.',
                )
        return cleaned_data
