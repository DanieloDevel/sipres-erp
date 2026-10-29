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


class ConciliarSerieFolioForm(forms.Form):
    serie_id = forms.IntegerField(required=False, widget=forms.HiddenInput())
    clave = forms.CharField(
        label="Clave interna de la serie",
        max_length=40,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    serie_codigo = forms.CharField(
        label="Serie",
        max_length=20,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    sucursal = forms.CharField(
        label="Sucursal",
        max_length=20,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    prefijo = forms.CharField(
        label="Prefijo completo",
        max_length=40,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. DEMO/XAL-"}),
    )
    ancho_numerico = forms.IntegerField(
        label="Ancho numérico",
        min_value=1,
        max_value=12,
        initial=5,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    ultimo_consecutivo_protegido = forms.IntegerField(
        label="Último consecutivo protegido",
        min_value=1,
        widget=forms.NumberInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    observaciones = forms.CharField(
        label="Fuente y alcance de la conciliación",
        max_length=2000,
        widget=forms.Textarea(attrs={
            "class": "form-control", "rows": 4,
            "placeholder": "Describe la libreta revisada, fecha de corte y responsable.",
        }),
    )
    confirmacion = forms.BooleanField(
        label=(
            "Confirmo que el corte fue revisado contra la libreta física y que "
            "los números protegidos no deben volver a asignarse."
        ),
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, serie=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.serie = serie
        if serie and not self.is_bound:
            self.initial.update({
                "serie_id": serie.pk,
                "clave": serie.clave,
                "serie_codigo": serie.serie,
                "sucursal": serie.sucursal,
                "prefijo": serie.prefijo,
                "ancho_numerico": serie.ancho_numerico,
                "ultimo_consecutivo_protegido": serie.ultimo_consecutivo_protegido,
                "observaciones": serie.observaciones_conciliacion,
            })
        if serie:
            for nombre in ("clave", "serie_codigo", "sucursal", "prefijo", "ancho_numerico"):
                self.fields[nombre].widget.attrs["readonly"] = True

    def clean(self):
        datos = super().clean()
        if self.serie and datos.get("serie_id") != self.serie.pk:
            raise forms.ValidationError("La serie enviada no corresponde a la seleccionada.")
        if self.serie and self.serie.ultimo_consecutivo_protegido is not None:
            corte = datos.get("ultimo_consecutivo_protegido")
            if corte is not None and corte < self.serie.ultimo_consecutivo_protegido:
                self.add_error(
                    "ultimo_consecutivo_protegido",
                    "El punto de corte no puede reducirse.",
                )
        return datos
