from django import forms

from .models import (
    AlmacenFisico,
    CategoriaAlmacen,
    UnidadMedidaAlmacen,
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
)


class CategoriaAlmacenForm(forms.ModelForm):
    class Meta:
        model = CategoriaAlmacen
        fields = [
            'nombre',
            'descripcion',
            'activo',
        ]

        widgets = {
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: Redes, CCTV, Cableado, Herramienta'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Descripción opcional de la categoría'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }


class UnidadMedidaAlmacenForm(forms.ModelForm):
    class Meta:
        model = UnidadMedidaAlmacen
        fields = [
            'nombre',
            'clave',
            'descripcion',
            'activo',
        ]

        widgets = {
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: Pieza, Metro, Caja, Lote'
            }),
            'clave': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: PZA, M, CJ, LT'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }


class UbicacionAlmacenForm(forms.ModelForm):
    class Meta:
        model = UbicacionAlmacen
        fields = [
            'almacen',
            'nombre',
            'codigo',
            'descripcion',
            'tipo_ubicacion',
            'rack',
            'espacio',
            'nivel',
            'activo',
        ]

        widgets = {
            'almacen': forms.Select(attrs={
                'class': 'form-select'
            }),
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: Rack A - Espacio 1'
            }),
            'codigo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Código o etiqueta física'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Descripción o referencia física de la ubicación'
            }),
            'tipo_ubicacion': forms.Select(attrs={
                'class': 'form-select'
            }),
            'rack': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: Rack A, Rack B, Bobinero C'
            }),
            'espacio': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '1',
                'placeholder': 'Ejemplo: 1'
            }),
            'nivel': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '1',
                'placeholder': 'Ejemplo: 1'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['almacen'].required = True
        self.fields['almacen'].empty_label = 'Selecciona almacén físico'
        self.fields['almacen'].queryset = AlmacenFisico.objects.filter(
            activo=True,
            empresa__in=AlmacenFisico.Empresa.values,
        ).order_by('empresa', 'nombre')


class ProductoAlmacenForm(forms.ModelForm):
    class Meta:
        model = ProductoAlmacen
        fields = [
            'codigo',
            'sku',
            'codigo_barras',
            'nombre',
            'descripcion',
            'marca',
            'modelo',
            'numero_parte',
            'categoria',
            'unidad',
            'ubicacion_predeterminada',
            'tipo_control',
            'imagen',
            'stock_minimo',
            'maneja_caducidad',
            'maneja_obsolescencia',
            'dias_alerta_caducidad',
            'meses_alerta_obsolescencia',
            'estado_uso',
            'activo',
        ]

        widgets = {
            'codigo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Código interno'
            }),
            'sku': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'SKU opcional'
            }),
            'codigo_barras': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Código de barras opcional'
            }),
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre del producto o material'
            }),
            'descripcion': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Descripción técnica del material'
            }),
            'marca': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Marca'
            }),
            'modelo': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Modelo'
            }),
            'numero_parte': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Número de parte'
            }),
            'categoria': forms.Select(attrs={
                'class': 'form-select'
            }),
            'unidad': forms.Select(attrs={
                'class': 'form-select'
            }),
            'ubicacion_predeterminada': forms.Select(attrs={
                'class': 'form-select'
            }),
            'tipo_control': forms.Select(attrs={
                'class': 'form-select'
            }),
            'imagen': forms.ClearableFileInput(attrs={
                'class': 'form-control'
            }),
            'stock_minimo': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01'
            }),
            'maneja_caducidad': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'maneja_obsolescencia': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'dias_alerta_caducidad': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0'
            }),
            'meses_alerta_obsolescencia': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0'
            }),
            'estado_uso': forms.Select(attrs={
                'class': 'form-select'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        mostrar_ubicacion_predeterminada = kwargs.pop(
            'mostrar_ubicacion_predeterminada', True
        )
        super().__init__(*args, **kwargs)
        if not mostrar_ubicacion_predeterminada:
            self.fields.pop('ubicacion_predeterminada', None)
        else:
            self.fields['ubicacion_predeterminada'].queryset = (
                UbicacionAlmacen.objects.select_related('almacen')
                .filter(
                    activo=True,
                    almacen__activo=True,
                    almacen__empresa__in=AlmacenFisico.Empresa.values,
                )
                .order_by('almacen__empresa', 'almacen__nombre', 'nombre')
            )
        self.fields['tipo_control'].required = True
        self.fields['tipo_control'].choices = [
            ('', 'Selecciona el tipo de control'),
            (
                ProductoAlmacen.TipoControl.CONSUMIBLE,
                ProductoAlmacen.TipoControl.CONSUMIBLE.label,
            ),
            (
                ProductoAlmacen.TipoControl.RETORNABLE,
                ProductoAlmacen.TipoControl.RETORNABLE.label,
            ),
        ]


class ExistenciaAlmacenForm(forms.ModelForm):
    almacen = forms.ModelChoiceField(
        queryset=AlmacenFisico.objects.none(),
        empty_label='Selecciona almacén físico',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = ExistenciaAlmacen
        fields = [
            'producto',
            'ubicacion',
            'cantidad_total',
            'observaciones',
            'activo',
        ]

        widgets = {
            'producto': forms.HiddenInput(),
            'ubicacion': forms.HiddenInput(),
            'cantidad_total': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '0.01'
            }),
            'observaciones': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Observaciones de existencia'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        almacenes = AlmacenFisico.objects.filter(
            activo=True,
            empresa__in=AlmacenFisico.Empresa.values,
        ).order_by('empresa', 'nombre')
        self.fields['almacen'].queryset = almacenes

        producto_id = self.data.get('producto') if self.is_bound else None
        if not producto_id and self.instance and self.instance.pk:
            producto_id = self.instance.producto_id
        self.fields['producto'].queryset = ProductoAlmacen.objects.filter(
            activo=True,
            pk=producto_id,
        )

        almacen_id = self.data.get('almacen') if self.is_bound else None
        ubicacion_id = self.data.get('ubicacion') if self.is_bound else None
        if self.instance and self.instance.pk:
            almacen_id = almacen_id or self.instance.ubicacion.almacen_id
            ubicacion_id = ubicacion_id or self.instance.ubicacion_id
            self.initial.setdefault('almacen', self.instance.ubicacion.almacen_id)

        ubicaciones = UbicacionAlmacen.objects.select_related('almacen').filter(
            activo=True,
            almacen__activo=True,
            almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        if almacen_id:
            ubicaciones = ubicaciones.filter(almacen_id=almacen_id)
        elif ubicacion_id:
            ubicaciones = ubicaciones.filter(pk=ubicacion_id)
        else:
            ubicaciones = ubicaciones.none()
        self.fields['ubicacion'].queryset = ubicaciones.order_by(
            'almacen__empresa', 'almacen__nombre', 'rack', 'espacio', 'nombre'
        )

    def clean(self):
        cleaned_data = super().clean()
        almacen = cleaned_data.get('almacen')
        ubicacion = cleaned_data.get('ubicacion')

        if almacen and (
            not almacen.activo or almacen.empresa not in AlmacenFisico.Empresa.values
        ):
            self.add_error('almacen', 'Selecciona un almacén operativo permitido.')

        if ubicacion:
            if not ubicacion.es_operativa:
                self.add_error('ubicacion', 'La ubicación seleccionada no está activa.')
            elif almacen and ubicacion.almacen_id != almacen.pk:
                self.add_error(
                    'ubicacion',
                    'La ubicación seleccionada no pertenece al almacén indicado.',
                )
        return cleaned_data
