from django import forms
from django.forms import formset_factory

from apps.recursos_humanos.models import Trabajador

from .models import AlmacenFisico, ExistenciaAlmacen


class EntregaInternaForm(forms.Form):
    trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        widget=forms.Select(attrs={"class": "sipres-select"}),
    )
    vale_fisico_autorizado = forms.BooleanField(
        label="Confirmo que el vale físico está firmado por el trabajador y por la jefa de Ventas o superior autorizado",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    evidencia = forms.FileField(
        label="Fotografía del vale y materiales",
        widget=forms.ClearableFileInput(attrs={
            "class": "sipres-input", "accept": "image/jpeg,image/png,image/webp",
            "capture": "environment",
        }),
    )
    observaciones = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "sipres-textarea", "rows": 2}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trabajador"].queryset = Trabajador.objects.filter(
            activo=True, empresa__nombre_comercial__iexact="GDS",
        ).select_related("empresa", "area", "puesto").order_by(
            "apellido_paterno", "apellido_materno", "nombre",
        )


class EntregaInternaDetalleForm(forms.Form):
    existencia = forms.ModelChoiceField(
        queryset=ExistenciaAlmacen.objects.none(),
        widget=forms.Select(attrs={"class": "sipres-select"}),
    )
    cantidad = forms.DecimalField(
        min_value=0.01, max_digits=12, decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "sipres-input", "min": "0.01", "step": "0.01"}),
    )
    requiere_devolucion = forms.BooleanField(
        required=False, label="Requiere cambio/devolución",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    material_devuelto = forms.CharField(
        required=False, max_length=255,
        widget=forms.TextInput(attrs={"class": "sipres-input", "placeholder": "Material anterior recibido"}),
    )
    cantidad_devuelta = forms.DecimalField(
        required=False, min_value=0, max_digits=12, decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "sipres-input", "min": "0", "step": "0.01"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["existencia"].queryset = ExistenciaAlmacen.objects.filter(
            activo=True, cantidad_disponible__gt=0,
            ubicacion__activo=True, ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa=AlmacenFisico.Empresa.GDS,
            producto__activo=True,
        ).select_related("producto", "ubicacion__almacen").order_by(
            "producto__nombre", "ubicacion__almacen__nombre", "ubicacion__nombre",
        )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("requiere_devolucion"):
            if not (cleaned.get("material_devuelto") or "").strip():
                self.add_error("material_devuelto", "Describe el material anterior recibido.")
            if not cleaned.get("cantidad_devuelta") or cleaned["cantidad_devuelta"] <= 0:
                self.add_error("cantidad_devuelta", "Indica una cantidad devuelta mayor que cero.")
        else:
            cleaned["material_devuelto"] = ""
            cleaned["cantidad_devuelta"] = 0
        return cleaned


EntregaInternaDetalleFormSet = formset_factory(
    EntregaInternaDetalleForm, extra=3, min_num=1, validate_min=True, can_delete=True,
)
