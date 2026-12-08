from decimal import Decimal
from django import forms
from django.forms import formset_factory
from .models import UbicacionAlmacen, RegularizacionLongitudinalAlmacen
from .services.captura_longitudinal import ESTADOS
from .services.precision_cantidades import metraje_decimal


class CabeceraMedicionForm(forms.Form):
    clave = forms.UUIDField(widget=forms.HiddenInput)
    justificacion = forms.CharField(label="Motivo de la medición", max_length=500, widget=forms.Textarea(attrs={"class":"form-control", "rows":2}))


class FilaMedicionForm(forms.Form):
    estado = forms.ChoiceField(label="Presentación y estado", choices=(("", "Seleccionar"),)+ESTADOS, widget=forms.Select(attrs={"class":"form-select"}))
    metraje = forms.CharField(label="Metraje (m)", max_length=32, widget=forms.TextInput(attrs={"class":"form-control", "inputmode":"decimal", "placeholder":"1.35"}))
    ubicacion = forms.ModelChoiceField(label="Ubicación física", queryset=UbicacionAlmacen.objects.none(), widget=forms.Select(attrs={"class":"form-select"}))
    observaciones = forms.CharField(label="Observaciones", required=False, max_length=250, widget=forms.TextInput(attrs={"class":"form-control"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ubicacion"].queryset = UbicacionAlmacen.objects.filter(activo=True, almacen__activo=True, almacen__empresa__in=["GDS","OSFRA"]).select_related("almacen")

    def clean_metraje(self):
        return metraje_decimal(self.cleaned_data["metraje"])


MedicionFormSet = formset_factory(FilaMedicionForm, extra=1, min_num=1, max_num=100, validate_min=True, validate_max=True, absolute_max=100, can_delete=True)


class PrepararInventarioForm(forms.Form):
    captura = forms.ModelChoiceField(queryset=RegularizacionLongitudinalAlmacen.objects.none(), label='Medición completa a incorporar', widget=forms.Select(attrs={'class':'form-select'}))
    motivo = forms.CharField(max_length=500, label='Justificación de la preparación', widget=forms.Textarea(attrs={'class':'form-control','rows':3}))
    confirmar = forms.BooleanField(label='Confirmo que esta medición corresponde al inventario físico completo del producto y que no se modifica el stock convencional.')

    def __init__(self, *args, producto, **kwargs):
        super().__init__(*args, **kwargs)
        capturas = producto.regularizaciones_longitudinales.filter(clave_captura__isnull=False).order_by('-pk')
        ultima = capturas.values_list('pk', flat=True).first()
        self.fields['captura'].queryset = capturas.filter(pk=ultima)
        self.fields['captura'].label_from_instance = lambda x: f'Captura #{x.pk} · {x.creado_en:%d/%m/%Y} · {x.metraje_verificado} m · {len(x.detalle_medicion)} unidades'


class ActivarInventarioLongitudinalForm(forms.Form):
    confirmar = forms.BooleanField(
        label=(
            'Confirmo que las unidades físicas fueron verificadas y que el saldo '
            'agregado será sustituido por su metraje total.'
        )
    )


class OperacionLongitudinalForm(forms.Form):
    version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    clave = forms.UUIDField(widget=forms.HiddenInput)
    motivo = forms.CharField(max_length=500, label='Motivo / referencia', widget=forms.Textarea(attrs={'class':'form-control','rows':3}))
    estado = forms.ChoiceField(choices=ESTADOS, label='Presentación y estado', widget=forms.Select(attrs={'class':'form-select'}))
    metraje = forms.CharField(max_length=32, label='Metraje (m)', widget=forms.TextInput(attrs={'class':'form-control','inputmode':'decimal'}))
    ubicacion = forms.ModelChoiceField(queryset=UbicacionAlmacen.objects.none(), label='Ubicación física', widget=forms.Select(attrs={'class':'form-select'}))

    def __init__(self, *args, tipo, **kwargs):
        super().__init__(*args, **kwargs)
        self.tipo = tipo
        if tipo != 'ENTRADA':
            self.fields.pop('estado')
        else:
            self.fields.pop('version')
            self.fields['motivo'].required = False
            self.fields['motivo'].label = 'Observaciones (opcional)'
            self.order_fields(['clave', 'estado', 'metraje', 'ubicacion', 'motivo'])
        if tipo == 'AJUSTE':
            self.fields.pop('ubicacion')
        else:
            self.fields['ubicacion'].queryset = UbicacionAlmacen.objects.filter(activo=True, almacen__activo=True, almacen__empresa__in=['GDS','OSFRA']).select_related('almacen')
        if tipo == 'TRASLADO':
            self.fields.pop('metraje')

    def clean_metraje(self):
        return metraje_decimal(self.cleaned_data['metraje'], permite_cero=self.tipo == 'AJUSTE')


class EntradaContextualLongitudinalForm(forms.Form):
    ubicacion_id = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    clave = forms.UUIDField(widget=forms.HiddenInput)
    motivo = forms.CharField(max_length=500, label='Motivo o referencia de la entrada',
        widget=forms.Textarea(attrs={'class':'form-control','rows':3}))


class FilaEntradaContextualLongitudinalForm(forms.Form):
    estado = forms.ChoiceField(choices=ESTADOS, label='Presentación', widget=forms.Select(attrs={'class':'form-select'}))
    metraje = forms.DecimalField(min_value=Decimal("0.001"), max_digits=13, decimal_places=3, label='Metros por unidad',
        widget=forms.NumberInput(attrs={'class':'form-control','min':'0.001','step':'0.001'}))
    cantidad = forms.IntegerField(min_value=1, max_value=100, initial=1, label='Cantidad', widget=forms.NumberInput(attrs={'class':'form-control','min':'1','max':'100'}))


class BaseEntradaContextualLongitudinalFormSet(forms.BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if sum(f.cleaned_data.get('cantidad', 0) for f in self.forms if not f.cleaned_data.get('DELETE')) > 100:
            raise forms.ValidationError('Máximo 100 presentaciones por entrada.')


EntradaContextualLongitudinalFormSet = formset_factory(FilaEntradaContextualLongitudinalForm,
    formset=BaseEntradaContextualLongitudinalFormSet, extra=0, min_num=1, max_num=100,
    validate_min=True, validate_max=True, absolute_max=100, can_delete=True)
