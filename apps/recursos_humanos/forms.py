# apps/recursos_humanos/forms.py
from django import forms
from django.forms import inlineformset_factory
from datetime import timedelta

from apps.direccion.models import Empresa

from .models import (
    Area,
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
    ActaAdministrativa,
    Memorandum,
    CartaRecomendacion,
    IntencionRenuncia,
    RenunciaVoluntaria,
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
                

class ActaAdministrativaForm(forms.ModelForm):
    testigo_1_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label='Testigo 1',
        empty_label='Selecciona un jefe de área'
    )

    testigo_2_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label='Testigo 2',
        empty_label='Selecciona un trabajador'
    )

    class Meta:
        model = ActaAdministrativa
        fields = [
            'trabajador',
            'tipo_acta',
            'fecha_acta',
            'hora_acta',
            'fecha_hechos',
            'descripcion_hechos',
            'observaciones_internas',
        ]

        widgets = {
            'fecha_acta': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'hora_acta': forms.TimeInput(
                attrs={'type': 'time'},
                format='%H:%M'
            ),
            'fecha_hechos': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'descripcion_hechos': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Ejemplo: NO SE PRESENTÓ A LABORAR EL DÍA SÁBADO 2 DE MAYO DEL PRESENTE, SIN CONTAR CON PERMISO...'
            }),
            'observaciones_internas': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Observaciones internas de RH, si aplica.'
            }),
        }

        labels = {
            'trabajador': 'Trabajador notificado',
            'tipo_acta': 'Tipo de acta',
            'fecha_acta': 'Fecha del acta',
            'hora_acta': 'Hora del acta',
            'fecha_hechos': 'Fecha de los hechos',
            'descripcion_hechos': 'Descripción de los hechos',
            'observaciones_internas': 'Observaciones internas',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        trabajadores_activos = Trabajador.objects.filter(
            activo=True
        ).select_related(
            'empresa',
            'area',
            'puesto'
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        trabajadores_jefes = trabajadores_activos.filter(
            puesto__nombre__icontains='jefe'
        )

        self.fields['trabajador'].queryset = trabajadores_activos
        self.fields['trabajador'].empty_label = 'Selecciona el trabajador notificado'

        self.fields['testigo_1_trabajador'].queryset = trabajadores_jefes
        self.fields['testigo_2_trabajador'].queryset = trabajadores_activos

        self.fields['testigo_1_trabajador'].widget.attrs.update({
            'data-acta-testigo-1': 'true'
        })

        self.fields['testigo_2_trabajador'].widget.attrs.update({
            'data-acta-testigo-2': 'true'
        })

        self.fields['trabajador'].widget.attrs.update({
            'data-acta-trabajador': 'true'
        })

        self.fields['observaciones_internas'].required = False

        if self.instance and self.instance.pk:
            if self.instance.fecha_acta:
                self.fields['fecha_acta'].initial = self.instance.fecha_acta.strftime('%Y-%m-%d')

            if self.instance.fecha_hechos:
                self.fields['fecha_hechos'].initial = self.instance.fecha_hechos.strftime('%Y-%m-%d')

            if self.instance.hora_acta:
                self.fields['hora_acta'].initial = self.instance.hora_acta.strftime('%H:%M')

            if self.instance.testigo_1:
                testigo_1 = trabajadores_jefes.filter(
                    nombre__icontains=self.instance.testigo_1.split()[0]
                ).first()

                if testigo_1:
                    self.fields['testigo_1_trabajador'].initial = testigo_1

            if self.instance.testigo_2:
                testigo_2 = trabajadores_activos.filter(
                    nombre__icontains=self.instance.testigo_2.split()[0]
                ).first()

                if testigo_2:
                    self.fields['testigo_2_trabajador'].initial = testigo_2

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        trabajador = cleaned_data.get('trabajador')
        fecha_acta = cleaned_data.get('fecha_acta')
        fecha_hechos = cleaned_data.get('fecha_hechos')
        testigo_1 = cleaned_data.get('testigo_1_trabajador')
        testigo_2 = cleaned_data.get('testigo_2_trabajador')

        if fecha_acta and fecha_hechos and fecha_hechos > fecha_acta:
            self.add_error(
                'fecha_hechos',
                'La fecha de los hechos no puede ser posterior a la fecha del acta.'
            )

        if testigo_1 and testigo_2 and testigo_1.id == testigo_2.id:
            self.add_error(
                'testigo_2_trabajador',
                'El testigo 2 no puede ser la misma persona que el testigo 1.'
            )

        if trabajador and testigo_1 and trabajador.id == testigo_1.id:
            self.add_error(
                'testigo_1_trabajador',
                'El trabajador notificado no puede ser testigo de su propia acta.'
            )

        if trabajador and testigo_2 and trabajador.id == testigo_2.id:
            self.add_error(
                'testigo_2_trabajador',
                'El trabajador notificado no puede ser testigo de su propia acta.'
            )

        return cleaned_data

    def save(self, commit=True):
        acta = super().save(commit=False)

        testigo_1 = self.cleaned_data.get('testigo_1_trabajador')
        testigo_2 = self.cleaned_data.get('testigo_2_trabajador')

        acta.testigo_1 = testigo_1.nombre_completo if testigo_1 else ''
        acta.testigo_2 = testigo_2.nombre_completo if testigo_2 else ''

        if commit:
            acta.save()

        return acta



class ActaAdministrativaFirmadaForm(forms.ModelForm):
    class Meta:
        model = ActaAdministrativa
        fields = [
            'documento_firmado',
            'fecha_firma',
        ]

        widgets = {
            'fecha_firma': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'documento_firmado': forms.FileInput(attrs={
                'accept': '.pdf,.doc,.docx,.jpg,.jpeg,.png'
            }),
        }

        labels = {
            'documento_firmado': 'Acta firmada',
            'fecha_firma': 'Fecha de firma',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields['fecha_firma'].initial = self.instance.fecha_firma.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            field.widget.attrs.update({'class': 'form-control'})
            
def calcular_siguiente_dia_habil(fecha_base):
    if not fecha_base:
        return None

    fecha = fecha_base + timedelta(days=1)

    while True:
        es_domingo = fecha.weekday() == 6

        es_dia_no_laborable = DiaNoLaborable.objects.filter(
            activo=True,
            fecha_inicio__lte=fecha,
            fecha_fin__gte=fecha
        ).exists()

        if not es_domingo and not es_dia_no_laborable:
            return fecha

        fecha += timedelta(days=1)
            
class MemorandumForm(forms.ModelForm):
    class Meta:
        model = Memorandum
        fields = [
            'empresa',
            'tipo_destinatario',
            'area',
            'trabajador',
            'fecha_emision',
            'asunto',
            'contenido',
            'fecha_relacionada',
            'fecha_fin_periodo',
            'fecha_reincorporacion',
            'observaciones',
        ]

        widgets = {
            'fecha_emision': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_relacionada': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_reincorporacion': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'contenido': forms.Textarea(attrs={
                'rows': 6,
                'placeholder': 'Escribe el contenido principal del memorándum.'
            }),
            'observaciones': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Observaciones internas, si aplica.'
            }),
            'fecha_fin_periodo': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
        }

        labels = {
            'empresa': 'Empresa',
            'tipo_destinatario': 'Dirigido a',
            'area': 'Área',
            'trabajador': 'Trabajador',
            'fecha_emision': 'Fecha de emisión',
            'asunto': 'Asunto',
            'contenido': 'Contenido',
            'fecha_relacionada': 'Fecha inicio del periodo',
            'fecha_fin_periodo': 'Fecha fin del periodo',
            'fecha_reincorporacion': 'Fecha de reincorporación',
            'observaciones': 'Observaciones internas',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['empresa'].queryset = Empresa.objects.filter(
            activa=True
        ).order_by('nombre_comercial')

        self.fields['empresa'].empty_label = 'Selecciona una empresa'

        self.fields['area'].queryset = Area.objects.filter(
            activa=True
        ).order_by('nombre')

        self.fields['area'].empty_label = 'Selecciona un área'

        self.fields['trabajador'].queryset = Trabajador.objects.filter(
            activo=True
        ).select_related(
            'empresa',
            'area',
            'puesto'
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        self.fields['trabajador'].empty_label = 'Selecciona un trabajador'

        self.fields['area'].required = False
        self.fields['trabajador'].required = False
        self.fields['fecha_relacionada'].required = False
        self.fields['fecha_reincorporacion'].required = False
        self.fields['observaciones'].required = False
        self.fields['fecha_fin_periodo'].required = False
        self.fields['fecha_reincorporacion'].required = False

        if self.instance and self.instance.pk:
            if self.instance.fecha_emision:
                self.fields['fecha_emision'].initial = self.instance.fecha_emision.strftime('%Y-%m-%d')

            if self.instance.fecha_relacionada:
                self.fields['fecha_relacionada'].initial = self.instance.fecha_relacionada.strftime('%Y-%m-%d')

            if self.instance.fecha_reincorporacion:
                self.fields['fecha_reincorporacion'].initial = self.instance.fecha_reincorporacion.strftime('%Y-%m-%d')
            if self.instance.fecha_fin_periodo:
                self.fields['fecha_fin_periodo'].initial = self.instance.fecha_fin_periodo.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

    def clean(self):
        cleaned_data = super().clean()

        tipo_destinatario = cleaned_data.get('tipo_destinatario')
        empresa = cleaned_data.get('empresa')
        area = cleaned_data.get('area')
        trabajador = cleaned_data.get('trabajador')
        fecha_relacionada = cleaned_data.get('fecha_relacionada')
        fecha_fin_periodo = cleaned_data.get('fecha_fin_periodo')
        fecha_reincorporacion = cleaned_data.get('fecha_reincorporacion')

        if tipo_destinatario == Memorandum.DestinatarioTipo.TODO_PERSONAL:
            if not empresa:
                self.add_error(
                    'empresa',
                    'Debes seleccionar la empresa para el memorándum.'
                )

        if tipo_destinatario == Memorandum.DestinatarioTipo.EMPRESA:
            if not empresa:
                self.add_error(
                    'empresa',
                    'Debes seleccionar una empresa.'
                )

        if tipo_destinatario == Memorandum.DestinatarioTipo.AREA:
            if not area:
                self.add_error(
                    'area',
                    'Debes seleccionar el área destinataria.'
                )

            if not empresa:
                self.add_error(
                    'empresa',
                    'Debes seleccionar la empresa.'
                )

        if tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADOR:
            if not trabajador:
                self.add_error(
                    'trabajador',
                    'Debes seleccionar el trabajador destinatario.'
                )

        if fecha_relacionada and fecha_fin_periodo:
            if fecha_fin_periodo < fecha_relacionada:
                self.add_error(
                    'fecha_fin_periodo',
                    'La fecha fin del periodo no puede ser menor que la fecha inicio.'
                )

        if fecha_fin_periodo:
            cleaned_data['fecha_reincorporacion'] = calcular_siguiente_dia_habil(fecha_fin_periodo)

        elif fecha_relacionada:
            cleaned_data['fecha_reincorporacion'] = calcular_siguiente_dia_habil(fecha_relacionada)

        return cleaned_data

class MemorandumFirmadoForm(forms.ModelForm):
    class Meta:
        model = Memorandum
        fields = [
            'documento_firmado',
            'fecha_firma',
        ]

        widgets = {
            'fecha_firma': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'documento_firmado': forms.FileInput(attrs={
                'accept': '.pdf,.doc,.docx,.jpg,.jpeg,.png'
            }),
        }

        labels = {
            'documento_firmado': 'Memorándum firmado',
            'fecha_firma': 'Fecha de firma',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields['fecha_firma'].initial = self.instance.fecha_firma.strftime('%Y-%m-%d')

        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control'})
            
class CartaRecomendacionForm(forms.ModelForm):
    class Meta:
        model = CartaRecomendacion
        fields = [
            'empresa',
            'tipo_persona',
            'trabajador',
            'persona_recomendada',
            'fecha_emision',
            'destinatario',
            'asunto',
            'anios_conocer',
            'descripcion_recomendacion',
            'observaciones',
        ]

        widgets = {
            'fecha_emision': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'descripcion_recomendacion': forms.Textarea(attrs={
                'rows': 5,
                'placeholder': 'Ejemplo: Demostró ser una persona responsable, respetuosa, servicial y colaboradora.'
            }),
            'observaciones': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Observaciones internas, si aplica.'
            }),
        }

        labels = {
            'empresa': 'Empresa',
            'tipo_persona': 'Tipo de persona',
            'trabajador': 'Trabajador',
            'persona_recomendada': 'Persona recomendada',
            'fecha_emision': 'Fecha de emisión',
            'destinatario': 'Destinatario',
            'asunto': 'Asunto',
            'anios_conocer': 'Años de conocerlo',
            'descripcion_recomendacion': 'Descripción de la recomendación',
            'observaciones': 'Observaciones internas',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['empresa'].queryset = Empresa.objects.filter(
            activa=True
        ).order_by('nombre_comercial')

        self.fields['empresa'].empty_label = 'Selecciona una empresa'

        self.fields['trabajador'].queryset = Trabajador.objects.filter(
            activo=True
        ).select_related(
            'empresa',
            'area',
            'puesto'
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        self.fields['trabajador'].empty_label = 'Selecciona un trabajador'

        self.fields['trabajador'].required = False
        self.fields['persona_recomendada'].required = False
        self.fields['observaciones'].required = False

        if self.instance and self.instance.pk:
            if self.instance.fecha_emision:
                self.fields['fecha_emision'].initial = self.instance.fecha_emision.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({'class': 'form-check-input'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

        self.fields['tipo_persona'].widget.attrs.update({
            'data-carta-tipo-persona': 'true'
        })

        self.fields['trabajador'].widget.attrs.update({
            'data-carta-trabajador': 'true'
        })

        self.fields['persona_recomendada'].widget.attrs.update({
            'data-carta-persona-recomendada': 'true'
        })

    def clean(self):
        cleaned_data = super().clean()

        tipo_persona = cleaned_data.get('tipo_persona')
        trabajador = cleaned_data.get('trabajador')
        persona_recomendada = cleaned_data.get('persona_recomendada')
        empresa = cleaned_data.get('empresa')

        if tipo_persona == CartaRecomendacion.TipoPersona.TRABAJADOR:
            if not trabajador:
                self.add_error(
                    'trabajador',
                    'Debes seleccionar el trabajador recomendado.'
                )

        if tipo_persona == CartaRecomendacion.TipoPersona.EXTERNO:
            if not persona_recomendada:
                self.add_error(
                    'persona_recomendada',
                    'Debes escribir el nombre de la persona recomendada.'
                )

            if not empresa:
                self.add_error(
                    'empresa',
                    'Debes seleccionar la empresa que emite la carta.'
                )

        return cleaned_data

    def save(self, commit=True):
        carta = super().save(commit=False)

        if carta.tipo_persona == CartaRecomendacion.TipoPersona.TRABAJADOR:
            if carta.trabajador:
                carta.persona_recomendada = carta.trabajador.nombre_completo

                if not carta.empresa and carta.trabajador.empresa:
                    carta.empresa = carta.trabajador.empresa

        if commit:
            carta.save()

        return carta

class CartaRecomendacionFirmadaForm(forms.ModelForm):
    class Meta:
        model = CartaRecomendacion
        fields = [
            'documento_firmado',
            'fecha_firma',
        ]

        widgets = {
            'fecha_firma': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'documento_firmado': forms.FileInput(attrs={
                'accept': '.pdf,.doc,.docx,.jpg,.jpeg,.png'
            }),
        }

        labels = {
            'documento_firmado': 'Carta firmada',
            'fecha_firma': 'Fecha de firma',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields['fecha_firma'].initial = self.instance.fecha_firma.strftime('%Y-%m-%d')

        for field in self.fields.values():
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
            'evidencia_fotografica_1': forms.FileInput(attrs={
                'accept': 'image/*',
                'capture': 'environment',
            }),
            'evidencia_fotografica_2': forms.FileInput(attrs={
                'accept': 'image/*',
                'capture': 'environment',
            }),
            'evidencia_fotografica_3': forms.FileInput(attrs={
                'accept': 'image/*',
                'capture': 'environment',
            }),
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
            
            
class RenunciaVoluntariaEmpleadoForm(forms.ModelForm):
    testigo_1_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label='Testigo 1',
        empty_label='Selecciona un testigo'
    )

    testigo_2_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label='Testigo 2',
        empty_label='Selecciona un testigo'
    )

    class Meta:
        model = RenunciaVoluntaria
        fields = [
            'fecha_renuncia',
            'fecha_baja',
            'motivo',
        ]

        widgets = {
            'fecha_renuncia': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'fecha_baja': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'motivo': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Ejemplo: motivos personales y así convenir a mis intereses'
            }),
        }

        labels = {
            'fecha_renuncia': 'Fecha de renuncia',
            'fecha_baja': 'Fecha efectiva de baja',
            'motivo': 'Motivo de la renuncia',
        }

    def __init__(self, *args, **kwargs):
        self.trabajador = kwargs.pop('trabajador', None)
        super().__init__(*args, **kwargs)

        trabajadores_activos = Trabajador.objects.filter(
            activo=True
        ).select_related(
            'empresa',
            'area',
            'puesto'
        ).order_by(
            'nombre',
            'apellido_paterno',
            'apellido_materno'
        )

        if self.trabajador:
            trabajadores_activos = trabajadores_activos.exclude(
                id=self.trabajador.id
            )

        self.fields['testigo_1_trabajador'].queryset = trabajadores_activos
        self.fields['testigo_2_trabajador'].queryset = trabajadores_activos

        if self.instance and self.instance.pk:
            if self.instance.fecha_renuncia:
                self.fields['fecha_renuncia'].initial = self.instance.fecha_renuncia.strftime('%Y-%m-%d')

            if self.instance.fecha_baja:
                self.fields['fecha_baja'].initial = self.instance.fecha_baja.strftime('%Y-%m-%d')

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-select'})
            else:
                field.widget.attrs.update({'class': 'form-control'})

        self.fields['testigo_1_trabajador'].widget.attrs.update({
            'data-renuncia-testigo-1': 'true'
        })

        self.fields['testigo_2_trabajador'].widget.attrs.update({
            'data-renuncia-testigo-2': 'true'
        })

    def clean(self):
        cleaned_data = super().clean()

        fecha_renuncia = cleaned_data.get('fecha_renuncia')
        fecha_baja = cleaned_data.get('fecha_baja')
        testigo_1 = cleaned_data.get('testigo_1_trabajador')
        testigo_2 = cleaned_data.get('testigo_2_trabajador')

        if fecha_renuncia and fecha_baja:
            if fecha_baja < fecha_renuncia:
                self.add_error(
                    'fecha_baja',
                    'La fecha efectiva de baja no puede ser menor que la fecha de renuncia.'
                )

        if testigo_1 and testigo_2 and testigo_1 == testigo_2:
            self.add_error(
                'testigo_2_trabajador',
                'El testigo 2 no puede ser el mismo que el testigo 1.'
            )

        return cleaned_data

    def save(self, commit=True):
        renuncia = super().save(commit=False)

        testigo_1 = self.cleaned_data.get('testigo_1_trabajador')
        testigo_2 = self.cleaned_data.get('testigo_2_trabajador')

        if testigo_1:
            renuncia.testigo_1 = testigo_1.nombre_completo

        if testigo_2:
            renuncia.testigo_2 = testigo_2.nombre_completo

        if self.trabajador:
            renuncia.trabajador = self.trabajador

        if commit:
            renuncia.save()

        return renuncia
    
class RenunciaVoluntariaFirmadaForm(forms.ModelForm):
    class Meta:
        model = RenunciaVoluntaria
        fields = [
            'documento_firmado',
            'fecha_firma',
            'observaciones_rh',
        ]

        widgets = {
            'fecha_firma': forms.DateInput(
                attrs={'type': 'date'},
                format='%Y-%m-%d'
            ),
            'documento_firmado': forms.FileInput(attrs={
                'accept': '.pdf,.doc,.docx,.jpg,.jpeg,.png'
            }),
            'observaciones_rh': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Observaciones internas de RH, si aplica.'
            }),
        }

        labels = {
            'documento_firmado': 'Renuncia firmada',
            'fecha_firma': 'Fecha de firma',
            'observaciones_rh': 'Observaciones RH',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields['fecha_firma'].initial = self.instance.fecha_firma.strftime('%Y-%m-%d')

        self.fields['observaciones_rh'].required = False

        for field in self.fields.values():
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