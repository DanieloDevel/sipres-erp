import uuid

from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.core.validadores_archivos import validar_archivo_privado
from apps.compras.models import PartidaRecepcionCompra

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

    def clean_nombre(self):
        nombre = " ".join((self.cleaned_data.get('nombre') or '').split())
        duplicada = CategoriaAlmacen.objects.filter(nombre__iexact=nombre)
        if self.instance.pk:
            duplicada = duplicada.exclude(pk=self.instance.pk)
        if duplicada.exists():
            raise forms.ValidationError('Ya existe una categoría con este nombre.')
        return nombre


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

    def clean_nombre(self):
        return " ".join((self.cleaned_data.get('nombre') or '').split())

    def clean_clave(self):
        clave = (self.cleaned_data.get('clave') or '').strip().upper()
        duplicada = UnidadMedidaAlmacen.objects.filter(clave__iexact=clave)
        if self.instance.pk:
            duplicada = duplicada.exclude(pk=self.instance.pk)
        if duplicada.exists():
            raise forms.ValidationError('Ya existe una unidad con esta clave.')
        return clave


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
            'cara',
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
            'cara': forms.Select(attrs={'class': 'form-select'}),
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

    def clean(self):
        cleaned = super().clean()
        almacen = cleaned.get('almacen')
        tipo = cleaned.get('tipo_ubicacion')
        rack = (cleaned.get('rack') or '').strip()
        cara = cleaned.get('cara') or None
        espacio = cleaned.get('espacio')
        nivel = cleaned.get('nivel')

        if cara and tipo != UbicacionAlmacen.TipoUbicacion.RACK:
            self.add_error('cara', 'La cara física solamente aplica a ubicaciones tipo Rack.')
        if cara and (not rack or not espacio):
            self.add_error('cara', 'Para indicar una cara también captura rack y espacio.')
        if rack and cara and espacio and almacen:
            duplicada = UbicacionAlmacen.objects.filter(
                almacen=almacen, rack__iexact=rack, cara=cara,
                espacio=espacio, nivel=nivel,
            )
            if self.instance.pk:
                duplicada = duplicada.exclude(pk=self.instance.pk)
            if duplicada.exists():
                raise forms.ValidationError(
                    'Ya existe una ubicación con el mismo almacén, rack, cara, espacio y nivel.'
                )
            rack_normalizado = ' '.join(parte.capitalize() for parte in rack.split())
            cleaned['rack'] = rack_normalizado
            cleaned['nombre'] = f"{rack_normalizado} · {dict(UbicacionAlmacen.Cara.choices)[cara]} · Espacio {espacio}"
            prefijo = ''.join(caracter if caracter.isalnum() else '-' for caracter in rack_normalizado.upper()).strip('-')
            empresa = almacen.empresa.upper()
            almacen_codigo = ''.join(
                caracter if caracter.isalnum() else '-'
                for caracter in almacen.nombre.upper().replace('É', 'E')
            ).strip('-')
            if almacen.nombre.casefold() == 'almacén principal'.casefold():
                almacen_codigo = 'PRINCIPAL'
            elif almacen.nombre.casefold() == 'almacén trasero'.casefold():
                almacen_codigo = 'TRASERO'
            cleaned['codigo'] = f"{empresa}-{almacen_codigo}-{prefijo}-{cara}-E{espacio:02d}"
        return cleaned

class ProductoAlmacenForm(forms.ModelForm):
    codigo_estimado = forms.CharField(
        label='Código interno', required=False, disabled=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
            'aria-describedby': 'codigoProductoAyuda',
        }),
    )
    almacen = forms.ModelChoiceField(
        queryset=AlmacenFisico.objects.none(), required=False,
        empty_label='Selecciona almacén físico',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    class Meta:
        model = ProductoAlmacen
        fields = [
            'codigo_estimado',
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
            'modalidad_inventario',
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
            'ubicacion_predeterminada': forms.HiddenInput(),
            'modalidad_inventario': forms.Select(attrs={'class': 'form-select'}),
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
        if self.instance and self.instance.pk:
            self.fields['codigo_estimado'].initial = self.instance.codigo
        else:
            from .services.codigos_producto import siguiente_codigo_producto
            self.fields['codigo_estimado'].initial = siguiente_codigo_producto()
        categoria_asignada = self.instance.categoria_id if self.instance and self.instance.pk else None
        unidad_asignada = self.instance.unidad_id if self.instance and self.instance.pk else None
        categorias = CategoriaAlmacen.objects.filter(activo=True)
        unidades = UnidadMedidaAlmacen.objects.filter(activo=True)
        if categoria_asignada:
            categorias = CategoriaAlmacen.objects.filter(
                Q(activo=True) | Q(pk=categoria_asignada)
            )
        if unidad_asignada:
            unidades = UnidadMedidaAlmacen.objects.filter(
                Q(activo=True) | Q(pk=unidad_asignada)
            )
        self.fields['categoria'].queryset = categorias.order_by('nombre')
        self.fields['unidad'].queryset = unidades.order_by('nombre', 'clave')
        if not self.instance.pk:
            self.fields['unidad'].required = False
        self.metro_catalogo = unidades.filter(clave='M', activo=True).first()
        if self.instance.pk and self.instance.control_longitudinal:
            self.fields['unidad'].disabled = True
            self.fields['unidad'].help_text = 'Unidad protegida por el control longitudinal activo.'
        self.fields['almacen'].queryset = AlmacenFisico.objects.filter(
            activo=True, empresa__in=AlmacenFisico.Empresa.values,
        ).order_by('empresa', 'nombre')
        if not mostrar_ubicacion_predeterminada:
            self.fields.pop('ubicacion_predeterminada', None)
            self.fields.pop('almacen', None)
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
            ubicacion_id = self.data.get('ubicacion_predeterminada') if self.is_bound else None
            if not ubicacion_id and self.instance and self.instance.pk:
                ubicacion_id = self.instance.ubicacion_predeterminada_id
            almacen_id = self.data.get('almacen') if self.is_bound else None
            if not almacen_id and ubicacion_id:
                ubicacion = self.fields['ubicacion_predeterminada'].queryset.filter(pk=ubicacion_id).first()
                almacen_id = ubicacion.almacen_id if ubicacion else None
            if almacen_id:
                self.initial.setdefault('almacen', almacen_id)
        # Compatibilidad con altas contextuales y clientes anteriores sin este campo.
        # Ausencia conserva el valor anterior; un valor explícito inválido se rechaza.
        self.fields['modalidad_inventario'].required = False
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

    def clean(self):
        cleaned = super().clean()
        if not self.has_error('modalidad_inventario') and not cleaned.get('modalidad_inventario'):
            cleaned['modalidad_inventario'] = self.instance.modalidad_inventario
        if not self.instance.pk:
            if cleaned.get('modalidad_inventario') == ProductoAlmacen.ModalidadInventario.LONGITUDINAL:
                if self.metro_catalogo is None:
                    self.add_error('unidad', 'Se requiere la unidad M (Metro) activa.')
                elif not self.has_error('unidad'):
                    cleaned['unidad'] = self.metro_catalogo
            elif not cleaned.get('unidad') and not self.has_error('unidad'):
                self.add_error('unidad', 'Selecciona la unidad de medida.')
        almacen = cleaned.get('almacen')
        ubicacion = cleaned.get('ubicacion_predeterminada')
        if almacen and not ubicacion:
            self.add_error('ubicacion_predeterminada', 'Selecciona una ubicación o deja ambos campos vacíos.')
        if ubicacion and not ubicacion.es_operativa:
            self.add_error('ubicacion_predeterminada', 'La ubicación seleccionada no está operativa.')
        elif ubicacion and almacen and ubicacion.almacen_id != almacen.pk:
            self.add_error('ubicacion_predeterminada', 'La ubicación no pertenece al almacén indicado.')
        return cleaned

    def save(self, commit=True):
        producto = super().save(commit=False)
        if producto._state.adding and producto.es_longitudinal:
            producto.control_longitudinal = True
            producto.activacion_longitudinal_en = timezone.now()
            producto._alta_longitudinal_directa = True
        if commit and producto._state.adding:
            from .services.codigos_producto import crear_producto_con_codigo_automatico
            with crear_producto_con_codigo_automatico(producto):
                pass
            self.save_m2m()
        elif commit:
            producto.save()
            self.save_m2m()
        return producto


class EntradaProductoPredeterminadoForm(forms.Form):
    seleccion_producto = forms.CharField(required=False, widget=forms.HiddenInput())
    cantidad = forms.DecimalField(max_digits=13, decimal_places=3, min_value=0.001,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0.001', 'step': '0.001'}))
    motivo = forms.CharField(widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3,
        'placeholder': 'Motivo y referencia de la entrada'}))
    evidencia = forms.FileField(required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control'}))
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault('clave_idempotencia', uuid.uuid4())

    def clean_evidencia(self):
        return validar_archivo_privado(
            self.cleaned_data.get("evidencia"), permitir_pdf=True
        )


class AltaContextualCompraForm(EntradaProductoPredeterminadoForm):
    crear_producto = forms.BooleanField(required=False)
    producto = forms.ModelChoiceField(
        queryset=ProductoAlmacen.objects.none(), required=False,
        empty_label="Selecciona un producto existente",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    ubicacion = forms.ModelChoiceField(
        queryset=UbicacionAlmacen.objects.none(), required=False,
        empty_label="Selecciona la ubicación física",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    partida_recepcion = forms.ModelChoiceField(
        queryset=PartidaRecepcionCompra.objects.none(), required=False,
        empty_label="Sin recepción formal vinculada",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, validacion=None, recepciones=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.validacion = validacion
        self.fields["producto"].queryset = ProductoAlmacen.objects.filter(
            activo=True
        ).select_related("unidad", "ubicacion_predeterminada").order_by("nombre", "codigo")
        self.fields["ubicacion"].queryset = UbicacionAlmacen.objects.filter(
            activo=True, almacen__activo=True
        ).select_related("almacen").order_by("almacen__nombre", "nombre")
        if recepciones is not None:
            self.fields["partida_recepcion"].queryset = recepciones
        if validacion and validacion.producto_exacto_id:
            self.initial.setdefault("producto", validacion.producto_exacto_id)
            self.initial.setdefault(
                "ubicacion", validacion.producto_exacto.ubicacion_predeterminada_id
            )

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("crear_producto") and not cleaned.get("producto"):
            self.add_error("producto", "Selecciona el producto verificado o crea uno nuevo.")
        return cleaned


class ProductoAltaContextualCompraForm(ProductoAlmacenForm):
    """Alta normal del catálogo con ubicación visible en el flujo contextual."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ubicacion_predeterminada"].widget = forms.Select(
            attrs={"class": "form-select"},
            choices=self.fields["ubicacion_predeterminada"].choices,
        )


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
            'observaciones',
            'activo',
        ]

        widgets = {
            'producto': forms.HiddenInput(),
            'ubicacion': forms.HiddenInput(),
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


class ExistenciaAlmacenMetadataForm(forms.ModelForm):
    """Edita metadatos sin simular un traslado o ajuste de saldos."""

    class Meta:
        model = ExistenciaAlmacen
        fields = ["observaciones", "activo"]
        widgets = {
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class AjusteInventarioForm(forms.Form):
    conteo_fisico = forms.DecimalField(
        label="Conteo físico final",
        max_digits=13,
        decimal_places=3,
        min_value=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.001"}),
    )
    motivo = forms.CharField(
        label="Motivo del ajuste",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    contexto_operacion = forms.CharField(widget=forms.HiddenInput())
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("clave_idempotencia", uuid.uuid4())

    def clean_evidencia(self):
        return validar_archivo_privado(
            self.cleaned_data.get("evidencia"), permitir_pdf=True
        )


class TrasladoInventarioForm(forms.Form):
    class GestionOrigen:
        CONSERVAR = "CONSERVAR"
        OCULTAR = "OCULTAR"

    almacen_destino = forms.ModelChoiceField(
        label="Almacén de destino",
        queryset=AlmacenFisico.objects.none(),
        empty_label="Selecciona un almacén operativo",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    ubicacion_destino = forms.ModelChoiceField(
        label="Ubicación de destino",
        queryset=UbicacionAlmacen.objects.none(),
        widget=forms.HiddenInput(),
    )
    cantidad = forms.DecimalField(
        max_digits=13,
        decimal_places=3,
        min_value=0.001,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.001", "step": "0.001"}),
    )
    motivo = forms.CharField(
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    contexto_operacion = forms.CharField(widget=forms.HiddenInput())
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput())
    gestion_posicion_origen = forms.ChoiceField(
        required=False,
        initial=GestionOrigen.CONSERVAR,
        choices=(
            (GestionOrigen.CONSERVAR, "Conservar visible con saldo cero"),
            (GestionOrigen.OCULTAR, "Ocultar la posición vacía del listado habitual"),
        ),
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, existencia=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("clave_idempotencia", uuid.uuid4())
        self.fields["almacen_destino"].queryset = AlmacenFisico.objects.filter(
            activo=True,
            empresa__in=AlmacenFisico.Empresa.values,
        ).order_by("empresa", "nombre")
        ubicaciones = UbicacionAlmacen.objects.select_related("almacen").filter(
            activo=True,
            almacen__activo=True,
            almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        if existencia:
            ubicaciones = ubicaciones.exclude(pk=existencia.ubicacion_id)
        self.fields["ubicacion_destino"].queryset = ubicaciones.order_by(
            "almacen__empresa", "almacen__nombre", "rack", "espacio", "nombre"
        )
        ubicacion_id = self.data.get("ubicacion_destino") if self.is_bound else self.initial.get("ubicacion_destino")
        if ubicacion_id:
            ubicacion = ubicaciones.filter(pk=ubicacion_id).first()
            if ubicacion:
                self.initial.setdefault("almacen_destino", ubicacion.almacen_id)

    def clean(self):
        cleaned = super().clean()
        almacen = cleaned.get("almacen_destino")
        ubicacion = cleaned.get("ubicacion_destino")
        if ubicacion and almacen and ubicacion.almacen_id != almacen.pk:
            self.add_error(
                "ubicacion_destino",
                "La ubicación seleccionada no pertenece al almacén de destino.",
            )
        return cleaned

    def clean_evidencia(self):
        return validar_archivo_privado(
            self.cleaned_data.get("evidencia"), permitir_pdf=True
        )


class EntradaManualInventarioForm(forms.Form):
    producto = forms.ModelChoiceField(
        queryset=ProductoAlmacen.objects.none(),
        widget=forms.HiddenInput(),
    )
    almacen = forms.ModelChoiceField(
        queryset=AlmacenFisico.objects.none(),
        empty_label='Selecciona almacén físico',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    ubicacion = forms.ModelChoiceField(
        queryset=UbicacionAlmacen.objects.none(),
        widget=forms.HiddenInput(),
    )
    cantidad = forms.DecimalField(
        max_digits=13,
        decimal_places=3,
        min_value=0.001,
        widget=forms.NumberInput(
            attrs={'class': 'form-control', 'min': '0.001', 'step': '0.001'}
        ),
    )
    motivo = forms.CharField(
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Motivo y referencia de la entrada',
            }
        )
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control'}),
    )
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        producto_inicial = kwargs.pop('producto_inicial', None)
        super().__init__(*args, **kwargs)
        self.fields['almacen'].queryset = AlmacenFisico.objects.filter(
            activo=True,
            empresa__in=AlmacenFisico.Empresa.values,
        ).order_by('empresa', 'nombre')
        self.fields['producto'].queryset = ProductoAlmacen.objects.filter(activo=True)

        almacen_id = self.data.get('almacen') if self.is_bound else self.initial.get('almacen')
        ubicacion_id = self.data.get('ubicacion') if self.is_bound else self.initial.get('ubicacion')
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

        if producto_inicial and not self.is_bound:
            self.initial.setdefault('producto', producto_inicial.pk)
            if producto_inicial.ubicacion_predeterminada_id:
                ubicacion = producto_inicial.ubicacion_predeterminada
                if ubicacion.es_operativa:
                    self.initial.setdefault('almacen', ubicacion.almacen_id)
                    self.initial.setdefault('ubicacion', ubicacion.pk)
                    self.fields['ubicacion'].queryset = UbicacionAlmacen.objects.filter(
                        pk=ubicacion.pk
                    ).select_related('almacen')

    def clean_evidencia(self):
        return validar_archivo_privado(
            self.cleaned_data.get("evidencia"), permitir_pdf=True
        )
        self.initial.setdefault('clave_idempotencia', uuid.uuid4())

    def clean(self):
        datos = super().clean()
        almacen = datos.get('almacen')
        ubicacion = datos.get('ubicacion')
        if ubicacion and (
            not ubicacion.es_operativa
            or not almacen
            or ubicacion.almacen_id != almacen.pk
        ):
            self.add_error(
                'ubicacion',
                'Selecciona una ubicación operativa del almacén indicado.',
            )
        return datos
