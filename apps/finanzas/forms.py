"""Formularios administrativos del catálogo fiscal."""

from django import forms

from .models import ConfiguracionFiscalEmisor, EmisorFiscal, normalizar_rfc


class EmisorFiscalForm(forms.ModelForm):
    def clean_rfc(self):
        return normalizar_rfc(self.cleaned_data["rfc"])

    class Meta:
        model = EmisorFiscal
        fields = ("empresa", "rfc", "alias", "tipo_persona", "orden")
        widgets = {
            "empresa": forms.Select(attrs={"class": "form-select"}),
            "rfc": forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
            "alias": forms.TextInput(attrs={"class": "form-control"}),
            "tipo_persona": forms.Select(attrs={"class": "form-select"}),
            "orden": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
        }


class ConfiguracionFiscalEmisorForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionFiscalEmisor
        fields = (
            "razon_social", "regimen_fiscal", "codigo_postal_expedicion",
            "observaciones",
        )
        widgets = {
            "razon_social": forms.TextInput(attrs={"class": "form-control"}),
            "regimen_fiscal": forms.TextInput(attrs={"class": "form-control", "maxlength": 3}),
            "codigo_postal_expedicion": forms.TextInput(attrs={"class": "form-control", "maxlength": 5}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }
