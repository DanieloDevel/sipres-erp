# apps/recursos_humanos/forms.py
from django import forms
from django.contrib.auth import get_user_model
from django.forms import inlineformset_factory, formset_factory
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta
from dateutil.relativedelta import relativedelta
from pathlib import Path

from apps.direccion.models import Empresa

from .validators import validar_documento_laboral, validar_plantilla_docx, validar_excel_asistencia
from django.core.files.uploadedfile import UploadedFile

from .models import (
    Area,
    ConstanciaLaboral,
    ContratoTrabajador,
    DetalleHorarioLaboral,
    DetalleResguardoTrabajador,
    DetalleCierreResguardoTrabajador,
    DiaNoLaborable,
    DocumentoTrabajador,
    HorarioLaboral,
    ImportacionAsistencia,
    IncapacidadTrabajador,
    PlantillaDocumento,
    Puesto,
    ResguardoTrabajador,
    SolicitudVacaciones,
    Trabajador,
    BajaTrabajador,
    ActaAdministrativa,
    Memorandum,
    CartaRecomendacion,
    IntencionRenuncia,
    RenunciaVoluntaria,
    ResguardoColectivo,
    ParticipanteResguardoColectivo,
    DetalleResguardoColectivo,
    AsignacionDetalleResguardoColectivo,
    MovimientoArticuloResguardoColectivo,
    MovimientoParticipanteResguardoColectivo,
    AvisoInfonavit,
    CreditoInfonavit,
    PersonalExterno,
    PersonaOperativa,
)


class VerificacionCreditoInfonavitForm(forms.Form):
    numero_credito = forms.CharField(max_length=80, label="Número de crédito")
    fecha_verificacion = forms.DateField(
        label="Fecha de verificación en portal",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        initial=timezone.localdate,
    )
    observaciones = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")

    def clean_fecha_verificacion(self):
        fecha = self.cleaned_data["fecha_verificacion"]
        if fecha > timezone.localdate():
            raise forms.ValidationError("La fecha de verificación no puede ser futura.")
        return fecha


class AvisoInfonavitForm(forms.ModelForm):
    class Meta:
        model = AvisoInfonavit
        fields = [
            "tipo",
            "fecha_aviso",
            "fecha_inicio_aplicacion",
            "archivo",
            "cuota_aviso",
            "periodicidad",
            "numero_descuentos",
            "descuento_quincenal",
            "observaciones",
        ]
        widgets = {
            "fecha_aviso": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_inicio_aplicacion": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "archivo": forms.FileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png"}),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "cuota_aviso": "Cuota indicada en el aviso",
            "numero_descuentos": "Número de quincenas para distribuirla",
            "descuento_quincenal": "Descuento informativo por quincena",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update(
                {
                    "class": (
                        "form-select"
                        if isinstance(field.widget, forms.Select)
                        else "form-control"
                    )
                }
            )

    def clean_archivo(self):
        return validar_documento_laboral(self.cleaned_data.get("archivo"))

    def clean_fecha_aviso(self):
        fecha = self.cleaned_data["fecha_aviso"]
        if fecha > timezone.localdate():
            raise forms.ValidationError("La fecha del aviso no puede ser futura.")
        return fecha


class TrabajadorForm(forms.ModelForm):
    confirmar_reingreso = forms.BooleanField(
        required=False, label="Confirmo que se trata de un nuevo ingreso, con usuario y expediente nuevos."
    )
    class Meta:
        model = Trabajador
        fields = [
            "nombre",
            "apellido_paterno",
            "apellido_materno",
            "fecha_nacimiento",
            "nacionalidad",
            "sexo",
            "estado_civil",
            "curp",
            "rfc",
            "nss",
            "fecha_alta_imss",
            "telefono",
            "correo",
            "domicilio",
            "foto",
            "conyuge_hijos",
            "beneficiario_nombre",
            "beneficiario_parentesco",
            "estado_cartilla_militar",
            "numero_cartilla_militar",
            "area",
            "puesto",
            "tiene_licencia_conducir",
            "puede_realizar_instalaciones",
            "empresa",
            "horario_laboral",
            "id_biometrico",
            "fecha_baja",
            "fecha_ingreso",
            "jornada_horas",
            "salario_real_diario",
            "estado_laboral",
            "tiene_credito_infonavit",
            "numero_credito_infonavit",
            "descuento_infonavit",
            "activo",
            "observaciones",
        ]

        widgets = {
            "foto": forms.ClearableFileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp"}),
            "fecha_nacimiento": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_ingreso": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_alta_imss": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "domicilio": forms.Textarea(attrs={"rows": 2}),
            "conyuge_hijos": forms.Textarea(attrs={"rows": 2}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
            "fecha_baja": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        labels = {
            "horario_laboral": "Horario laboral",
            "id_biometrico": "ID biométrico",
            "empresa": "Empresa",
            "tiene_credito_infonavit": "El trabajador manifiesta contar con crédito Infonavit",
            "numero_credito_infonavit": "Número de crédito declarado",
            "descuento_infonavit": "Descuento quincenal declarado",
            "tiene_licencia_conducir": ("Cuenta con licencia de conducir vigente",),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.fields["estado_laboral"].required = False
        expediente_pendiente = (
            self.instance.pk
            and self.instance.estado_expediente == Trabajador.EstadoExpediente.PENDIENTE
        )
        for campo in ("curp", "rfc", "salario_real_diario"):
            self.fields[campo].required = not expediente_pendiente

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

        for field_name in [
            "sexo",
            "estado_civil",
            "estado_cartilla_militar",
            "area",
            "puesto",
            "empresa",
            "horario_laboral",
            "estado_laboral",
        ]:
            if field_name in self.fields:
                self.fields[field_name].widget.attrs.update({"class": "form-select"})

        if "horario_laboral" in self.fields:
            self.fields["horario_laboral"].queryset = HorarioLaboral.objects.filter(
                activo=True
            ).order_by("nombre")

            self.fields["horario_laboral"].empty_label = "Selecciona un horario laboral"

        if "empresa" in self.fields:
            self.fields["empresa"].queryset = Empresa.objects.filter(
                activa=True
            ).order_by("nombre_comercial")

            self.fields["empresa"].empty_label = "Selecciona una empresa"

        if "puesto" in self.fields:
            self.fields["puesto"].queryset = (
                self.fields["puesto"].queryset.filter(activo=True).order_by("nombre")
            )

            self.fields["puesto"].empty_label = "Selecciona un puesto"

        if "area" in self.fields:
            area_choferes = (
                self.fields["area"].queryset.filter(area_sistema="CHOFERES").first()
            )

            if area_choferes:
                self.fields["area"].widget.attrs["data-area-choferes-id"] = str(
                    area_choferes.pk
                )

        if "puesto" in self.fields:
            puesto_operativo = (
                self.fields["puesto"]
                .queryset.filter(jerarquia_sistema="OPERATIVO_AREA")
                .first()
            )

            if puesto_operativo:
                self.fields["puesto"].widget.attrs["data-puesto-operativo-id"] = str(
                    puesto_operativo.pk
                )

        if self.instance and self.instance.pk:
            if self.instance.fecha_nacimiento:
                self.fields["fecha_nacimiento"].initial = (
                    self.instance.fecha_nacimiento.strftime("%Y-%m-%d")
                )

            if self.instance.fecha_ingreso:
                self.fields["fecha_ingreso"].initial = (
                    self.instance.fecha_ingreso.strftime("%Y-%m-%d")
                )
            if self.instance.fecha_alta_imss:
                self.fields["fecha_alta_imss"].initial = (
                    self.instance.fecha_alta_imss.strftime("%Y-%m-%d")
                )

    def clean_nss(self):
        nss = (self.cleaned_data.get("nss") or "").strip()
        if nss and (not nss.isdigit() or len(nss) != 11):
            raise forms.ValidationError("El NSS confirmado debe contener exactamente 11 dígitos.")
        return nss or None

    def clean(self):
        cleaned_data = super().clean()
        self.historial_previo = []
        if not self.instance.pk:
            from django.db.models import Q
            self.instance.activo = True
            self.instance.estado_laboral = Trabajador.EstadoLaboral.ACTIVO
            cleaned_data["activo"] = True
            cleaned_data["estado_laboral"] = Trabajador.EstadoLaboral.ACTIVO
            cleaned_data["fecha_baja"] = None
            curp = (cleaned_data.get("curp") or "").strip().upper()
            rfc = (cleaned_data.get("rfc") or "").strip().upper()
            if curp and rfc:
                coincidencias = Trabajador.objects.filter(Q(curp__iexact=curp) | Q(rfc__iexact=rfc)).order_by("-fecha_ingreso", "-pk")
                for anterior in coincidencias:
                    if anterior.activo or anterior.estado_laboral not in ("BAJA", "FINIQUITADO"):
                        self.add_error(None, "Ya existe un trabajador vigente con esta identidad. No se permite otra alta.")
                        break
                    if anterior.curp.upper() != curp or anterior.rfc.upper() != rfc:
                        self.add_error(None, "La identidad coincide parcialmente con un historial. RH debe aclarar la CURP y el RFC antes del alta.")
                        break
                    self.historial_previo.append(anterior)
                if self.historial_previo and not self.errors:
                    self.instance.ingreso_anterior = self.historial_previo[0]
                    if not cleaned_data.get("confirmar_reingreso"):
                        self.add_error("confirmar_reingreso", "Esta persona ya trabajó anteriormente. Confirma el nuevo ingreso para continuar.")
        if (
            self.instance.pk
            and not cleaned_data.get("tiene_credito_infonavit")
            and self.instance.creditos_infonavit.filter(
                estado__in=[
                    CreditoInfonavit.Estado.DECLARADO,
                    CreditoInfonavit.Estado.VERIFICADO,
                    CreditoInfonavit.Estado.ACTIVO,
                ]
            ).exists()
        ):
            self.add_error(
                "tiene_credito_infonavit",
                "El crédito tiene un expediente abierto. Registre su suspensión o "
                "finalización desde el submódulo Infonavit.",
            )
        return cleaned_data

    def clean_foto(self):
        foto = self.cleaned_data.get("foto")
        if not foto or not hasattr(foto, "size"):
            return foto
        if foto.size <= 0:
            raise forms.ValidationError("La fotografía está vacía.")
        if foto.size > 5 * 1024 * 1024:
            raise forms.ValidationError("La fotografía no puede exceder 5 MB.")
        if Path(foto.name).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            raise forms.ValidationError("Usa una imagen JPG, PNG o WEBP.")
        return foto


class PersonalExternoForm(forms.ModelForm):
    class Meta:
        model = PersonalExterno
        fields = (
            "nombre", "apellido_paterno", "apellido_materno", "correo", "telefono",
            "curp", "rfc", "modalidad", "empresa", "area", "usuario",
            "puesto",
            "institucion_educativa", "carrera", "supervisor_interno",
            "fecha_inicio", "fecha_termino", "estado", "observaciones",
        )
        widgets = {
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}),
            "fecha_termino": forms.DateInput(attrs={"type": "date"}),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        actual_id = self.instance.usuario_id if self.instance and self.instance.pk else None
        disponibles = User.objects.filter(
            trabajador_profile__isnull=True,
            personal_externo__isnull=True,
            is_active=True,
        )
        if actual_id:
            disponibles = User.objects.filter(
                Q(pk=actual_id)
                | Q(
                    trabajador_profile__isnull=True,
                    personal_externo__isnull=True,
                    is_active=True,
                )
            )
        self.fields["usuario"].queryset = disponibles.distinct().order_by("username")
        self.fields["usuario"].help_text = (
            "Opcional. La cuenta conserva sus roles y permisos independientes."
        )
        candidatos = User.objects.filter(
            is_active=True, perfil_sistema__activo=True,
        ).select_related(
            "perfil_sistema", "perfil_sistema__rol", "perfil_sistema__empresa",
            "perfil_sistema__trabajador", "perfil_sistema__trabajador__empresa",
        ).distinct().order_by("first_name", "last_name", "username")
        ids_autorizados = [
            usuario.pk for usuario in candidatos
            if usuario.perfil_sistema.tiene_permiso("DIRECCION", "ver")
            or usuario.perfil_sistema.tiene_permiso("RRHH", "editar")
        ]
        self.fields["supervisor_interno"].queryset = User.objects.filter(
            pk__in=ids_autorizados
        ).order_by("first_name", "last_name", "username")
        self.fields["supervisor_interno"].label_from_instance = lambda usuario: (
            usuario.get_full_name().strip() or usuario.get_username()
        )
        self.fields["puesto"].queryset = Puesto.objects.filter(activo=True).order_by("nombre")
        self.fields["puesto"].required = True
        self.fields["modalidad"].widget.attrs.update({
            "placeholder": "Ej. Residencia profesional", "maxlength": "120",
        })
        for campo in self.fields.values():
            if isinstance(campo.widget, forms.CheckboxInput):
                campo.widget.attrs["class"] = "form-check-input"
            elif isinstance(campo.widget, forms.Select):
                campo.widget.attrs["class"] = "form-select"
            else:
                campo.widget.attrs["class"] = "form-control"

    def clean(self):
        datos = super().clean()
        if datos.get("supervisor_interno"):
            self.instance.supervisor_trabajador_legacy = None
        nuevo_estado = datos.get("estado")
        if (
            self.instance.pk
            and self.instance.estado == PersonalExterno.Estado.ACTIVO
            and nuevo_estado in {
                PersonalExterno.Estado.SUSPENDIDO,
                PersonalExterno.Estado.FINALIZADO,
            }
        ):
            persona = getattr(self.instance, "identidad_operativa", None)
            if persona:
                estados_pendientes = {
                    ResguardoTrabajador.EstadoResguardo.BORRADOR,
                    ResguardoTrabajador.EstadoResguardo.GENERADO,
                    ResguardoTrabajador.EstadoResguardo.ACTIVO,
                    ResguardoTrabajador.EstadoResguardo.DANADO,
                    ResguardoTrabajador.EstadoResguardo.EXTRAVIADO,
                }
                individual_pendiente = ResguardoTrabajador.objects.filter(
                    persona_operativa=persona,
                    activo=True,
                    estado__in=estados_pendientes,
                ).exists()
                colectivo_pendiente = ParticipanteResguardoColectivo.objects.filter(
                    persona_operativa=persona,
                    estado__in={
                        ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE,
                        ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO,
                    },
                ).exclude(
                    resguardo__estado__in={
                        ResguardoColectivo.EstadoResguardo.CANCELADO,
                        ResguardoColectivo.EstadoResguardo.CERRADO,
                    }
                ).exists()
                if individual_pendiente or colectivo_pendiente:
                    self.add_error(
                        "estado",
                        "No se puede finalizar o suspender la estancia mientras existan resguardos pendientes.",
                    )
        return datos


class PlantillaDocumentoForm(forms.ModelForm):
    class Meta:
        model = PlantillaDocumento
        fields = [
            "empresa",
            "nombre",
            "tipo_documento",
            "archivo",
            "descripcion",
            "variables_detectadas",
            "activa",
            "es_predeterminada",
        ]

        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 3}),
            "variables_detectadas": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["empresa"].queryset = Empresa.objects.filter(activa=True).order_by(
            "nombre_comercial"
        )
        self.fields["empresa"].empty_label = "Selecciona una empresa"

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')
        if isinstance(archivo, UploadedFile):
            validar_plantilla_docx(archivo)
        return archivo


class PlantillaContratoNuevaForm(forms.ModelForm):
    TIPOS_CONTRACTUALES_NUEVOS = (
        PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
        PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
        PlantillaDocumento.TipoDocumento.OBRA_DETERMINADA,
        PlantillaDocumento.TipoDocumento.TEMPORADA,
    )

    class Meta:
        model = PlantillaDocumento
        fields = [
            "empresa",
            "nombre",
            "tipo_documento",
            "archivo",
            "descripcion",
            "variables_detectadas",
            "activa",
            "es_predeterminada",
        ]
        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 3}),
            "variables_detectadas": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["empresa"].queryset = Empresa.objects.filter(
            activa=True
        ).order_by("nombre_comercial")
        self.fields["empresa"].empty_label = "Selecciona una empresa"
        self.fields["tipo_documento"].choices = [
            (valor, etiqueta)
            for valor, etiqueta in PlantillaDocumento.TipoDocumento.choices
            if valor in self.TIPOS_CONTRACTUALES_NUEVOS
        ]
        self.fields["tipo_documento"].label = "Tipo de plantilla contractual"

        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean_tipo_documento(self):
        tipo_documento = self.cleaned_data["tipo_documento"]
        if tipo_documento not in self.TIPOS_CONTRACTUALES_NUEVOS:
            raise forms.ValidationError(
                "Selecciona una modalidad contractual disponible."
            )
        return tipo_documento

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')
        if isinstance(archivo, UploadedFile):
            validar_plantilla_docx(archivo)
        return archivo


class ContratoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = ContratoTrabajador
        fields = [
            "trabajador",
            "tipo_contrato",
            "plantilla",
            "observaciones",
        ]

        widgets = {
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Este formulario continúa siendo el flujo legacy de generación directa.
        # Los borradores del nuevo esquema tendrán su propio formulario en un
        # bloque posterior de la Fase 2.
        self.fields["tipo_contrato"].required = True
        self.fields["plantilla"].required = True

        self.fields["plantilla"].queryset = PlantillaDocumento.objects.filter(
            activa=True
        ).order_by("tipo_documento", "nombre")

        self.fields["trabajador"].queryset = Trabajador.objects.filter(
            activo=True
        ).order_by("nombre", "apellido_paterno", "apellido_materno")

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()

        trabajador = cleaned_data.get("trabajador")
        tipo_contrato = cleaned_data.get("tipo_contrato")
        plantilla = cleaned_data.get("plantilla")

        if trabajador and tipo_contrato:
            from .services.contratos_flujo_service import validar_flujo_contrato
            try:
                validar_flujo_contrato(trabajador, tipo_contrato)
            except forms.ValidationError as error:
                self.add_error(None, error)

        if plantilla and tipo_contrato:
            tipo_plantilla = plantilla.tipo_documento

            if tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
                if (
                    tipo_plantilla
                    != PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS
                ):
                    self.add_error(
                        "plantilla",
                        "Para contrato de prueba debes seleccionar una plantilla de contrato prueba 30 días.",
                    )

            if tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
                if tipo_plantilla != PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO:
                    self.add_error(
                        "plantilla",
                        "Para contrato de 1 año debes seleccionar una plantilla de contrato 1 año.",
                    )

        if trabajador and plantilla and plantilla.empresa_id != trabajador.empresa_id:
            self.add_error(
                "plantilla",
                "La plantilla seleccionada no pertenece a la empresa del trabajador.",
            )

        return cleaned_data


class ContratoBorradorForm(forms.ModelForm):
    class Meta:
        model = ContratoTrabajador
        fields = [
            "trabajador",
            "tipo_relacion",
            "plantilla",
            "fecha_inicio",
            "fecha_fin",
            "tipo_regimen_inicial",
            "dias_regimen_inicial",
            "supuesto_temporalidad",
            "motivo_temporalidad",
            "observaciones",
        ]
        widgets = {
            "fecha_inicio": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_fin": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "motivo_temporalidad": forms.Textarea(attrs={"rows": 3}),
            "supuesto_temporalidad": forms.Textarea(attrs={"rows": 2}),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        self.aplicar_secuencia_inicial = kwargs.pop("aplicar_secuencia_inicial", False)
        super().__init__(*args, **kwargs)
        trabajadores = Trabajador.objects.filter(
            activo=True,
        ).exclude(
            estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        ).select_related("empresa", "area", "puesto").order_by(
            "apellido_paterno", "apellido_materno", "nombre"
        )
        self.fields["trabajador"].queryset = trabajadores
        if self.instance.pk:
            self.fields["trabajador"].queryset = Trabajador.objects.filter(
                pk=self.instance.trabajador_id
            ).select_related("empresa", "area", "puesto")
            self.fields["trabajador"].disabled = True

        self.fields["tipo_regimen_inicial"].choices = [
            (ContratoTrabajador.TipoRegimenInicial.NINGUNO, "Ninguno"),
            (ContratoTrabajador.TipoRegimenInicial.PRUEBA, "Periodo de prueba"),
        ]
        if self.aplicar_secuencia_inicial:
            self.fields["tipo_relacion"].choices = [
                (
                    ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                    "Tiempo determinado",
                ),
            ]
            self.fields["tipo_relacion"].widget = forms.HiddenInput()
            self.fields["tipo_regimen_inicial"].widget = forms.HiddenInput()
            self.fields["dias_regimen_inicial"].widget = forms.HiddenInput()
            self.fields["fecha_fin"].widget = forms.HiddenInput()
            self.fields["supuesto_temporalidad"].widget = forms.HiddenInput()
            self.fields["motivo_temporalidad"].widget = forms.HiddenInput()
            for nombre in (
                "tipo_relacion",
                "tipo_regimen_inicial",
                "dias_regimen_inicial",
                "fecha_fin",
                "supuesto_temporalidad",
                "motivo_temporalidad",
            ):
                self.fields[nombre].required = False
        self.fields["tipo_regimen_inicial"].required = not self.aplicar_secuencia_inicial
        self.fields["tipo_regimen_inicial"].initial = (
            self.instance.tipo_regimen_inicial
            or ContratoTrabajador.TipoRegimenInicial.NINGUNO
        )
        self.fields["fecha_inicio"].required = True
        self.fields["plantilla"].required = False
        self.fields["plantilla"].empty_label = "Pendiente de seleccionar"

        trabajador_id = None
        tipo_relacion = None
        if self.is_bound:
            trabajador_id = self.data.get(self.add_prefix("trabajador"))
            tipo_relacion = self.data.get(self.add_prefix("tipo_relacion"))
        elif self.instance.pk:
            trabajador_id = self.instance.trabajador_id
            tipo_relacion = self.instance.tipo_relacion

        trabajador_seleccionado = trabajadores.filter(pk=trabajador_id).first()
        if self.instance.pk:
            trabajador_seleccionado = self.instance.trabajador
        self.etapa_secuencia_actual = None
        if self.aplicar_secuencia_inicial and trabajador_seleccionado:
            from .services.contratos_flujo_service import obtener_etapa_contractual_siguiente
            try:
                self.etapa_secuencia_actual = obtener_etapa_contractual_siguiente(
                    trabajador_seleccionado,
                    excluir_contrato_id=self.instance.pk,
                )
            except forms.ValidationError:
                self.etapa_secuencia_actual = None
        etapa_codigo = (
            self.etapa_secuencia_actual.get("codigo")
            if self.etapa_secuencia_actual
            else None
        )
        from .services.contratos_service import (
            plantillas_compatibles_contrato_nuevo,
        )
        self.fields["plantilla"].queryset = plantillas_compatibles_contrato_nuevo(
            trabajador=trabajador_seleccionado,
            tipo_relacion=tipo_relacion,
            etapa_codigo=etapa_codigo,
        )
        if self.aplicar_secuencia_inicial and self.etapa_secuencia_actual and not self.is_bound:
            es_prueba = etapa_codigo.startswith("PRUEBA_")
            inicio = self.etapa_secuencia_actual.get("fecha_inicio_sugerida")
            self.initial.update({
                "tipo_relacion": ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                "tipo_regimen_inicial": (
                    ContratoTrabajador.TipoRegimenInicial.PRUEBA
                    if es_prueba
                    else ContratoTrabajador.TipoRegimenInicial.NINGUNO
                ),
                "dias_regimen_inicial": 30 if es_prueba else None,
                "fecha_inicio": inicio,
                "fecha_fin": (
                    inicio + timedelta(days=29)
                    if inicio and es_prueba
                    else inicio + relativedelta(years=1) - timedelta(days=1)
                    if inicio
                    else None
                ),
            })
        self.fields["dias_regimen_inicial"].widget.attrs.update(
            {"min": "1", "max": "30"}
        )

        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()
        trabajador = cleaned_data.get("trabajador")
        tipo_relacion = cleaned_data.get("tipo_relacion")
        fecha_inicio = cleaned_data.get("fecha_inicio")
        fecha_fin = cleaned_data.get("fecha_fin")
        regimen = cleaned_data.get("tipo_regimen_inicial")
        dias_regimen = cleaned_data.get("dias_regimen_inicial")
        motivo = (cleaned_data.get("motivo_temporalidad") or "").strip()
        plantilla = cleaned_data.get("plantilla")

        etapa_previa = None
        if trabajador and self.aplicar_secuencia_inicial:
            from .services.contratos_flujo_service import obtener_etapa_contractual_siguiente
            try:
                etapa_previa = obtener_etapa_contractual_siguiente(
                    trabajador,
                    excluir_contrato_id=self.instance.pk,
                )
            except forms.ValidationError as error:
                self.add_error(None, error)
            if etapa_previa:
                es_prueba = etapa_previa["codigo"].startswith("PRUEBA_")
                tipo_relacion = ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO
                regimen = (
                    ContratoTrabajador.TipoRegimenInicial.PRUEBA
                    if es_prueba
                    else ContratoTrabajador.TipoRegimenInicial.NINGUNO
                )
                dias_regimen = 30 if es_prueba else None
                cleaned_data["tipo_relacion"] = tipo_relacion
                cleaned_data["tipo_regimen_inicial"] = regimen
                cleaned_data["dias_regimen_inicial"] = dias_regimen
                cleaned_data["supuesto_temporalidad"] = None
                cleaned_data["motivo_temporalidad"] = None
                if fecha_inicio:
                    fecha_fin = (
                        fecha_inicio + timedelta(days=29)
                        if es_prueba
                        else fecha_inicio + relativedelta(years=1) - timedelta(days=1)
                    )
                    cleaned_data["fecha_fin"] = fecha_fin

        if trabajador and tipo_relacion and not self.errors.get("plantilla"):
            from .services.contratos_service import resolver_plantilla_borrador
            try:
                cleaned_data["plantilla"] = resolver_plantilla_borrador(
                    trabajador=trabajador,
                    tipo_relacion=tipo_relacion,
                    plantilla=plantilla,
                    etapa_codigo=etapa_previa.get("codigo") if etapa_previa else None,
                )
            except forms.ValidationError as error:
                self.add_error("plantilla", error)

        if tipo_relacion == ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO:
            cleaned_data["fecha_fin"] = None
            cleaned_data["motivo_temporalidad"] = None
            cleaned_data["supuesto_temporalidad"] = None
        elif tipo_relacion in (
            ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            ContratoTrabajador.TipoRelacion.TEMPORADA,
        ):
            if not fecha_fin:
                self.add_error(
                    "fecha_fin", "La fecha final es obligatoria para esta modalidad."
                )
            if not motivo and not self.aplicar_secuencia_inicial:
                self.add_error(
                    "motivo_temporalidad",
                    "Explica el motivo que justifica la temporalidad.",
                )
        elif tipo_relacion == ContratoTrabajador.TipoRelacion.OBRA_DETERMINADA:
            if not motivo:
                self.add_error(
                    "motivo_temporalidad",
                    "Describe la obra determinada que da origen a la relación.",
                )

        if (
            tipo_relacion != ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO
            and fecha_inicio
            and fecha_fin
            and fecha_fin < fecha_inicio
        ):
            self.add_error(
                "fecha_fin", "La fecha final no puede ser anterior a la fecha inicial."
            )

        if regimen == ContratoTrabajador.TipoRegimenInicial.PRUEBA:
            if not dias_regimen or dias_regimen <= 0:
                self.add_error(
                    "dias_regimen_inicial",
                    "Indica una duración positiva para el periodo de prueba.",
                )
            elif dias_regimen > 30:
                self.add_error(
                    "dias_regimen_inicial",
                    "La duración capturada no es válida.",
                )

            if not self.aplicar_secuencia_inicial:
                modalidad_admite_prueba = (
                    tipo_relacion
                    == ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO
                )
                if tipo_relacion == ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO:
                    duracion_relacion = None
                    if fecha_inicio and fecha_fin and fecha_fin >= fecha_inicio:
                        duracion_relacion = (fecha_fin - fecha_inicio).days + 1
                    modalidad_admite_prueba = bool(
                        duracion_relacion and duracion_relacion > 180
                    )
                if not modalidad_admite_prueba:
                    self.add_error(
                        "tipo_regimen_inicial",
                        "La modalidad seleccionada no admite esta configuración.",
                    )

            if (
                dias_regimen
                and fecha_inicio
                and fecha_fin
                and fecha_fin >= fecha_inicio
                and dias_regimen > (fecha_fin - fecha_inicio).days + 1
            ):
                self.add_error(
                    "dias_regimen_inicial",
                    "La duración del periodo inicial excede la vigencia del contrato.",
                )
            if trabajador and not self.aplicar_secuencia_inicial:
                from .services.contratos_flujo_service import (
                    trabajador_tiene_periodo_prueba_previo_misma_empresa,
                )
                if trabajador_tiene_periodo_prueba_previo_misma_empresa(
                    trabajador,
                    excluir_contrato_id=self.instance.pk,
                ):
                    self.add_error(
                        "tipo_regimen_inicial",
                        "Ya existe un antecedente que impide registrar esta configuración.",
                    )
        elif regimen == ContratoTrabajador.TipoRegimenInicial.NINGUNO:
            cleaned_data["dias_regimen_inicial"] = None

        if (
            trabajador
            and tipo_relacion
            and regimen
            and fecha_inicio
            and cleaned_data.get("fecha_fin")
            and self.aplicar_secuencia_inicial
            and not self.errors
        ):
            from .services.contratos_flujo_service import validar_borrador_secuencia

            try:
                self.etapa_secuencia = validar_borrador_secuencia(
                    trabajador,
                    tipo_relacion=tipo_relacion,
                    tipo_regimen_inicial=regimen,
                    dias_regimen_inicial=cleaned_data.get("dias_regimen_inicial"),
                    fecha_inicio=fecha_inicio,
                    fecha_fin=cleaned_data.get("fecha_fin"),
                    excluir_contrato_id=self.instance.pk,
                )
            except forms.ValidationError as error:
                self.add_error(None, error)

        if trabajador and fecha_inicio and not self.errors.get("fecha_fin"):
            from .services.contratos_flujo_service import (
                validar_ausencia_traslape_contractual,
            )
            try:
                validar_ausencia_traslape_contractual(
                    trabajador,
                    fecha_inicio=fecha_inicio,
                    fecha_fin=cleaned_data.get("fecha_fin"),
                    excluir_contrato_id=self.instance.pk,
                )
            except forms.ValidationError as error:
                self.add_error(None, error)

        return cleaned_data


class ContratoFirmadoForm(forms.ModelForm):
    class Meta:
        model = ContratoTrabajador
        fields = [
            "tipo_firma",
            "archivo_firmado",
            "fecha_firma",
            "observaciones_firma",
        ]

        widgets = {
            "fecha_firma": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observaciones_firma": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Por ahora dejamos aterrizado el flujo físico.
        self.fields["tipo_firma"].initial = (
            ContratoTrabajador.TipoFirma.AUTOGRAFA_ESCANEADA
        )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.FileInput):
                field.widget.attrs.update({"class": "form-control"})
            elif isinstance(field.widget, forms.DateInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()
        tipo_firma = cleaned_data.get("tipo_firma")
        archivo = cleaned_data.get("archivo_firmado")
        fecha_firma = cleaned_data.get("fecha_firma")

        if not fecha_firma:
            self.add_error("fecha_firma", "La fecha de firma es obligatoria.")

        if (
            tipo_firma == ContratoTrabajador.TipoFirma.AUTOGRAFA_ESCANEADA
            and not archivo
            and not self.instance.archivo_firmado
        ):
            self.add_error(
                "archivo_firmado",
                "Adjunta el contrato firmado para registrar la firma autógrafa escaneada.",
            )
        return cleaned_data


USUARIOS_TESTIGOS_ACTA = ("fabiola.preza", "anabell.coria")


class ActaAdministrativaForm(forms.ModelForm):
    testigo_1_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label="Testigo 1",
        empty_label="Selecciona un testigo autorizado",
    )

    testigo_2_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label="Testigo 2",
        empty_label="Selecciona un testigo autorizado",
    )

    class Meta:
        model = ActaAdministrativa
        fields = [
            "trabajador",
            "tipo_acta",
            "fecha_acta",
            "hora_acta",
            "fecha_hechos",
            "descripcion_hechos",
            "observaciones_internas",
        ]

        widgets = {
            "fecha_acta": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "hora_acta": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "fecha_hechos": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "descripcion_hechos": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Ejemplo: NO SE PRESENTÓ A LABORAR EL DÍA SÁBADO 2 DE MAYO DEL PRESENTE, SIN CONTAR CON PERMISO...",
                }
            ),
            "observaciones_internas": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Observaciones internas de RH, si aplica.",
                }
            ),
        }

        labels = {
            "trabajador": "Trabajador notificado",
            "tipo_acta": "Tipo de acta",
            "fecha_acta": "Fecha del acta",
            "hora_acta": "Hora del acta",
            "fecha_hechos": "Fecha de los hechos",
            "descripcion_hechos": "Descripción de los hechos",
            "observaciones_internas": "Observaciones internas",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        trabajadores_activos = (
            Trabajador.objects.filter(activo=True)
            .select_related("empresa", "area", "puesto")
            .order_by("nombre", "apellido_paterno", "apellido_materno")
        )

        testigos_autorizados = trabajadores_activos.filter(
            usuario__username__in=USUARIOS_TESTIGOS_ACTA
        )

        self.fields["trabajador"].queryset = trabajadores_activos
        self.fields["trabajador"].empty_label = "Selecciona el trabajador notificado"

        self.fields["testigo_1_trabajador"].queryset = testigos_autorizados
        self.fields["testigo_2_trabajador"].queryset = testigos_autorizados

        self.fields["testigo_1_trabajador"].widget.attrs.update(
            {"data-acta-testigo-1": "true"}
        )

        self.fields["testigo_2_trabajador"].widget.attrs.update(
            {"data-acta-testigo-2": "true"}
        )

        self.fields["trabajador"].widget.attrs.update({"data-acta-trabajador": "true"})

        self.fields["observaciones_internas"].required = False

        if self.instance and self.instance.pk:
            if self.instance.fecha_acta:
                self.fields["fecha_acta"].initial = self.instance.fecha_acta.strftime(
                    "%Y-%m-%d"
                )

            if self.instance.fecha_hechos:
                self.fields["fecha_hechos"].initial = (
                    self.instance.fecha_hechos.strftime("%Y-%m-%d")
                )

            if self.instance.hora_acta:
                self.fields["hora_acta"].initial = self.instance.hora_acta.strftime(
                    "%H:%M"
                )

            if self.instance.testigo_1:
                testigo_1 = testigos_autorizados.filter(
                    nombre__icontains=self.instance.testigo_1.split()[0]
                ).first()

                if testigo_1:
                    self.fields["testigo_1_trabajador"].initial = testigo_1

            if self.instance.testigo_2:
                testigo_2 = testigos_autorizados.filter(
                    nombre__icontains=self.instance.testigo_2.split()[0]
                ).first()

                if testigo_2:
                    self.fields["testigo_2_trabajador"].initial = testigo_2

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()

        trabajador = cleaned_data.get("trabajador")
        fecha_acta = cleaned_data.get("fecha_acta")
        fecha_hechos = cleaned_data.get("fecha_hechos")
        testigo_1 = cleaned_data.get("testigo_1_trabajador")
        testigo_2 = cleaned_data.get("testigo_2_trabajador")

        if fecha_acta and fecha_hechos and fecha_hechos > fecha_acta:
            self.add_error(
                "fecha_hechos",
                "La fecha de los hechos no puede ser posterior a la fecha del acta.",
            )

        if testigo_1 and testigo_2 and testigo_1.id == testigo_2.id:
            self.add_error(
                "testigo_2_trabajador",
                "El testigo 2 no puede ser la misma persona que el testigo 1.",
            )

        if trabajador and testigo_1 and trabajador.id == testigo_1.id:
            self.add_error(
                "testigo_1_trabajador",
                "El trabajador notificado no puede ser testigo de su propia acta.",
            )

        if trabajador and testigo_2 and trabajador.id == testigo_2.id:
            self.add_error(
                "testigo_2_trabajador",
                "El trabajador notificado no puede ser testigo de su propia acta.",
            )

        return cleaned_data

    def save(self, commit=True):
        acta = super().save(commit=False)

        testigo_1 = self.cleaned_data.get("testigo_1_trabajador")
        testigo_2 = self.cleaned_data.get("testigo_2_trabajador")

        acta.testigo_1 = testigo_1.nombre_completo if testigo_1 else ""
        acta.testigo_2 = testigo_2.nombre_completo if testigo_2 else ""

        if commit:
            acta.save()

        return acta


class ActaAdministrativaFirmadaForm(forms.ModelForm):
    class Meta:
        model = ActaAdministrativa
        fields = [
            "documento_firmado",
            "fecha_firma",
        ]

        widgets = {
            "fecha_firma": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "documento_firmado": forms.FileInput(
                attrs={"accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png"}
            ),
        }

        labels = {
            "documento_firmado": "Acta firmada",
            "fecha_firma": "Fecha de firma",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields["fecha_firma"].initial = self.instance.fecha_firma.strftime(
                "%Y-%m-%d"
            )

        for field_name, field in self.fields.items():
            field.widget.attrs.update({"class": "form-control"})


def calcular_siguiente_dia_habil(fecha_base):
    if not fecha_base:
        return None

    fecha = fecha_base + timedelta(days=1)

    while True:
        es_domingo = fecha.weekday() == 6

        es_dia_no_laborable = DiaNoLaborable.objects.filter(
            activo=True, fecha_inicio__lte=fecha, fecha_fin__gte=fecha
        ).exists()

        if not es_domingo and not es_dia_no_laborable:
            return fecha

        fecha += timedelta(days=1)


class MemorandumForm(forms.ModelForm):
    destinatarios = forms.ModelMultipleChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        widget=forms.MultipleHiddenInput,
        label="Trabajadores destinatarios",
    )

    class Meta:
        model = Memorandum
        fields = [
            "empresa",
            "tipo_destinatario",
            "area",
            "trabajador",
            "destinatarios",
            "fecha_emision",
            "asunto",
            "contenido",
            "fecha_relacionada",
            "fecha_fin_periodo",
            "fecha_reincorporacion",
            "observaciones",
        ]

        widgets = {
            "fecha_emision": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_relacionada": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_reincorporacion": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "contenido": forms.Textarea(
                attrs={
                    "rows": 6,
                    "placeholder": "Escribe el contenido principal del memorándum.",
                }
            ),
            "observaciones": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Observaciones internas, si aplica."}
            ),
            "fecha_fin_periodo": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
        }

        labels = {
            "empresa": "Empresa",
            "tipo_destinatario": "Dirigido a",
            "area": "Área",
            "trabajador": "Trabajador",
            "fecha_emision": "Fecha de emisión",
            "asunto": "Título o motivo del memorándum",
            "contenido": "Contenido",
            "fecha_relacionada": "Fecha inicio del periodo",
            "fecha_fin_periodo": "Fecha fin del periodo",
            "fecha_reincorporacion": "Fecha de reincorporación",
            "observaciones": "Observaciones internas",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["empresa"].queryset = Empresa.objects.filter(activa=True).order_by(
            "nombre_comercial"
        )

        self.fields["empresa"].empty_label = "Selecciona una empresa"

        self.fields["area"].queryset = Area.objects.filter(activa=True).order_by(
            "nombre"
        )

        self.fields["area"].empty_label = "Selecciona un área"

        self.fields["trabajador"].queryset = (
            Trabajador.objects.filter(activo=True)
            .select_related("empresa", "area", "puesto")
            .order_by("nombre", "apellido_paterno", "apellido_materno")
        )

        self.fields["trabajador"].empty_label = "Selecciona un trabajador"
        destinatarios_queryset = Trabajador.objects.filter(activo=True)
        if self.instance and self.instance.pk:
            destinatarios_queryset = (
                destinatarios_queryset
                | self.instance.destinatarios.all()
            )
        self.fields["destinatarios"].queryset = (
            destinatarios_queryset.distinct().select_related(
                "empresa", "area", "puesto"
            ).order_by("nombre", "apellido_paterno", "apellido_materno")
        )
        if self.instance and self.instance.pk:
            self.fields["destinatarios"].initial = self.instance.destinatarios.all()
        self.fields["area"].required = False
        self.fields["trabajador"].required = False
        self.fields["fecha_relacionada"].required = False
        self.fields["fecha_reincorporacion"].required = False
        self.fields["fecha_reincorporacion"].widget.attrs["readonly"] = True
        self.fields["asunto"].widget.attrs[
            "placeholder"
        ] = "Ejemplo: Suspensión de actividades por día no laborable"
        self.fields["observaciones"].required = False
        self.fields["fecha_fin_periodo"].required = False
        self.fields["fecha_reincorporacion"].required = False

        if self.instance and self.instance.pk:
            if self.instance.fecha_emision:
                self.fields["fecha_emision"].initial = (
                    self.instance.fecha_emision.strftime("%Y-%m-%d")
                )

            if self.instance.fecha_relacionada:
                self.fields["fecha_relacionada"].initial = (
                    self.instance.fecha_relacionada.strftime("%Y-%m-%d")
                )

            if self.instance.fecha_reincorporacion:
                self.fields["fecha_reincorporacion"].initial = (
                    self.instance.fecha_reincorporacion.strftime("%Y-%m-%d")
                )
            if self.instance.fecha_fin_periodo:
                self.fields["fecha_fin_periodo"].initial = (
                    self.instance.fecha_fin_periodo.strftime("%Y-%m-%d")
                )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()

        tipo_destinatario = cleaned_data.get("tipo_destinatario")
        empresa = cleaned_data.get("empresa")
        area = cleaned_data.get("area")
        trabajador = cleaned_data.get("trabajador")
        destinatarios = cleaned_data.get("destinatarios")
        fecha_relacionada = cleaned_data.get("fecha_relacionada")
        fecha_fin_periodo = cleaned_data.get("fecha_fin_periodo")
        fecha_reincorporacion = cleaned_data.get("fecha_reincorporacion")

        if tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADOR and trabajador:
            empresa = trabajador.empresa
            cleaned_data["empresa"] = empresa
            cleaned_data["area"] = None
            cleaned_data["destinatarios"] = Trabajador.objects.none()
        elif tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADORES:
            cleaned_data["trabajador"] = None
            cleaned_data["area"] = None
        elif tipo_destinatario == Memorandum.DestinatarioTipo.AREA:
            cleaned_data["trabajador"] = None
            cleaned_data["destinatarios"] = Trabajador.objects.none()
        else:
            cleaned_data["area"] = None
            cleaned_data["trabajador"] = None
            cleaned_data["destinatarios"] = Trabajador.objects.none()

        if tipo_destinatario == Memorandum.DestinatarioTipo.TODO_PERSONAL:
            if not empresa:
                self.add_error(
                    "empresa", "Debes seleccionar la empresa para el memorándum."
                )

        if tipo_destinatario == Memorandum.DestinatarioTipo.EMPRESA:
            if not empresa:
                self.add_error("empresa", "Debes seleccionar una empresa.")

        if tipo_destinatario == Memorandum.DestinatarioTipo.AREA:
            if not area:
                self.add_error("area", "Debes seleccionar el área destinataria.")

            if not empresa:
                self.add_error("empresa", "Debes seleccionar la empresa.")

        if tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADOR:
            if not trabajador:
                self.add_error(
                    "trabajador", "Debes seleccionar el trabajador destinatario."
                )

        if tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADORES:
            if not empresa:
                self.add_error("empresa", "Debes seleccionar una empresa.")
            if not destinatarios:
                self.add_error(
                    "destinatarios",
                    "Selecciona al menos un trabajador destinatario.",
                )
            elif empresa and any(
                trabajador_destino.empresa_id != empresa.pk
                for trabajador_destino in destinatarios
            ):
                self.add_error(
                    "destinatarios",
                    "Todos los destinatarios deben pertenecer a la empresa seleccionada.",
                )

        if fecha_relacionada and fecha_fin_periodo:
            if fecha_fin_periodo < fecha_relacionada:
                self.add_error(
                    "fecha_fin_periodo",
                    "La fecha fin del periodo no puede ser menor que la fecha inicio.",
                )

        if fecha_fin_periodo:
            cleaned_data["fecha_reincorporacion"] = calcular_siguiente_dia_habil(
                fecha_fin_periodo
            )

        elif fecha_relacionada:
            cleaned_data["fecha_reincorporacion"] = calcular_siguiente_dia_habil(
                fecha_relacionada
            )

        return cleaned_data


class MemorandumFirmadoForm(forms.ModelForm):
    class Meta:
        model = Memorandum
        fields = [
            "documento_firmado",
            "fecha_firma",
        ]

        widgets = {
            "fecha_firma": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "documento_firmado": forms.FileInput(
                attrs={"accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png"}
            ),
        }

        labels = {
            "documento_firmado": "Memorándum firmado",
            "fecha_firma": "Fecha de firma",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields["fecha_firma"].initial = self.instance.fecha_firma.strftime(
                "%Y-%m-%d"
            )

        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})


class CartaRecomendacionForm(forms.ModelForm):
    class Meta:
        model = CartaRecomendacion
        fields = [
            "empresa",
            "tipo_persona",
            "trabajador",
            "persona_recomendada",
            "fecha_emision",
            "destinatario",
            "asunto",
            "anios_conocer",
            "descripcion_recomendacion",
            "observaciones",
        ]

        widgets = {
            "fecha_emision": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "descripcion_recomendacion": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "Ejemplo: Demostró ser una persona responsable, respetuosa, servicial y colaboradora.",
                }
            ),
            "observaciones": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Observaciones internas, si aplica."}
            ),
        }

        labels = {
            "empresa": "Empresa",
            "tipo_persona": "Tipo de persona",
            "trabajador": "Trabajador",
            "persona_recomendada": "Persona recomendada",
            "fecha_emision": "Fecha de emisión",
            "destinatario": "Destinatario",
            "asunto": "Asunto",
            "anios_conocer": "Años de conocerlo",
            "descripcion_recomendacion": "Descripción de la recomendación",
            "observaciones": "Observaciones internas",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["empresa"].queryset = Empresa.objects.filter(activa=True).order_by(
            "nombre_comercial"
        )

        self.fields["empresa"].empty_label = "Selecciona una empresa"

        self.fields["trabajador"].queryset = (
            Trabajador.objects.filter(activo=True)
            .select_related("empresa", "area", "puesto")
            .order_by("nombre", "apellido_paterno", "apellido_materno")
        )

        self.fields["trabajador"].empty_label = "Selecciona un trabajador"

        self.fields["trabajador"].required = False
        self.fields["persona_recomendada"].required = False
        self.fields["observaciones"].required = False

        if self.instance and self.instance.pk:
            if self.instance.fecha_emision:
                self.fields["fecha_emision"].initial = (
                    self.instance.fecha_emision.strftime("%Y-%m-%d")
                )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

        self.fields["tipo_persona"].widget.attrs.update(
            {"data-carta-tipo-persona": "true"}
        )

        self.fields["trabajador"].widget.attrs.update({"data-carta-trabajador": "true"})

        self.fields["persona_recomendada"].widget.attrs.update(
            {"data-carta-persona-recomendada": "true"}
        )

    def clean(self):
        cleaned_data = super().clean()

        tipo_persona = cleaned_data.get("tipo_persona")
        trabajador = cleaned_data.get("trabajador")
        persona_recomendada = cleaned_data.get("persona_recomendada")
        empresa = cleaned_data.get("empresa")

        if tipo_persona == CartaRecomendacion.TipoPersona.TRABAJADOR:
            if not trabajador:
                self.add_error(
                    "trabajador", "Debes seleccionar el trabajador recomendado."
                )

        if tipo_persona == CartaRecomendacion.TipoPersona.EXTERNO:
            if not persona_recomendada:
                self.add_error(
                    "persona_recomendada",
                    "Debes escribir el nombre de la persona recomendada.",
                )

            if not empresa:
                self.add_error(
                    "empresa", "Debes seleccionar la empresa que emite la carta."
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
            "documento_firmado",
            "fecha_firma",
        ]

        widgets = {
            "fecha_firma": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "documento_firmado": forms.FileInput(
                attrs={"accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png"}
            ),
        }

        labels = {
            "documento_firmado": "Carta firmada",
            "fecha_firma": "Fecha de firma",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields["fecha_firma"].initial = self.instance.fecha_firma.strftime(
                "%Y-%m-%d"
            )

        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})


class DocumentoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = DocumentoTrabajador
        fields = [
            "tipo_documento",
            "nombre",
            "archivo",
            "fecha_documento",
            "fecha_vencimiento",
            "observaciones",
            "activo",
        ]

        widgets = {
            "archivo": forms.FileInput(
                attrs={"accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png"}
            ),
            "fecha_documento": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_vencimiento": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean_archivo(self):
        return validar_archivo_expediente(self.cleaned_data.get("archivo"))


def validar_archivo_expediente(archivo):
    return validar_documento_laboral(archivo)


class ResguardoTrabajadorForm(forms.ModelForm):
    class Meta:
        model = ResguardoTrabajador
        fields = [
            "persona_operativa",
            "trabajador",
            "responsable_entrega",
            "fecha_entrega",
            "evidencia_fotografica_1",
            "evidencia_fotografica_2",
            "evidencia_fotografica_3",
            "observaciones",
        ]

        widgets = {
            "fecha_entrega": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "evidencia_fotografica_1": forms.FileInput(
                attrs={
                    "accept": "image/*",
                    "capture": "environment",
                }
            ),
            "evidencia_fotografica_2": forms.FileInput(
                attrs={
                    "accept": "image/*",
                    "capture": "environment",
                }
            ),
            "evidencia_fotografica_3": forms.FileInput(
                attrs={
                    "accept": "image/*",
                    "capture": "environment",
                }
            ),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        trabajador = kwargs.pop("trabajador", None)
        super().__init__(*args, **kwargs)

        disponibles = Trabajador.objects.filter(activo=True).exclude(
            estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        )
        self.fields["persona_operativa"].queryset = PersonaOperativa.objects.select_related(
            "trabajador", "personal_externo"
        ).order_by("pk")
        self.fields["persona_operativa"].label = "Persona responsable del resguardo"
        self.fields["trabajador"].required = False
        if self.instance.pk:
            # Conservar el titular histórico, sin permitir reasignaciones.
            disponibles = Trabajador.objects.filter(pk=self.instance.trabajador_id)
            self.fields["trabajador"].disabled = True
            self.fields["persona_operativa"].disabled = True
        self.fields["trabajador"].queryset = disponibles.order_by(
            "apellido_paterno", "apellido_materno", "nombre"
        )

        if trabajador:
            self.fields["trabajador"].initial = trabajador
            self.fields["trabajador"].disabled = True
            persona = getattr(trabajador, "identidad_operativa", None)
            if persona:
                self.fields["persona_operativa"].initial = persona
                self.fields["persona_operativa"].disabled = True

        if self.instance and self.instance.pk and self.instance.fecha_entrega:
            self.fields["fecha_entrega"].initial = self.instance.fecha_entrega.strftime(
                "%Y-%m-%d"
            )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        datos = super().clean()
        persona = datos.get("persona_operativa")
        trabajador = datos.get("trabajador")
        if not persona and not trabajador:
            raise forms.ValidationError("Selecciona la persona responsable del resguardo.")
        if persona and trabajador and persona.trabajador_id not in {None, trabajador.pk}:
            raise forms.ValidationError(
                "La identidad operativa no corresponde al trabajador seleccionado."
            )
        if persona and persona.trabajador_id and not trabajador:
            datos["trabajador"] = persona.trabajador
        return datos

    def save(self, commit=True):
        instancia = super().save(commit=False)
        if instancia.persona_operativa_id and not instancia.trabajador_id:
            instancia.trabajador = instancia.persona_operativa.trabajador
        elif instancia.trabajador_id and not instancia.persona_operativa_id:
            instancia.persona_operativa = getattr(
                instancia.trabajador, "identidad_operativa", None
            )
        if commit:
            instancia.save()
            self.save_m2m()
        return instancia


class DetalleResguardoTrabajadorForm(forms.ModelForm):
    def clean_tipo_control(self):
        valor = self.cleaned_data["tipo_control"]
        if valor == DetalleResguardoTrabajador.TipoControl.POR_CLASIFICAR:
            raise forms.ValidationError("Indica si requiere devolución o se desgasta por uso.")
        return valor

    def clean_cantidad(self):
        valor = self.cleaned_data["cantidad"]
        if valor <= 0:
            raise forms.ValidationError("La cantidad debe ser mayor que cero.")
        return valor

    class Meta:
        model = DetalleResguardoTrabajador
        fields = [
            "tipo_articulo",
            "tipo_control",
            "nombre_articulo",
            "cantidad",
            "talla",
            "color",
            "marca",
            "modelo",
            "numero_serie",
            "descripcion",
        ]

        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})


class BaseDetalleResguardoIndividualFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        limite = max(1, self.instance.detalles.count()) if self.instance.pk else 1
        filas = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(filas) > limite:
            raise forms.ValidationError("El resguardo individual admite un solo artículo (con su cantidad).")


DetalleResguardoFormSet = inlineformset_factory(
    ResguardoTrabajador,
    DetalleResguardoTrabajador,
    form=DetalleResguardoTrabajadorForm,
    formset=BaseDetalleResguardoIndividualFormSet,
    extra=0,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


class ResguardoColectivoForm(forms.ModelForm):
    class Meta:
        model = ResguardoColectivo
        fields = [
            "empresa",
            "tipo_grupo",
            "area",
            "nombre_grupo",
            "modalidad_uso",
            "responsable_entrega",
            "fecha_entrega",
            "observaciones",
        ]
        widgets = {
            "fecha_entrega": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and self.instance.fecha_entrega:
            self.fields["fecha_entrega"].initial = self.instance.fecha_entrega.strftime(
                "%Y-%m-%d"
            )

        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()
        return cleaned_data


class ParticipanteResguardoColectivoForm(forms.ModelForm):
    articulo_identificador = forms.CharField(
        required=False, label="Etiqueta / identificador"
    )
    articulo_cantidad = forms.DecimalField(
        required=False, min_value=0.01, initial=1, label="Cantidad asignada"
    )
    articulo_talla = forms.CharField(required=False, label="Talla")
    articulo_color = forms.CharField(required=False, label="Color")
    articulo_marca = forms.CharField(required=False, label="Marca")
    articulo_modelo = forms.CharField(required=False, label="Modelo")
    articulo_numero_serie = forms.CharField(required=False, label="Número de serie")
    articulo_descripcion = forms.CharField(
        required=False,
        label="Descripción / características",
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    articulo_evidencia = forms.ImageField(
        required=False,
        label="Fotografía de lo asignado",
        widget=forms.FileInput(attrs={"accept": "image/*", "capture": "environment"}),
    )

    class Meta:
        model = ParticipanteResguardoColectivo
        fields = [
            "persona_operativa",
            "trabajador",
            "nombre_externo",
            "empresa_externa",
            "observaciones",
        ]
        widgets = {
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["persona_operativa"].queryset = PersonaOperativa.objects.select_related(
            "trabajador__empresa", "trabajador__area", "trabajador__puesto",
            "personal_externo__empresa", "personal_externo__area", "personal_externo__puesto",
        ).order_by("pk")
        self.fields["persona_operativa"].required = False
        self.fields["persona_operativa"].label = "Persona registrada"
        self.fields["trabajador"].queryset = Trabajador.objects.filter(
            activo=True,
        ).select_related("empresa", "area", "puesto")
        self.fields["trabajador"].required = False
        if self.instance and self.instance.pk:
            asignacion = (
                self.instance.asignaciones.filter(asignacion_origen__isnull=True)
                .order_by("pk")
                .first()
            )
            if asignacion:
                self.fields["articulo_identificador"].initial = asignacion.identificador
                self.fields["articulo_cantidad"].initial = asignacion.cantidad
                self.fields["articulo_talla"].initial = asignacion.talla
                self.fields["articulo_color"].initial = asignacion.color
                self.fields["articulo_marca"].initial = asignacion.marca
                self.fields["articulo_modelo"].initial = asignacion.modelo
                self.fields["articulo_numero_serie"].initial = asignacion.numero_serie
                self.fields["articulo_descripcion"].initial = asignacion.descripcion
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})


class BaseParticipanteResguardoColectivoFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return

        vistos = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue

            persona = form.cleaned_data.get("persona_operativa")
            trabajador = form.cleaned_data.get("trabajador")
            nombre_externo = (form.cleaned_data.get("nombre_externo") or "").strip()

            origenes = sum(bool(valor) for valor in (persona, trabajador, nombre_externo))
            if origenes != 1:
                raise forms.ValidationError(
                    "Cada participante debe usar una sola identidad registrada o un nombre externo."
                )

            clave = (
                ("persona", persona.pk)
                if persona
                else ("trabajador", trabajador.pk)
                if trabajador
                else ("externo", nombre_externo.casefold())
            )
            if clave in vistos:
                raise forms.ValidationError("No puedes repetir un participante.")
            vistos.add(clave)

            if self.instance.tipo_grupo == ResguardoColectivo.TipoGrupo.AREA:
                participante_area_id = (
                    persona.area.pk if persona and persona.area else
                    trabajador.area_id if trabajador else None
                )
                if participante_area_id != self.instance.area_id:
                    raise forms.ValidationError(
                        "En un resguardo por área, todas las personas deben pertenecer a esa área."
                    )
            elif (
                self.instance.tipo_grupo
                == ResguardoColectivo.TipoGrupo.PERSONAL_EXTERNO
            ):
                if persona:
                    if not persona.es_personal_externo:
                        raise forms.ValidationError(
                            "Este grupo admite únicamente personal externo registrado."
                        )
                elif trabajador or not nombre_externo:
                    raise forms.ValidationError(
                        "Selecciona personal externo registrado o captura su nombre."
                    )
            elif not (persona or trabajador):
                raise forms.ValidationError(
                    "En un grupo personalizado selecciona una persona registrada."
                )


class DetalleResguardoColectivoForm(forms.ModelForm):
    class Meta:
        model = DetalleResguardoColectivo
        fields = [
            "tipo_articulo",
            "tipo_control",
            "nombre_articulo",
            "cantidad",
            "talla",
            "color",
            "marca",
            "modelo",
            "numero_serie",
            "descripcion",
            "evidencia_entrega",
        ]
        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 2}),
            "evidencia_entrega": forms.FileInput(
                attrs={"accept": "image/*", "capture": "environment"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})


ParticipanteResguardoColectivoFormSet = inlineformset_factory(
    ResguardoColectivo,
    ParticipanteResguardoColectivo,
    form=ParticipanteResguardoColectivoForm,
    formset=BaseParticipanteResguardoColectivoFormSet,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=True,
)

DetalleResguardoColectivoFormSet = inlineformset_factory(
    ResguardoColectivo,
    DetalleResguardoColectivo,
    form=DetalleResguardoColectivoForm,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=True,
    max_num=1,
    validate_max=True,
)


class AsignacionDetalleResguardoColectivoForm(forms.ModelForm):
    class Meta:
        model = AsignacionDetalleResguardoColectivo
        fields = [
            "participante",
            "identificador",
            "cantidad",
            "talla",
            "color",
            "marca",
            "modelo",
            "numero_serie",
            "descripcion",
            "evidencia_entrega",
            "observaciones",
        ]
        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 2}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
            "evidencia_entrega": forms.FileInput(
                attrs={"accept": "image/*", "capture": "environment"}
            ),
        }

    def __init__(self, *args, **kwargs):
        resguardo = kwargs.pop("resguardo", None)
        super().__init__(*args, **kwargs)
        if resguardo is not None:
            self.fields["participante"].queryset = (
                ParticipanteResguardoColectivo.objects.filter(resguardo=resguardo)
                .exclude(
                    estado=ParticipanteResguardoColectivo.EstadoParticipante.CANCELADO
                )
                .order_by("orden", "pk")
            )
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})


class BaseAsignacionDetalleResguardoColectivoFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return

        cantidad_total = 0
        claves = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            cantidad_total += form.cleaned_data.get("cantidad") or 0
            participante = form.cleaned_data.get("participante")
            if not participante:
                raise forms.ValidationError(
                    "Cada partida debe corresponder a un participante."
                )
            identificador = (form.cleaned_data.get("identificador") or "").strip()
            clave = (
                participante.pk if participante else None,
                identificador.casefold(),
            )
            if clave in claves:
                raise forms.ValidationError(
                    "No puedes repetir la misma etiqueta para un participante."
                )
            claves.add(clave)

        if cantidad_total > (self.instance.cantidad or 0):
            raise forms.ValidationError(
                "La suma de asignaciones supera la cantidad disponible del artículo."
            )


def crear_asignacion_detalle_resguardo_colectivo_formset(extra=1):
    return inlineformset_factory(
        DetalleResguardoColectivo,
        AsignacionDetalleResguardoColectivo,
        form=AsignacionDetalleResguardoColectivoForm,
        formset=BaseAsignacionDetalleResguardoColectivoFormSet,
        extra=extra,
        can_delete=True,
    )


AsignacionDetalleResguardoColectivoFormSet = (
    crear_asignacion_detalle_resguardo_colectivo_formset()
)


class ResguardoColectivoFirmadoForm(forms.ModelForm):
    class Meta:
        model = ResguardoColectivo
        fields = ["documento_firmado", "fecha_firma"]
        widgets = {
            "documento_firmado": forms.FileInput(
                attrs={"class": "form-control", "accept": ".pdf,.doc,.docx"}
            ),
            "fecha_firma": forms.DateInput(
                attrs={"class": "form-control", "type": "date"},
                format="%Y-%m-%d",
            ),
        }


class MovimientoArticuloColectivoForm(forms.Form):
    detalle = forms.ModelChoiceField(queryset=DetalleResguardoColectivo.objects.none())
    asignacion = forms.ModelChoiceField(
        queryset=AsignacionDetalleResguardoColectivo.objects.none(),
        required=False,
        help_text="Déjalo vacío para artículos de uso compartido.",
    )
    tipo_movimiento = forms.ChoiceField(
        choices=[
            choice
            for choice in MovimientoArticuloResguardoColectivo.TipoMovimiento.choices
            if choice[0] in {"DEVOLUCION", "FIN_VIDA_USO", "DANADO", "EXTRAVIADO"}
        ]
    )
    cantidad = forms.DecimalField(min_value=0.01, decimal_places=2)
    fecha_movimiento = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    causa = forms.ChoiceField(
        choices=DetalleCierreResguardoTrabajador.Causa.choices,
        required=False,
    )
    responsabilidad = forms.ChoiceField(
        choices=DetalleCierreResguardoTrabajador.Responsabilidad.choices,
        required=False,
    )
    observaciones = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp,.pdf"}),
    )

    def __init__(self, *args, resguardo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["detalle"].queryset = resguardo.detalles.all()
        self.fields["asignacion"].queryset = (
            AsignacionDetalleResguardoColectivo.objects.filter(
                detalle__resguardo=resguardo,
                estado__in=[
                    AsignacionDetalleResguardoColectivo.EstadoAsignacion.ACTIVA,
                    AsignacionDetalleResguardoColectivo.EstadoAsignacion.PARCIAL,
                ],
            ).select_related("detalle", "participante")
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                (
                    "form-select"
                    if isinstance(field.widget, forms.Select)
                    else "form-control"
                ),
            )


class ReposicionIndividualColectivaForm(forms.Form):
    asignacion_origen = forms.ModelChoiceField(
        queryset=AsignacionDetalleResguardoColectivo.objects.none()
    )
    cantidad = forms.DecimalField(min_value=0.01, decimal_places=2)
    identificador = forms.CharField(
        max_length=120, help_text="Etiqueta del artículo sustituto."
    )
    fecha_movimiento = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    observaciones = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp,.pdf"}),
    )

    def __init__(self, *args, resguardo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asignacion_origen"].queryset = (
            AsignacionDetalleResguardoColectivo.objects.filter(
                detalle__resguardo=resguardo,
                detalle__modalidad_uso=DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL,
                estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.CERRADA,
            ).select_related("detalle", "participante")
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                (
                    "form-select"
                    if isinstance(field.widget, forms.Select)
                    else "form-control"
                ),
            )


class ReposicionCompartidaForm(forms.Form):
    movimiento_origen = forms.ModelChoiceField(
        queryset=MovimientoArticuloResguardoColectivo.objects.none()
    )
    cantidad = forms.DecimalField(min_value=0.01, decimal_places=2)
    fecha_movimiento = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    observaciones = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp,.pdf"}),
    )

    def __init__(self, *args, resguardo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["movimiento_origen"].queryset = (
            MovimientoArticuloResguardoColectivo.objects.filter(
                detalle__resguardo=resguardo,
                detalle__modalidad_uso=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
                asignacion__isnull=True,
                tipo_movimiento__in=[
                    "DEVOLUCION",
                    "FIN_VIDA_USO",
                    "DANADO",
                    "EXTRAVIADO",
                ],
            ).select_related("detalle")
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                (
                    "form-select"
                    if isinstance(field.widget, forms.Select)
                    else "form-control"
                ),
            )


class SalidaParticipanteColectivoForm(forms.Form):
    participante = forms.ModelChoiceField(
        queryset=ParticipanteResguardoColectivo.objects.none()
    )
    tipo_salida = forms.ChoiceField(
        choices=[
            choice
            for choice in MovimientoParticipanteResguardoColectivo.TipoMovimiento.choices
            if choice[0]
            in {"SALIDA_RENUNCIA", "SALIDA_BAJA", "CAMBIO_AREA", "SALIDA_GRUPO"}
        ]
    )
    fecha_movimiento = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    observaciones = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp,.pdf"}),
    )

    def __init__(self, *args, resguardo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["participante"].queryset = resguardo.participantes.filter(
            estado=ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                (
                    "form-select"
                    if isinstance(field.widget, forms.Select)
                    else "form-control"
                ),
            )


class ReincorporacionParticipanteColectivoForm(forms.Form):
    participante = forms.ModelChoiceField(
        queryset=ParticipanteResguardoColectivo.objects.none()
    )
    fecha_movimiento = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    observaciones = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    evidencia = forms.FileField(
        required=False,
        widget=forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png,.webp,.pdf"}),
    )

    def __init__(self, *args, resguardo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["participante"].queryset = resguardo.participantes.filter(
            estado=ParticipanteResguardoColectivo.EstadoParticipante.SALIO
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                (
                    "form-select"
                    if isinstance(field.widget, forms.Select)
                    else "form-control"
                ),
            )


class ResguardoFirmadoForm(forms.ModelForm):
    class Meta:
        model = ResguardoTrabajador
        fields = [
            "documento_firmado",
            "fecha_firma",
        ]

        widgets = {
            "fecha_firma": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields["fecha_firma"].initial = self.instance.fecha_firma.strftime(
                "%Y-%m-%d"
            )

        for field_name, field in self.fields.items():
            field.widget.attrs.update({"class": "form-control"})


class CierreResguardoForm(forms.Form):
    fecha_cierre = forms.DateField(
        label="Fecha de recepción / cierre",
        initial=timezone.localdate,
        widget=forms.DateInput(
            attrs={
                "type": "date",
                "class": "form-control",
            },
            format="%Y-%m-%d",
        ),
    )

    evidencia_general = forms.FileField(
        label="Evidencia general",
        required=False,
        widget=forms.FileInput(
            attrs={
                "class": "form-control",
                "accept": ".jpg,.jpeg,.png,.webp,.pdf",
            }
        ),
    )

    observaciones = forms.CharField(
        label="Observaciones generales",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": ("Observaciones generales de esta recepción..."),
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["fecha_cierre"].widget.attrs[
            "max"
        ] = timezone.localdate().isoformat()


class MovimientoCierreResguardoForm(forms.Form):
    detalle = forms.ModelChoiceField(
        queryset=DetalleResguardoTrabajador.objects.none(),
        label="Artículo",
        empty_label="Selecciona un artículo",
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )

    cantidad = forms.DecimalField(
        label="Cantidad",
        min_value=0.01,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": "0.01",
            }
        ),
    )

    resultado = forms.ChoiceField(
        label="Resultado",
        choices=[
            opcion
            for opcion in DetalleCierreResguardoTrabajador.Resultado.choices
            if opcion[0] != DetalleCierreResguardoTrabajador.Resultado.CANCELADO
        ],
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )

    causa = forms.ChoiceField(
        label="Causa",
        choices=DetalleCierreResguardoTrabajador.Causa.choices,
        initial=(DetalleCierreResguardoTrabajador.Causa.POR_DETERMINAR),
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )

    recibido_fisicamente = forms.BooleanField(
        label="Artículo recibido físicamente",
        required=False,
        widget=forms.CheckboxInput(
            attrs={
                "class": "form-check-input",
            }
        ),
    )

    responsabilidad = forms.ChoiceField(
        label="Responsabilidad",
        choices=(DetalleCierreResguardoTrabajador.Responsabilidad.choices),
        initial=(DetalleCierreResguardoTrabajador.Responsabilidad.POR_DETERMINAR),
        widget=forms.Select(
            attrs={
                "class": "form-select",
            }
        ),
    )

    observaciones = forms.CharField(
        label="Descripción / observaciones",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": (
                    "Describe daño, accidente, extravío "
                    "o cualquier situación relevante..."
                ),
            }
        ),
    )

    evidencia = forms.FileField(
        label="Evidencia del artículo",
        required=False,
        widget=forms.FileInput(
            attrs={
                "class": "form-control",
                "accept": ".jpg,.jpeg,.png,.webp,.pdf",
            }
        ),
    )

    def __init__(
        self,
        *args,
        resguardo=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        if resguardo:
            from .services.resguardos_cierre_service import (
                cantidad_pendiente_detalle,
            )

            ids_pendientes = [
                detalle.id
                for detalle in resguardo.detalles.all()
                if cantidad_pendiente_detalle(detalle) > 0
            ]
            self.fields["detalle"].queryset = DetalleResguardoTrabajador.objects.filter(
                resguardo=resguardo, id__in=ids_pendientes
            ).order_by("id")

    def has_changed(self):
        """
        Ignora una fila adicional que no contiene artículo ni datos capturados.

        Los selectores de resultado, causa y responsabilidad envían valores
        predeterminados aunque la persona no haya utilizado la fila. Sin esta
        distinción, Django considera esa fila como modificada y exige artículo
        y cantidad, bloqueando el cierre de la única partida real.
        """
        if self.is_bound:
            campos_capturados = (
                "detalle",
                "cantidad",
                "observaciones",
            )
            tiene_dato = any(
                str(self.data.get(self.add_prefix(campo), "")).strip()
                for campo in campos_capturados
            )
            tiene_archivo = bool(self.files.get(self.add_prefix("evidencia")))

            if not tiene_dato and not tiene_archivo:
                return False

        return super().has_changed()


MovimientoCierreResguardoFormSet = formset_factory(
    MovimientoCierreResguardoForm,
    # min_num ya aporta la única fila inicial necesaria. Usar además extra=1
    # mostraba dos partidas aunque el resguardo tuviera un solo artículo.
    extra=0,
    min_num=1,
    validate_min=True,
    can_delete=True,
)


class RenunciaVoluntariaEmpleadoForm(forms.ModelForm):
    testigo_1_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label="Testigo 1",
        empty_label="Selecciona un testigo",
    )

    testigo_2_trabajador = forms.ModelChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        label="Testigo 2",
        empty_label="Selecciona un testigo",
    )

    class Meta:
        model = RenunciaVoluntaria
        fields = [
            "fecha_renuncia",
            "fecha_baja",
            "motivo",
        ]

        widgets = {
            "fecha_renuncia": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_baja": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "motivo": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Ejemplo: motivos personales y así convenir a mis intereses",
                }
            ),
        }

        labels = {
            "fecha_renuncia": "Fecha de renuncia",
            "fecha_baja": "Fecha efectiva de baja",
            "motivo": "Motivo de la renuncia",
        }

    def __init__(self, *args, **kwargs):
        self.trabajador = kwargs.pop("trabajador", None)
        super().__init__(*args, **kwargs)

        trabajadores_activos = (
            Trabajador.objects.filter(activo=True)
            .select_related("empresa", "area", "puesto")
            .order_by("nombre", "apellido_paterno", "apellido_materno")
        )

        if self.trabajador:
            trabajadores_activos = trabajadores_activos.exclude(id=self.trabajador.id)

        self.fields["testigo_1_trabajador"].queryset = trabajadores_activos
        self.fields["testigo_2_trabajador"].queryset = trabajadores_activos

        if self.instance and self.instance.pk:
            if self.instance.fecha_renuncia:
                self.fields["fecha_renuncia"].initial = (
                    self.instance.fecha_renuncia.strftime("%Y-%m-%d")
                )

            if self.instance.fecha_baja:
                self.fields["fecha_baja"].initial = self.instance.fecha_baja.strftime(
                    "%Y-%m-%d"
                )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})

        self.fields["testigo_1_trabajador"].widget.attrs.update(
            {"data-renuncia-testigo-1": "true"}
        )

        self.fields["testigo_2_trabajador"].widget.attrs.update(
            {"data-renuncia-testigo-2": "true"}
        )

    def clean(self):
        cleaned_data = super().clean()

        fecha_renuncia = cleaned_data.get("fecha_renuncia")
        fecha_baja = cleaned_data.get("fecha_baja")
        testigo_1 = cleaned_data.get("testigo_1_trabajador")
        testigo_2 = cleaned_data.get("testigo_2_trabajador")

        if fecha_renuncia and fecha_baja:
            if fecha_baja < fecha_renuncia:
                self.add_error(
                    "fecha_baja",
                    "La fecha efectiva de baja no puede ser menor que la fecha de renuncia.",
                )

        if testigo_1 and testigo_2 and testigo_1 == testigo_2:
            self.add_error(
                "testigo_2_trabajador",
                "El testigo 2 no puede ser el mismo que el testigo 1.",
            )

        return cleaned_data

    def save(self, commit=True):
        renuncia = super().save(commit=False)

        testigo_1 = self.cleaned_data.get("testigo_1_trabajador")
        testigo_2 = self.cleaned_data.get("testigo_2_trabajador")

        if testigo_1:
            renuncia.testigo_1 = testigo_1.nombre_completo

        if testigo_2:
            renuncia.testigo_2 = testigo_2.nombre_completo

        if self.trabajador:
            renuncia.trabajador = self.trabajador

        if commit:
            renuncia.save()

        return renuncia


class SeguimientoIntencionRenunciaForm(forms.ModelForm):
    class Meta:
        model = IntencionRenuncia
        fields = ["estado", "observaciones_rh"]
        widgets = {
            "estado": forms.Select(attrs={"class": "form-select"}),
            "observaciones_rh": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": "Describe el contacto realizado o el motivo para descartar.",
                }
            ),
        }
        labels = {
            "estado": "Resultado del seguimiento",
            "observaciones_rh": "Observaciones de Recursos Humanos",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["estado"].choices = [
            (IntencionRenuncia.EstadoIntencion.CONTACTADO, "Contactado"),
            (
                IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
                "Dar luz verde para recepción por RH",
            ),
            (IntencionRenuncia.EstadoIntencion.DESCARTADO, "Descartado"),
        ]

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("estado") == IntencionRenuncia.EstadoIntencion.DESCARTADO
            and not (cleaned_data.get("observaciones_rh") or "").strip()
        ):
            self.add_error(
                "observaciones_rh",
                "Indica el motivo por el que se descarta la intención.",
            )
        return cleaned_data


class RenunciaVoluntariaFirmadaForm(forms.ModelForm):
    class Meta:
        model = RenunciaVoluntaria
        fields = [
            "documento_firmado",
            "fecha_firma",
            "observaciones_rh",
        ]

        widgets = {
            "fecha_firma": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "documento_firmado": forms.FileInput(
                attrs={"accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png"}
            ),
            "observaciones_rh": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Observaciones internas de RH, si aplica.",
                }
            ),
        }

        labels = {
            "documento_firmado": "Renuncia firmada",
            "fecha_firma": "Fecha de firma",
            "observaciones_rh": "Observaciones RH",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_firma:
            self.fields["fecha_firma"].initial = self.instance.fecha_firma.strftime(
                "%Y-%m-%d"
            )

        self.fields["observaciones_rh"].required = False

        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})

    def clean_documento_firmado(self):
        return validar_documento_laboral(self.cleaned_data.get("documento_firmado"))

    def clean(self):
        cleaned_data = super().clean()
        fecha_firma = cleaned_data.get("fecha_firma")
        if fecha_firma and fecha_firma > timezone.localdate():
            self.add_error("fecha_firma", "La fecha de firma no puede ser futura.")
        if (
            fecha_firma
            and self.instance.fecha_renuncia
            and fecha_firma < self.instance.fecha_renuncia
        ):
            self.add_error(
                "fecha_firma",
                "La fecha de firma no puede ser anterior a la fecha de renuncia.",
            )
        return cleaned_data


class SolicitudVacacionesForm(forms.ModelForm):
    class Meta:
        model = SolicitudVacaciones
        fields = [
            "trabajador",
            "fecha_solicitud",
            "fecha_inicio",
            "fecha_fin",
            "fecha_reintegro",
            "dias_solicitados",
            "motivo",
            "estado",
            "autorizado_por",
            "fecha_autorizacion",
            "observacion_direccion",
            "observaciones_rh",
            "activo",
        ]

        widgets = {
            "fecha_solicitud": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_fin": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_reintegro": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_autorizacion": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "motivo": forms.Textarea(attrs={"rows": 3}),
            "observacion_direccion": forms.Textarea(attrs={"rows": 3}),
            "observaciones_rh": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        trabajador = kwargs.pop("trabajador", None)
        super().__init__(*args, **kwargs)

        if trabajador:
            self.fields["trabajador"].initial = trabajador
            self.fields["trabajador"].disabled = True

        campos_fecha = [
            "fecha_solicitud",
            "fecha_inicio",
            "fecha_fin",
            "fecha_reintegro",
            "fecha_autorizacion",
        ]

        if self.instance and self.instance.pk:
            for campo in campos_fecha:
                valor = getattr(self.instance, campo, None)
                if valor:
                    self.fields[campo].initial = valor.strftime("%Y-%m-%d")

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get("fecha_inicio")
        fecha_fin = cleaned_data.get("fecha_fin")
        fecha_reintegro = cleaned_data.get("fecha_reintegro")
        estado = cleaned_data.get("estado")
        autorizado_por = cleaned_data.get("autorizado_por")
        fecha_autorizacion = cleaned_data.get("fecha_autorizacion")

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error(
                "fecha_fin", "La fecha final no puede ser menor que la fecha inicial."
            )

        if fecha_fin and fecha_reintegro and fecha_reintegro <= fecha_fin:
            self.add_error(
                "fecha_reintegro",
                "La fecha de reintegro debe ser posterior al último día solicitado.",
            )

        if estado in [
            SolicitudVacaciones.EstadoSolicitud.APROBADA,
            SolicitudVacaciones.EstadoSolicitud.RECHAZADA,
        ]:
            if not autorizado_por:
                self.add_error(
                    "autorizado_por",
                    "Debes indicar quién autorizó o rechazó la solicitud.",
                )

            if not fecha_autorizacion:
                self.add_error(
                    "fecha_autorizacion",
                    "Debes indicar la fecha de autorización o rechazo.",
                )

        return cleaned_data


class ConstanciaLaboralForm(forms.ModelForm):
    class Meta:
        model = ConstanciaLaboral
        fields = [
            "trabajador",
            "fecha_emision",
            "destinatario",
            "motivo",
            "estado",
            "observaciones",
            "activo",
        ]

        widgets = {
            "fecha_emision": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "motivo": forms.Textarea(attrs={"rows": 3}),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        trabajador = kwargs.pop("trabajador", None)
        super().__init__(*args, **kwargs)

        if trabajador:
            self.fields["trabajador"].initial = trabajador
            self.fields["trabajador"].disabled = True

        if self.instance and self.instance.pk and self.instance.fecha_emision:
            self.fields["fecha_emision"].initial = self.instance.fecha_emision.strftime(
                "%Y-%m-%d"
            )

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})


class ConstanciaLaboralFirmadaForm(forms.ModelForm):
    class Meta:
        model = ConstanciaLaboral
        fields = [
            "documento_firmado",
            "fecha_entrega",
        ]

        widgets = {
            "fecha_entrega": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk and self.instance.fecha_entrega:
            self.fields["fecha_entrega"].initial = self.instance.fecha_entrega.strftime(
                "%Y-%m-%d"
            )

        for field_name, field in self.fields.items():
            field.widget.attrs.update({"class": "form-control"})


class IncapacidadTrabajadorForm(forms.ModelForm):
    class Meta:
        model = IncapacidadTrabajador
        fields = [
            "trabajador",
            "tipo",
            "fecha_inicio",
            "fecha_fin",
            "folio",
            "comprobante",
            "observaciones",
            "estado",
        ]

        labels = {
            "trabajador": "Trabajador",
            "tipo": "Tipo de incapacidad",
            "fecha_inicio": "Fecha de inicio",
            "fecha_fin": "Fecha de término",
            "folio": "Folio / número de incapacidad",
            "comprobante": "Comprobante IMSS",
            "observaciones": "Observaciones",
            "estado": "Estado",
        }

        widgets = {
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_fin": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observaciones": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["trabajador"].queryset = self.fields[
            "trabajador"
        ].queryset.order_by("nombre", "apellido_paterno", "apellido_materno")

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            elif isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            elif isinstance(field.widget, forms.FileInput):
                field.widget.attrs.update({"class": "form-control"})
            else:
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get("fecha_inicio")
        fecha_fin = cleaned_data.get("fecha_fin")

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            self.add_error(
                "fecha_fin",
                "La fecha de término no puede ser menor que la fecha de inicio.",
            )

        return cleaned_data


class ConfirmacionReincorporacionIncapacidadForm(forms.Form):
    resultado = forms.ChoiceField(
        label="Resultado de la verificación",
        choices=[
            (
                IncapacidadTrabajador.EstadoReincorporacion.REINCORPORADO,
                "Sí se reincorporó",
            ),
            (
                IncapacidadTrabajador.EstadoReincorporacion.NO_REINCORPORADO,
                "No se reincorporó",
            ),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    fecha_reincorporacion = forms.DateField(
        label="Fecha verificada",
        widget=forms.DateInput(
            attrs={"class": "form-control", "type": "date"},
            format="%Y-%m-%d",
        ),
    )
    observaciones = forms.CharField(
        label="Observaciones de RH",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Indica cómo se verificó o qué seguimiento corresponde.",
            }
        ),
    )

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("resultado")
            == IncapacidadTrabajador.EstadoReincorporacion.NO_REINCORPORADO
            and not (cleaned_data.get("observaciones") or "").strip()
        ):
            self.add_error(
                "observaciones",
                "Describe el seguimiento requerido porque el trabajador no se reincorporó.",
            )
        return cleaned_data

        return cleaned_data


class HorarioLaboralForm(forms.ModelForm):
    class Meta:
        model = HorarioLaboral
        fields = [
            "nombre",
            "descripcion",
            "activo",
        ]

        labels = {
            "nombre": "Nombre del horario",
            "descripcion": "Descripción",
            "activo": "Activo",
        }

        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            else:
                field.widget.attrs.update({"class": "form-control"})


class DetalleHorarioLaboralForm(forms.ModelForm):
    class Meta:
        model = DetalleHorarioLaboral
        fields = [
            "dia_semana",
            "labora",
            "hora_entrada",
            "hora_salida",
        ]

        labels = {
            "dia_semana": "Día",
            "labora": "Labora",
            "hora_entrada": "Hora entrada",
            "hora_salida": "Hora salida",
        }

        widgets = {
            "hora_entrada": forms.TimeInput(attrs={"type": "time"}),
            "hora_salida": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.update({"class": "form-check-input"})
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.update({"class": "form-select"})
            else:
                field.widget.attrs.update({"class": "form-control"})


class ImportacionAsistenciaForm(forms.ModelForm):
    class Meta:
        model = ImportacionAsistencia
        fields = ["archivo"]

        widgets = {
            "archivo": forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".xlsx",
                }
            ),
        }

        labels = {
            "archivo": "Archivo Excel del biométrico",
        }

    def clean_archivo(self):
        return validar_excel_asistencia(self.cleaned_data.get('archivo'))


class DiaNoLaborableForm(forms.ModelForm):
    trabajadores = forms.ModelMultipleChoiceField(
        queryset=Trabajador.objects.none(),
        required=False,
        widget=forms.MultipleHiddenInput(),
        label="Trabajadores afectados",
    )

    class Meta:
        model = DiaNoLaborable
        fields = [
            "nombre",
            "tipo",
            "fecha_inicio",
            "fecha_fin",
            "empresa",
            "alcance",
            "trabajadores",
            "referencia",
            "observaciones",
            "activo",
        ]

        widgets = {
            "nombre": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ejemplo: Semana Santa 2026",
                }
            ),
            "tipo": forms.Select(attrs={"class": "form-select"}),
            "fecha_inicio": forms.DateInput(
                attrs={"class": "form-control", "type": "date"},
                format="%Y-%m-%d",
            ),
            "fecha_fin": forms.DateInput(
                attrs={"class": "form-control", "type": "date"},
                format="%Y-%m-%d",
            ),
            "empresa": forms.Select(attrs={"class": "form-select"}),
            "alcance": forms.Select(attrs={"class": "form-select"}),
            "referencia": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ejemplo: Memorándum RH-004-2026",
                }
            ),
            "observaciones": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Notas adicionales del día no laborable",
                }
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

        labels = {
            "nombre": "Nombre",
            "tipo": "Tipo",
            "fecha_inicio": "Fecha inicio",
            "fecha_fin": "Fecha fin",
            "empresa": "Empresa",
            "alcance": "Alcance",
            "referencia": "Referencia / memorándum",
            "observaciones": "Observaciones",
            "activo": "Activo",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["empresa"].required = False
        self.fields["empresa"].empty_label = "Todas las empresas"
        # Compatibilidad con formularios/solicitudes anteriores al campo de alcance.
        self.fields["alcance"].required = False
        seleccionados = self.instance.trabajadores.all() if self.instance.pk else Trabajador.objects.none()
        if self.is_bound and hasattr(self.data, "getlist"):
            ids_post = self.data.getlist("trabajadores")
        elif self.is_bound:
            valor = self.data.get("trabajadores", [])
            ids_post = valor if isinstance(valor, (list, tuple)) else [valor]
        else:
            ids_post = []
        self.fields["trabajadores"].queryset = Trabajador.objects.filter(
            Q(activo=True) | Q(pk__in=seleccionados.values("pk")) | Q(pk__in=ids_post)
        ).distinct()

    def clean(self):
        cleaned_data = super().clean()

        fecha_inicio = cleaned_data.get("fecha_inicio")
        fecha_fin = cleaned_data.get("fecha_fin")
        alcance = cleaned_data.get("alcance") or DiaNoLaborable.Alcance.GLOBAL
        cleaned_data["alcance"] = alcance
        trabajadores = cleaned_data.get("trabajadores")
        empresa = cleaned_data.get("empresa")

        if fecha_inicio and fecha_fin and fecha_fin < fecha_inicio:
            raise forms.ValidationError(
                "La fecha fin no puede ser menor que la fecha inicio."
            )

        if alcance == DiaNoLaborable.Alcance.TRABAJADORES:
            if not trabajadores:
                self.add_error(
                    "trabajadores",
                    "Selecciona al menos un trabajador para este alcance.",
                )
            elif empresa and trabajadores.exclude(empresa=empresa).exists():
                self.add_error(
                    "trabajadores",
                    "Todos los trabajadores deben pertenecer a la empresa seleccionada.",
                )

        return cleaned_data


class BajaTrabajadorForm(forms.ModelForm):
    class Meta:
        model = BajaTrabajador
        fields = [
            "trabajador",
            "tipo_baja",
            "fecha_baja",
            "motivo",
            "documento_baja",
            "observaciones",
        ]
        widgets = {
            "trabajador": forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
            "tipo_baja": forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),
            "fecha_baja": forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                },
                format="%Y-%m-%d",
            ),
            "motivo": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": "Describe el motivo de la baja laboral.",
                }
            ),
            "documento_baja": forms.FileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png",
                }
            ),
            "observaciones": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Observaciones internas de Recursos Humanos.",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["trabajador"].queryset = (
            Trabajador.objects.filter(activo=True)
            .select_related("area", "puesto")
            .order_by("nombre", "apellido_paterno", "apellido_materno")
        )

        self.fields["trabajador"].empty_label = "Selecciona un trabajador"
        self.fields["tipo_baja"].empty_label = "Selecciona el tipo de baja"

        for field in self.fields.values():
            field.required = True

        self.fields["documento_baja"].required = False
        self.fields["observaciones"].required = False

    def clean_documento_baja(self):
        archivo = self.cleaned_data.get("documento_baja")
        if not archivo:
            return archivo
        return validar_documento_laboral(archivo)

    def clean(self):
        cleaned_data = super().clean()
        trabajador = cleaned_data.get("trabajador")
        fecha_baja = cleaned_data.get("fecha_baja")
        if trabajador and fecha_baja and trabajador.fecha_ingreso:
            if fecha_baja < trabajador.fecha_ingreso:
                self.add_error(
                    "fecha_baja",
                    "La fecha de baja no puede ser anterior a la fecha de ingreso.",
                )
        return cleaned_data


class CancelacionBajaForm(forms.Form):
    alcance = forms.ChoiceField(
        label="Alcance de la cancelación",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    motivo = forms.CharField(
        label="Motivo de la cancelación",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Explica por qué se cancela este proceso.",
            }
        ),
    )

    def __init__(
        self,
        *args,
        puede_corregir=False,
        puede_cancelar_proceso=False,
        tiene_renuncia=False,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        opciones = []
        if puede_corregir:
            opciones.append(BajaTrabajador.AlcanceCancelacion.CORRECCION_ADMINISTRATIVA)
        if puede_cancelar_proceso and tiene_renuncia:
            opciones.append(BajaTrabajador.AlcanceCancelacion.DESISTIMIENTO_RENUNCIA)
        self.fields["alcance"].choices = [
            (opcion.value, opcion.label) for opcion in opciones
        ]


class DocumentoExpedienteTipoForm(forms.ModelForm):
    class Meta:
        model = DocumentoTrabajador
        fields = [
            "nombre",
            "archivo",
            "fecha_documento",
            "fecha_vencimiento",
            "observaciones",
        ]

        widgets = {
            "nombre": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Nombre del documento",
                }
            ),
            "archivo": forms.FileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".pdf,.doc,.docx,.jpg,.jpeg,.png",
                }
            ),
            "fecha_documento": forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                },
                format="%Y-%m-%d",
            ),
            "fecha_vencimiento": forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                },
                format="%Y-%m-%d",
            ),
            "observaciones": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 2,
                    "placeholder": "Observaciones del documento",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        self.tipo_documento = kwargs.pop(
            "tipo_documento",
            None,
        )
        self.trabajador = kwargs.pop(
            "trabajador",
            None,
        )

        super().__init__(*args, **kwargs)

        self.fields["archivo"].required = True
        self.fields["nombre"].required = False
        self.fields["fecha_documento"].required = False
        self.fields["fecha_vencimiento"].required = False
        self.fields["observaciones"].required = False

        if self.tipo_documento and not self.initial.get("nombre"):
            self.fields["nombre"].widget.attrs[
                "placeholder"
            ] = f"Nombre para {self.tipo_documento}"

    def clean(self):
        cleaned_data = super().clean()

        fecha_documento = cleaned_data.get("fecha_documento")
        fecha_vencimiento = cleaned_data.get("fecha_vencimiento")

        tipos_con_vencimiento = {
            DocumentoTrabajador.TipoDocumento.INE,
            DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
        }

        tipos_con_fecha_documento = {
            DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
            DocumentoTrabajador.TipoDocumento.EXAMEN_MEDICO,
        }

        if self.tipo_documento in tipos_con_vencimiento and not fecha_vencimiento:
            self.add_error(
                "fecha_vencimiento",
                "Indica la fecha de vencimiento del documento.",
            )

        if self.tipo_documento in tipos_con_fecha_documento and not fecha_documento:
            self.add_error(
                "fecha_documento",
                "Indica la fecha del documento.",
            )

        return cleaned_data

    def clean_archivo(self):
        return validar_archivo_expediente(self.cleaned_data.get("archivo"))
