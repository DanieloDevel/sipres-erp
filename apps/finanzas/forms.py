"""Formularios de administración fiscal y borradores independientes."""

import uuid
import json

from django import forms

from apps.ventas.models import ClaveSAT, Cliente, ClienteFiscal, UnidadSAT

from .models import (
    ConfiguracionFiscalEmisor,
    EmisorFiscal,
    LoteCatalogoSAT,
    PrefacturaConcepto,
    normalizar_rfc,
)
from .services.catalogos_sat import validar_archivo_sat
from .services.prefacturas import configuraciones_vigentes_para_prefactura
from .services.sugerencias_unidades_sat import alias_unidades_sat
from .services.clave_sat_independiente import clave_vigente
from .services.unidades_prefactura import unidades_para_prefactura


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


class LoteCatalogoSATForm(forms.Form):
    tipo = forms.ChoiceField(
        choices=LoteCatalogoSAT.Tipo.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
        label="Catálogo oficial",
    )
    archivo = forms.FileField(
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".xlsx,.xlsm,.csv,.txt"}),
        help_text="Máximo 16 MiB, 100,000 filas y 64 columnas."
    )
    origen_url = forms.URLField(
        max_length=500,
        widget=forms.URLInput(attrs={"class": "form-control", "placeholder": "https://www.sat.gob.mx/..."}),
        label="URL oficial de procedencia",
    )
    version_fuente = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control"}),
        label="Versión publicada",
    )
    fecha_publicacion = forms.DateField(
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        label="Fecha de publicación",
    )


    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        validar_archivo_sat(archivo)
        return archivo


class PrefacturaBorradorForm(forms.Form):
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    configuracion_emisor = forms.ModelChoiceField(
        queryset=ConfiguracionFiscalEmisor.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
        label="Emisor fiscal",
    )
    observaciones = forms.CharField(
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput())
    version_contenido = forms.IntegerField(required=False, widget=forms.HiddenInput())

    def __init__(self, *args, actor, prefactura=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.prefactura = prefactura
        self.fields["cliente"].queryset = Cliente.objects.filter(activo=True).order_by(
            "nombre_comercial"
        )
        self.fields["configuracion_emisor"].queryset = configuraciones_vigentes_para_prefactura()
        self.fields["configuracion_emisor"].label_from_instance = (
            lambda config: f"{config.emisor.alias} · {config.emisor.rfc} · v{config.version}"
        )
        if prefactura:
            self.fields["version_contenido"].required = True
            self.initial.update({
                "cliente": prefactura.expediente.cliente_id,
                "configuracion_emisor": prefactura.configuracion_emisor_id,
                "observaciones": prefactura.observaciones,
                "clave_idempotencia": prefactura.clave_idempotencia,
                "version_contenido": prefactura.version_contenido,
            })
            self.fields["cliente"].disabled = True
        elif not self.is_bound:
            self.initial["clave_idempotencia"] = uuid.uuid4()


class ClaveFiscalIndependienteField(forms.ModelChoiceField):
    def to_python(self, value):
        if isinstance(value, str) and value.startswith("sat:"):
            catalogada = clave_vigente(value[4:])
            if catalogada is None:
                raise forms.ValidationError("Selecciona una clave SAT vigente del catálogo local.")
            # Referencia temporal, sin escrituras durante la validación del formulario.
            return ClaveSAT(clave=catalogada.clave, descripcion=catalogada.descripcion, activo=False)
        referencia = super().to_python(value)
        if referencia is not None and clave_vigente(referencia.clave) is None:
            raise forms.ValidationError("Selecciona una clave SAT vigente del catálogo local.")
        return referencia


class PrefacturaConceptoForm(forms.Form):
    descripcion = forms.CharField(
        max_length=4000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )
    clave_sat_catalogo = ClaveFiscalIndependienteField(
        queryset=ClaveSAT.objects.all().order_by("clave"),
        widget=forms.HiddenInput(),
        label="Clave SAT",
    )
    unidad_sat_catalogo = forms.ModelChoiceField(
        queryset=UnidadSAT.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
        label="Unidad SAT",
    )
    cantidad = forms.DecimalField(
        min_value=0.000001,
        max_digits=18,
        decimal_places=6,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.000001"}),
    )
    valor_unitario = forms.DecimalField(
        min_value=0.000001,
        max_digits=18,
        decimal_places=6,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.000001"}),
    )
    tratamiento_fiscal = forms.ChoiceField(
        choices=PrefacturaConcepto.TratamientoFiscal.choices,
        initial=PrefacturaConcepto.TratamientoFiscal.IVA_16,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unidad_sat_catalogo"].queryset = unidades_para_prefactura()
        self.fields["unidad_sat_catalogo"].widget.attrs["data-unidad-aliases"] = json.dumps(alias_unidades_sat())
        # El HTML solo recibe la clave seleccionada, nunca 53 mil opciones.
        # El ModelChoiceField sigue validando la PK y la vigencia al guardar.
        clave_id = (
            self.data.get(self.add_prefix("clave_sat_catalogo"))
            if self.is_bound else self.initial.get("clave_sat_catalogo")
        )
        self.clave_sat_seleccionada = None
        valor = str(clave_id or "")
        if len(valor) <= 20 and valor.isascii() and valor.isdecimal():
            self.clave_sat_seleccionada = (
                ClaveSAT.objects.filter(pk=int(valor))
                .values("clave", "descripcion").first()
            )
        elif valor.startswith("sat:"):
            catalogada = clave_vigente(valor[4:])
            if catalogada:
                self.clave_sat_seleccionada = {"clave": catalogada.clave, "descripcion": catalogada.descripcion}


PrefacturaConceptoFormSet = forms.formset_factory(
    PrefacturaConceptoForm,
    extra=0,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


class VersionFiscalReceptorForm(forms.Form):
    cliente = forms.ModelChoiceField(
        queryset=Cliente.objects.filter(activo=True).order_by("nombre_comercial"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    rfc = forms.CharField(max_length=13, widget=forms.TextInput(attrs={"class": "form-control"}))
    razon_social = forms.CharField(
        max_length=220, widget=forms.TextInput(attrs={"class": "form-control"})
    )
    regimen_fiscal = forms.ChoiceField(
        choices=ClienteFiscal.RegimenFiscal.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    codigo_postal_fiscal = forms.CharField(
        max_length=5, widget=forms.TextInput(attrs={"class": "form-control", "maxlength": 5})
    )
    domicilio_fiscal = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 3})
    )
    correo_facturacion = forms.EmailField(
        required=False, widget=forms.EmailInput(attrs={"class": "form-control"})
    )
    motivo = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def datos_fiscales(self):
        return {
            campo: self.cleaned_data[campo]
            for campo in (
                "rfc", "razon_social", "regimen_fiscal", "codigo_postal_fiscal",
                "domicilio_fiscal", "correo_facturacion",
            )
        }
