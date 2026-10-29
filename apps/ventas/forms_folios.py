"""Formularios administrativos del registro de folios de cotizacion."""

from django import forms
from django.contrib.auth import get_user_model

from apps.ventas.services.responsables import obtener_cotizadores_ventas

User = get_user_model()


class ReservaFolioExcelForm(forms.Form):
    descripcion = forms.CharField(
        label="Nombre o descripcion de la cotizacion",
        max_length=250,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Ej. Servicio de mantenimiento en oficina",
            "autocomplete": "off",
        }),
    )
    cotizador = forms.ModelChoiceField(
        label="Cotizador responsable",
        queryset=User.objects.none(),
        empty_label="Selecciona un cotizador autorizado",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    observaciones = forms.CharField(
        label="Observaciones (opcional)",
        required=False,
        max_length=1500,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cotizador"].queryset = obtener_cotizadores_ventas()

    def clean_descripcion(self):
        descripcion = self.cleaned_data["descripcion"].strip()
        if not descripcion:
            raise forms.ValidationError("Indica el nombre de la cotizacion.")
        return descripcion


class CancelarReservaFolioForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo de cancelacion",
        max_length=1000,
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 3,
            "placeholder": "Explica por que se cancela esta reserva",
        }),
    )

    def clean_motivo(self):
        motivo = self.cleaned_data["motivo"].strip()
        if not motivo:
            raise forms.ValidationError("El motivo de cancelacion es obligatorio.")
        return motivo


class CorregirFolioExcelForm(ReservaFolioExcelForm):
    """Edita solo metadatos; el folio, serie y consecutivo son inmutables."""
