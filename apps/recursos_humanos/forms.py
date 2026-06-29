# apps/recursos_humanos/forms.py
from django import forms
from django.forms import inlineformset_factory

from apps.direccion.models import Empresa

from .models import (
    ConstanciaLaboral,
    ContratoTrabajador,
    DetalleHorarioLaboral,
    DetalleResguardoTrabajador,
    DiaNoLaborable,
    DocumentoTrabajador,
    HorarioLaboral,
    ImportacionAsistencia,
    IncapacidadTrabajador,
    PlantillaDocumento,
    ResguardoTrabajador,
    SolicitudVacaciones,
    Trabajador,
    BajaTrabajador,
)
class TrabajadorForm(forms.ModelForm):
    class Meta:
        model = Trabajador
        fields = [
            'nombre',
            'apellido_paterno',
            'apellido_materno',
            'fecha_nacimiento',
            'nacionalidad',
            'sexo',
            'estado_civil',
            'curp',
            'rfc',
            'nss',
            'telefono',
            'correo',
            'domicilio',
            'conyuge_hijos',
            'beneficiario_nombre',
            'beneficiario_parentesco',
            'estado_cartilla_militar',
            'numero_cartilla_militar',
            'area',
            'puesto',      
            'empresa', 
            'horario_laboral',
            'id_biometrico',
            'fecha_baja',
            'fecha_ingreso',
            'jornada_horas',
            'salario_diario',
            'estado_laboral',
            'tiene_credito_infonavit',
            'numero_credito_infonavit',
            'descuento_infonavit',
            'activo',
            'observaciones',
            'usuario',
        ]

        widgets = {
            'fecha_nacimiento': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_ingreso': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'domicilio': forms.Textarea(attrs={'rows': 2}),
            'conyuge_hijos': forms.Textarea(attrs={'rows': 2}),
            'observaciones': forms.Textarea(attrs={'rows': 2}),
            'fecha_baja': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
        }
        labels = {
            'horario_laboral': 'Horario laboral',
            'id_biometrico': 'ID biométrico',
            'empresa': 'Empresa',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({
                    'class': 'form-check-input'
                })
            else:
                field.widget.attrs.update({
                    'class': 'form-control'
                })

        for field_name in [
            'sexo',
            'estado_civil',
            'estado_cartilla_militar',
            'area',
            'puesto',
            'empresa',
            'horario_laboral',
            'estado_laboral',
        ]:
            if field_name in self.fields:
                self.fields[field_name].widget.attrs.update({
                    'class': 'form-select'
                })

        if 'horario_laboral' in self.fields:
            self.fields['horario_laboral'].queryset = HorarioLaboral.objects.filter(
                activo=True
            ).order_by('nombre')

            self.fields['horario_laboral'].empty_label = 'Selecciona un horario laboral'

        if 'empresa' in self.fields:
            self.fields['empresa'].queryset = Empresa.objects.filter(
                activa=True
            ).order_by('nombre_comercial')

            self.fields['empresa'].empty_label = 'Selecciona una empresa'
        
        if 'puesto' in self.fields:
            self.fields['puesto'].queryset = self.fields['puesto'].queryset.filter(
                activo=True
            ).order_by('nombre')

            self.fields['puesto'].empty_label = 'Selecciona un puesto'
        
        if self.instance and self.instance.pk:
            if self.instance.fecha_nacimiento:
                self.fields['fecha_nacimiento'].initial = self.instance.fecha_nacimiento.strftime('%Y-%m-%d')

            if self.instance.fecha_ingreso:
                self.fields['fecha_ingreso'].initial = self.instance.fecha_ingreso.strftime('%Y-%m-%d')
class PlantillaDocumentoForm(forms.ModelForm):
    class Meta:
        model = PlantillaDocumento
        fields = [
            'nombre',
            'tipo_documento',
            'archivo',
            'descripcion',
            'variables_detectadas',
            'activa',
            'es_predeterminada',
        ]

        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 3}),
            'variables_detectadas': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({
                    'class': 'form-check-input'
                })
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({
                    'class': 'form-select'
                })
            else:
                field.widget.attrs.update({
                    'class': 'form-control'
                })

class ContratoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = ContratoTrabajador
        fields = [
            'trabajador',
            'tipo_contrato',
            'plantilla',
            'observaciones',
        ]

        widgets = {
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['plantilla'].queryset = PlantillaDocumento.objects.filter(
            activa=True
        ).order_by('tipo_documento', 'nombre')

        self.fields['trabajador'].queryset = Trabajador.objects.filter(
            activo=True
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({
                    'class': 'form-select'
                })
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({
                    'class': 'form-check-input'
                })
            else:
                field.widget.attrs.update({
                    'class': 'form-control'
                })

    def clean(self):
        cleaned_data = super().clean()

        trabajador = cleaned_data.get('trabajador')
        tipo_contrato = cleaned_data.get('tipo_contrato')
        plantilla = cleaned_data.get('plantilla')

        if trabajador and tipo_contrato:
            contratos_validos = ContratoTrabajador.objects.filter(
                trabajador=trabajador
            ).exclude(
                estado=ContratoTrabajador.EstadoContrato.CANCELADO
            )

            total_pruebas = contratos_validos.filter(
                tipo_contrato=ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
            ).count()

            tiene_anual = contratos_validos.filter(
                tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO
            ).exists()

            if tiene_anual:
                raise forms.ValidationError(
                    'Este trabajador ya tiene contrato anual registrado. No se puede generar otro contrato dentro del flujo inicial.'
                )

            if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
                if total_pruebas >= 3:
                    raise forms.ValidationError(
                        'Este trabajador ya tiene los 3 contratos de prueba de 30 días. El siguiente contrato debe ser anual.'
                    )

            if tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
                if total_pruebas < 3:
                    raise forms.ValidationError(
                        f'No se puede generar el contrato anual. Primero deben existir los 3 contratos de prueba de 30 días. Actualmente tiene {total_pruebas}/3.'
                    )

        if plantilla and tipo_contrato:
            tipo_plantilla = plantilla.tipo_documento

            if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
                if tipo_plantilla != PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS:
                    self.add_error(
                        'plantilla',
                        'Para contrato de prueba debes seleccionar una plantilla de contrato prueba 30 días.'
                    )

            if tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
                if tipo_plantilla != PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO:
                    self.add_error(
                        'plantilla',
                        'Para contrato de 1 año debes seleccionar una plantilla de contrato 1 año.'
                    )

        return cleaned_data

class ContratoFirmadoForm(forms.ModelForm):
    class Meta:
        model = ContratoTrabajador
        fields = [
            'tipo_firma',
            'archivo_firmado',
            'fecha_firma',
            'observaciones_firma',
        ]

        widgets = {
            'fecha_firma': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'observaciones_firma': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Por ahora dejamos aterrizado el flujo físico.
        self.fields['tipo_firma'].initial = ContratoTrabajador.TipoFirma.AUTOGRAFA_ESCANEADA

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.FileInput):
                field.widget.attrs.update({'class': 'form-control'})
            elif isinstance(field.widget, forms.DateInput):
                field.widget.attrs.update({'class': 'form-control'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

class DocumentoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = DocumentoTrabajador
        fields = [
            'tipo_documento',
            'nombre',
            'archivo',
            'fecha_documento',
            'fecha_vencimiento',
            'observaciones',
            'activo',
        ]

        widgets = {
            'fecha_documento': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_vencimiento': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})


class ResguardoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = ResguardoTrabajador
        fields = [
            'trabajador',
            'responsable_entrega',
            'fecha_entrega',
            'estado',
            'evidencia_fotografica_1',
            'evidencia_fotografica_2',
            'evidencia_fotografica_3',
            'observaciones',
            'activo',
        ]

        widgets = {
            'fecha_entrega': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        trabajador = kwargs.pop('trabajador', None)
        super().__init__(*args, **kwargs)

        if trabajador:
            self.fields['trabajador'].initial = trabajador
            self.fields['trabajador'].disabled = True

        if self.instance and self.instance.pk and self.instance.fecha_entrega:
            self.fields['fecha_entrega'].initial = self.instance.fecha_entrega.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})


class DetalleResguardoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = DetalleResguardoTrabajador
        fields = [
            'tipo_articulo',
            'nombre_articulo',
            'cantidad',
            'talla',
            'color',
            'marca',
            'modelo',
            'numero_serie',
            'descripcion',
        ]

        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            else:
                field.widget.attrs.update({'class': 'form-control'})


DetalleResguardoFormSet = inlineformset_factory(
    ResguardoTrabajador,
    DetalleResguardoTrabajador,
    form=DetalleResguardoTrabajadorForm,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=True
)
class ResguardoFirmadoForm(forms.ModelForm):
    class Meta:
        model = ResguardoTrabajador
        fields = [
            'documento_firmado',
            'fecha_firma',
        ]

        widgets = {
            'fecha_firma': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields['fecha_firma'].initial = self.instance.fecha_firma.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})

class SolicitudVacacionesForm(forms.ModelForm):
    class Meta:
        model = SolicitudVacaciones
        fields = [
            'trabajador',
            'fecha_solicitud',
            'fecha_inicio',
            'fecha_fin',
            'fecha_reintegro',
            'dias_solicitados',
            'motivo',
            'estado',
            'autorizado_por',
            'fecha_autorizacion',
            'observacion_direccion',
            'observaciones_rh',
            'activo',
        ]

        widgets = {
            'fecha_solicitud': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_inicio': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_fin': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_reintegro': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_autorizacion': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'motivo': forms.Textarea(attrs={'rows': 3}),
            'observacion_direccion': forms.Textarea(attrs={'rows': 3}),
            'observaciones_rh': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        trabajador = kwargs.pop('trabajador', None)
        super().__init__(*args, **kwargs)

        if trabajador:
            self.fields['trabajador'].initial = trabajador
            self.fields['trabajador'].disabled = True

        campos_fecha = [
            'fecha_solicitud',
            'fecha_inicio',
            'fecha_fin',
            'fecha_reintegro',
            'fecha_autorizacion',
        ]

        if self.instance and self.instance.pk:
            for campo in campos_fecha:
                valor = getattr(self.instance, campo, None)
                if valor:
                    self.fields[campo].initial = valor.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get('fecha_inicio')
        fecha_fin = cleaned_data.get('fecha_fin')
        fecha_reintegro = cleaned_data.get('fecha_reintegro')
        estado = cleaned_data.get('estado')
        autorizado_por = cleaned_data.get('autorizado_por')
        fecha_autorizacion = cleaned_data.get('fecha_autorizacion')

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error('fecha_fin', 'La fecha final no puede ser menor que la fecha inicial.')

        if fecha_fin and fecha_reintegro and fecha_reintegro <= fecha_fin:
            self.add_error('fecha_reintegro', 'La fecha de reintegro debe ser posterior al último día solicitado.')

        if estado in [
            SolicitudVacaciones.EstadoSolicitud.AUTORIZADA,
            SolicitudVacaciones.EstadoSolicitud.RECHAZADA,
        ]:
            if not autorizado_por:
                self.add_error('autorizado_por', 'Debes indicar quién autorizó o rechazó la solicitud.')

            if not fecha_autorizacion:
                self.add_error('fecha_autorizacion', 'Debes indicar la fecha de autorización o rechazo.')

        return cleaned_data
class ConstanciaLaboralForm(forms.ModelForm):
    class Meta:
        model = ConstanciaLaboral
        fields = [
            'trabajador',
            'fecha_emision',
            'destinatario',
            'motivo',
            'estado',
            'observaciones',
            'activo',
        ]

        widgets = {
            'fecha_emision': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'motivo': forms.Textarea(attrs={'rows': 3}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        trabajador = kwargs.pop('trabajador', None)
        super().__init__(*args, **kwargs)

        if trabajador:
            self.fields['trabajador'].initial = trabajador
            self.fields['trabajador'].disabled = True

        if self.instance and self.instance.pk and self.instance.fecha_emision:
            self.fields['fecha_emision'].initial = self.instance.fecha_emision.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})


class ConstanciaLaboralFirmadaForm(forms.ModelForm):
    class Meta:
        model = ConstanciaLaboral
        fields = [
            'documento_firmado',
            'fecha_entrega',
        ]

        widgets = {
            'fecha_entrega': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_entrega:
            self.fields['fecha_entrega'].initial = self.instance.fecha_entrega.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})
    
class IncapacidadTrabajadorForm(forms.ModelForm):
    class Meta:
        model = IncapacidadTrabajador
        fields = [
            'trabajador',
            'tipo',
            'fecha_inicio',
            'fecha_fin',
            'folio',
            'comprobante',
            'observaciones',
            'estado',
        ]

        labels = {
            'trabajador': 'Trabajador',
            'tipo': 'Tipo de incapacidad',
            'fecha_inicio': 'Fecha de inicio',
            'fecha_fin': 'Fecha de término',
            'folio': 'Folio / número de incapacidad',
            'comprobante': 'Comprobante IMSS',
            'observaciones': 'Observaciones',
            'estado': 'Estado',
        }

        widgets = {
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}),
            'fecha_fin': forms.DateInput(attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['trabajador'].queryset = self.fields['trabajador'].queryset.order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            elif isinstance(field.widget, forms.FileInput):
                field.widget.attrs.update({'class': 'form-control'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get('fecha_inicio')
        fecha_fin = cleaned_data.get('fecha_fin')

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error(
                'fecha_fin',
                'La fecha de término no puede ser menor que la fecha de inicio.'
            )

        return cleaned_data
    
class HorarioLaboralForm(forms.ModelForm):
    class Meta:
        model = HorarioLaboral
        fields = [
            'nombre',
            'descripcion',
            'activo',
        ]

        labels = {
            'nombre': 'Nombre del horario',
            'descripcion': 'Descripción',
            'activo': 'Activo',
        }

        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})


class DetalleHorarioLaboralForm(forms.ModelForm):
    class Meta:
        model = DetalleHorarioLaboral
        fields = [
            'dia_semana',
            'labora',
            'hora_entrada',
            'hora_salida',
        ]

        labels = {
            'dia_semana': 'Día',
            'labora': 'Labora',
            'hora_entrada': 'Hora entrada',
            'hora_salida': 'Hora salida',
        }

        widgets = {
            'hora_entrada': forms.TimeInput(attrs={'type': 'time'}),
            'hora_salida': forms.TimeInput(attrs={'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            else:
                field.widget.attrs.update({'class': 'form-control'})
                
class ImportacionAsistenciaForm(forms.ModelForm):
    class Meta:
        model = ImportacionAsistencia
        fields = ['archivo']

        widgets = {
            'archivo': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.xlsx,.xls',
            }),
        }

        labels = {
            'archivo': 'Archivo Excel del biométrico',
        }

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')

        if archivo:
            nombre = archivo.name.lower()

            if not nombre.endswith(('.xlsx', '.xls')):
                raise forms.ValidationError('Solo se permiten archivos Excel .xlsx o .xls.')

        return archivo

class DiaNoLaborableForm(forms.ModelForm):
    class Meta:
        model = DiaNoLaborable
        fields = [
            'nombre',
            'tipo',
            'fecha_inicio',
            'fecha_fin',
            'empresa',
            'referencia',
            'observaciones',
            'activo',
        ]

        widgets = {
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: Semana Santa 2026'
            }),
            'tipo': forms.Select(attrs={
                'class': 'form-select'
            }),
            'fecha_inicio': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'fecha_fin': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'empresa': forms.Select(attrs={
                'class': 'form-select'
            }),
            'referencia': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Ejemplo: Memorándum RH-004-2026'
            }),
            'observaciones': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Notas adicionales del día no laborable'
            }),
            'activo': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
        }

        labels = {
            'nombre': 'Nombre',
            'tipo': 'Tipo',
            'fecha_inicio': 'Fecha inicio',
            'fecha_fin': 'Fecha fin',
            'empresa': 'Empresa',
            'referencia': 'Referencia / memorándum',
            'observaciones': 'Observaciones',
            'activo': 'Activo',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['empresa'].required = False
        self.fields['empresa'].empty_label = 'Todas las empresas'

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get('fecha_inicio')
        fecha_fin = cleaned_data.get('fecha_fin')

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            raise forms.ValidationError('La fecha fin no puede ser menor que la fecha inicio.')

        return cleaned_data
    

class BajaTrabajadorForm(forms.ModelForm):
    class Meta:
        model = BajaTrabajador
        fields = [
            'trabajador',
            'tipo_baja',
            'fecha_baja',
            'motivo',
            'documento_baja',
            'observaciones',
        ]
        widgets = {
            'trabajador': forms.Select(attrs={
                'class': 'form-select',
            }),
            'tipo_baja': forms.Select(attrs={
                'class': 'form-select',
            }),
            'fecha_baja': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),
            'motivo': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Describe el motivo de la baja laboral.',
            }),
            'documento_baja': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.doc,.docx,.jpg,.jpeg,.png',
            }),
            'observaciones': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Observaciones internas de Recursos Humanos.',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['trabajador'].queryset = Trabajador.objects.filter(
            activo=True
        ).select_related(
            'area',
            'puesto'
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        self.fields['trabajador'].empty_label = 'Selecciona un trabajador'
        self.fields['tipo_baja'].empty_label = 'Selecciona el tipo de baja'

        for field in self.fields.values():
            field.required = True

        self.fields['documento_baja'].required = False
        self.fields['observaciones'].required = False
        
class DocumentoExpedienteTipoForm(forms.ModelForm):
    class Meta:
        model = DocumentoTrabajador
        fields = [
            'nombre',
            'archivo',
            'fecha_vencimiento',
            'observaciones',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre del documento',
            }),
            'archivo': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.pdf,.doc,.docx,.jpg,.jpeg,.png',
            }),
            'fecha_vencimiento': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),
            'observaciones': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Observaciones del documento',
            }),
        }

    def __init__(self, *args, **kwargs):
        tipo_documento = kwargs.pop('tipo_documento', None)
        super().__init__(*args, **kwargs)

        self.fields['archivo'].required = True
        self.fields['nombre'].required = False
        self.fields['fecha_vencimiento'].required = False
        self.fields['observaciones'].required = False

        if tipo_documento and not self.initial.get('nombre'):
            self.fields['nombre'].widget.attrs['placeholder'] = f'Nombre para {tipo_documento}'