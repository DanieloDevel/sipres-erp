from django import forms
from .models import DependenciaLicitacion
from .campos_tipo import CampoTipo, TIPOS_ORGANISMO


class DependenciaForm(forms.ModelForm):
    tipo = CampoTipo(TIPOS_ORGANISMO, label="Tipo de organismo")

    class Meta:
        model = DependenciaLicitacion
        fields = ("nombre", "siglas", "tipo", "rfc", "entidad_federativa", "municipio",
                  "sitio_web", "correo_contacto", "telefono", "observaciones", "activa")
        labels = {"nombre": "Nombre de la dependencia", "siglas": "Siglas", "tipo": "Tipo de organismo",
                  "rfc": "RFC", "entidad_federativa": "Entidad federativa", "municipio": "Municipio",
                  "sitio_web": "Sitio web", "correo_contacto": "Correo de contacto",
                  "telefono": "Teléfono", "observaciones": "Observaciones", "activa": "Dependencia activa"}
        widgets = {"observaciones": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs["class"] = "form-check-input" if isinstance(campo.widget, forms.CheckboxInput) else "form-control"

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        if not nombre:
            raise forms.ValidationError("Indique el nombre de la dependencia.")
        return nombre


class ConfiguracionEmpresaForm(forms.Form):
    habilitada = forms.BooleanField(required=False)
    predeterminada = forms.BooleanField(required=False)
    observaciones = forms.CharField(required=False, widget=forms.Textarea)

    def clean(self):
        datos = super().clean()
        if datos.get("predeterminada") and not datos.get("habilitada"):
            raise forms.ValidationError("La empresa predeterminada debe estar habilitada.")
        return datos
