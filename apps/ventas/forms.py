from decimal import Decimal

from django import forms

from .models import (
    Cliente,
    ContactoCliente,
    DireccionCliente,
    ClienteFiscal,
    ExpedienteServicio,
    ClaveSAT,
    UnidadSAT,
    ProductoCotizable,
    PrecioProductoCotizable,
    Cotizacion,
    CotizacionDetalle,
)
from apps.almacen.models import ProductoAlmacen

from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.recursos_humanos.models import Trabajador
from apps.ventas.services.responsables import (
    obtener_cotizadores_ventas,
    resolver_cotizador_por_nombre_detallado,
)

User = get_user_model()


def obtener_usuarios_responsables_ventas():
    return (
        User.objects.filter(
            is_active=True,
            trabajador_profile__isnull=False,
            trabajador_profile__activo=True,
        )
        .exclude(
            trabajador_profile__estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        )
        .filter(
            Q(trabajador_profile__area__nombre__icontains="ventas")
            | Q(trabajador_profile__puesto__nombre__icontains="ventas")
            | Q(trabajador_profile__puesto__nombre__icontains="cotizador")
            | Q(trabajador_profile__puesto__nombre__icontains="vendedor")
            | Q(trabajador_profile__puesto__nombre__icontains="comercial")
        )
        .distinct()
        .order_by(
            "trabajador_profile__apellido_paterno",
            "trabajador_profile__apellido_materno",
            "trabajador_profile__nombre",
        )
    )
    
class ClienteForm(forms.ModelForm):
    contacto_nombre = forms.CharField(
        required=False,
        label="Nombre del contacto principal",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    contacto_puesto = forms.CharField(
        required=False,
        label="Puesto del contacto",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    contacto_telefono = forms.CharField(
        required=False,
        label="Teléfono del contacto",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    contacto_correo = forms.EmailField(
        required=False,
        label="Correo del contacto",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    direccion_servicio = forms.CharField(
        required=False,
        label="Dirección del servicio",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    direccion_ciudad = forms.CharField(
        required=False,
        label="Ciudad",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    direccion_estado = forms.CharField(
        required=False,
        label="Estado",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    direccion_codigo_postal = forms.CharField(
        required=False,
        label="Código postal",
        widget=forms.TextInput(attrs={"class": "form-control", "maxlength": 10}),
    )

    def __init__(self, *args, **kwargs):
        # Se usa en las vistas de alta y edicion; fuera de ellas el valor
        # conservador es no permitir promociones manuales.
        usuario = kwargs.pop("usuario", None)
        requerir_datos_expediente = kwargs.pop("requerir_datos_expediente", False)
        super().__init__(*args, **kwargs)
        self._puede_asignar_frecuente = bool(
            usuario is not None
            and getattr(usuario, "is_authenticated", False)
            and getattr(usuario, "is_active", False)
            and getattr(usuario, "is_superuser", False)
        )
        ya_es_frecuente = bool(
            self.instance.pk
            and self.instance.tipo_cliente == Cliente.TipoCliente.FRECUENTE
        )
        if not self._puede_asignar_frecuente:
            # Una ficha ya FRECUENTE puede seguir editandose sin cambiar tipo.
            # Los demas usuarios no pueden crear ni promover clientes a FRECUENTE,
            # incluso enviando un POST alterado que omita el selector de pantalla.
            if not ya_es_frecuente:
                self.fields["tipo_cliente"].choices = [
                    (valor, etiqueta)
                    for valor, etiqueta in self.fields["tipo_cliente"].choices
                    if valor != Cliente.TipoCliente.FRECUENTE
                ]
            self.fields["tipo_cliente"].help_text = (
                "Cliente frecuente se asigna al completar tres expedientes "
                "tecnicamente concluidos y conciliados."
            )
        if requerir_datos_expediente:
            self.fields["contacto_nombre"].required = True
            self.fields["direccion_servicio"].required = True

    def clean_tipo_cliente(self):
        tipo = self.cleaned_data["tipo_cliente"]
        if tipo == Cliente.TipoCliente.FRECUENTE:
            ya_es_frecuente = bool(
                self.instance.pk
                and self.instance.tipo_cliente == Cliente.TipoCliente.FRECUENTE
            )
            if not self._puede_asignar_frecuente and not ya_es_frecuente:
                raise forms.ValidationError(
                    "La categoria frecuente se asigna automaticamente al "
                    "completar tres servicios; la reclasificacion manual "
                    "esta reservada al superusuario tecnico."
                )
        return tipo

    class Meta:
        model = Cliente
        fields = [
            "nombre_comercial",
            "tipo_cliente",
            "telefono",
            "correo",
            "observaciones",
            "activo",
        ]

        widgets = {
            "nombre_comercial": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ej. Desarrolladora Carpin",
                }
            ),
            "tipo_cliente": forms.Select(attrs={"class": "form-select"}),
            "telefono": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Teléfono del cliente"}
            ),
            "correo": forms.EmailInput(
                attrs={"class": "form-control", "placeholder": "correo@empresa.com"}
            ),
            "observaciones": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": "Notas internas del cliente",
                }
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

        labels = {
            "nombre_comercial": "Nombre comercial",
            "tipo_cliente": "Tipo de cliente",
            "telefono": "Teléfono",
            "correo": "Correo",
            "observaciones": "Observaciones",
            "activo": "Cliente activo",
        }


class ContactoClienteForm(forms.ModelForm):
    class Meta:
        model = ContactoCliente
        fields = [
            "nombre",
            "puesto",
            "telefono",
            "correo",
            "principal",
            "activo",
        ]

        widgets = {
            "nombre": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Nombre del contacto"}
            ),
            "puesto": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ej. Encargado, Compras, Administración",
                }
            ),
            "telefono": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Teléfono o WhatsApp"}
            ),
            "correo": forms.EmailInput(
                attrs={"class": "form-control", "placeholder": "correo@empresa.com"}
            ),
            "principal": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class DireccionClienteForm(forms.ModelForm):
    class Meta:
        model = DireccionCliente
        fields = [
            "tipo",
            "nombre_referencia",
            "direccion",
            "ciudad",
            "estado",
            "codigo_postal",
            "principal",
            "activo",
        ]

        widgets = {
            "tipo": forms.Select(attrs={"class": "form-select"}),
            "nombre_referencia": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ej. Matriz, Sucursal Xalapa, Planta 1",
                }
            ),
            "direccion": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Dirección completa",
                }
            ),
            "ciudad": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Ciudad"}
            ),
            "estado": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Estado"}
            ),
            "codigo_postal": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Código postal"}
            ),
            "principal": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ClienteFiscalForm(forms.ModelForm):
    class Meta:
        model = ClienteFiscal
        fields = [
            "rfc",
            "razon_social",
            "regimen_fiscal",
            "codigo_postal_fiscal",
            "domicilio_fiscal",
            "correo_facturacion",
            "constancia_situacion_fiscal",
            "activo",
        ]

        widgets = {
            "rfc": forms.TextInput(
                attrs={"class": "form-control text-uppercase", "placeholder": "RFC"}
            ),
            "razon_social": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Razón social"}
            ),
            "regimen_fiscal": forms.Select(attrs={"class": "form-select"}),
            "codigo_postal_fiscal": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Código postal fiscal"}
            ),
            "domicilio_fiscal": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Domicilio fiscal",
                }
            ),
            "correo_facturacion": forms.EmailInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "facturacion@empresa.com",
                }
            ),
            "constancia_situacion_fiscal": forms.ClearableFileInput(
                attrs={"class": "form-control"}
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ExpedienteServicioForm(forms.ModelForm):
    class Meta:
        model = ExpedienteServicio
        fields = [
            "cliente",
            "contacto",
            "direccion_servicio",
            "telefono_contacto",
            "correo_contacto",
            "origen_solicitud",
            "descripcion_solicitud",
            "documento_requerimientos",
            "requiere_site_survey",
            "site_survey_externo_id",
            "cotizador_responsable",
            "activo",
        ]

        widgets = {
            "cliente": forms.Select(attrs={"class": "form-select"}),
            "contacto": forms.Select(attrs={"class": "form-select"}),
            "direccion_servicio": forms.Select(attrs={"class": "form-select"}),
            "telefono_contacto": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Teléfono o WhatsApp de contacto",
                }
            ),
            "correo_contacto": forms.EmailInput(
                attrs={"class": "form-control", "placeholder": "correo@empresa.com"}
            ),
            "origen_solicitud": forms.Select(attrs={"class": "form-select"}),
            "descripcion_solicitud": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "Describe la solicitud del cliente, requerimientos o servicio solicitado",
                }
            ),
            "documento_requerimientos": forms.ClearableFileInput(
                attrs={"class": "form-control"}
            ),
            "requiere_site_survey": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "site_survey_externo_id": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "ID o folio del Site Survey Validado",
                }
            ),  
            "cotizador_responsable": forms.Select(attrs={"class": "form-select"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        usuario_actual = kwargs.pop("usuario_actual", None)
        site_survey = kwargs.pop("site_survey", None)

        super().__init__(*args, **kwargs)

        origenes_disponibles = [
            choice
            for choice in ExpedienteServicio.OrigenSolicitud.choices
            if choice[0] != ExpedienteServicio.OrigenSolicitud.VISITA
        ]
        if (
            self.instance
            and self.instance.pk
            and self.instance.origen_solicitud
            == ExpedienteServicio.OrigenSolicitud.VISITA
        ):
            origenes_disponibles.append(
                (
                    ExpedienteServicio.OrigenSolicitud.VISITA,
                    ExpedienteServicio.OrigenSolicitud.VISITA.label,
                )
            )
        self.fields["origen_solicitud"].choices = origenes_disponibles
        self.fields["origen_solicitud"].help_text = (
            "Si la solicitud se recibió presencialmente, indica quién acudió y a qué lugar."
        )

        self.fields["cliente"].queryset = Cliente.objects.filter(
            activo=True
        ).order_by("nombre_comercial")

        cliente_id = None

        if self.data.get("cliente"):
            cliente_id = self.data.get("cliente")
        elif self.initial.get("cliente"):
            cliente_inicial = self.initial.get("cliente")
            cliente_id = getattr(cliente_inicial, "pk", cliente_inicial)
        elif self.instance and self.instance.pk:
            cliente_id = self.instance.cliente_id

        if cliente_id:
            self.fields["contacto"].queryset = ContactoCliente.objects.filter(
                cliente_id=cliente_id,
                activo=True,
            ).order_by("-principal", "nombre")

            self.fields["direccion_servicio"].queryset = DireccionCliente.objects.filter(
                cliente_id=cliente_id,
                activo=True,
            ).order_by("-principal", "tipo", "nombre_referencia")
        else:
            self.fields["contacto"].queryset = ContactoCliente.objects.none()
            self.fields["direccion_servicio"].queryset = DireccionCliente.objects.none()

        cotizadores_ventas = obtener_cotizadores_ventas()

        if (
            self.instance
            and self.instance.pk
            and self.instance.cotizador_responsable_id
        ):
            responsable_actual = User.objects.filter(
                pk=self.instance.cotizador_responsable_id,
            )

            cotizadores_ventas = (
                cotizadores_ventas | responsable_actual
            ).distinct()

        self.fields["cotizador_responsable"].queryset = cotizadores_ventas

        if (
            site_survey
            and getattr(site_survey, "cotizador_asignado_id", None)
            and not self.is_bound
            and not getattr(self.instance, "cotizador_responsable_id", None)
        ):
            self.fields["cotizador_responsable"].initial = site_survey.cotizador_asignado_id
            self.fields["cotizador_responsable"].help_text = (
                "Responsable asignado formalmente desde la bandeja de Site Surveys."
            )
        elif (
            site_survey
            and getattr(site_survey, "cotizador_nombre", None)
            and not self.is_bound
            and not getattr(self.instance, "cotizador_responsable_id", None)
        ):
            resolucion = resolver_cotizador_por_nombre_detallado(
                site_survey.cotizador_nombre,
                cotizadores_ventas,
            )
            if resolucion.usuario:
                self.fields["cotizador_responsable"].initial = resolucion.usuario.pk
            elif resolucion.estado == "AMBIGUO":
                self.fields["cotizador_responsable"].help_text = (
                    "El nombre recibido en el Site Survey coincide con más de una cuenta; "
                    "selecciona manualmente al cotizador responsable."
                )
            elif resolucion.estado == "NO_ENCONTRADO":
                self.fields["cotizador_responsable"].help_text = (
                    "El cotizador indicado por el Site Survey no coincide exactamente con "
                    "una cuenta autorizada; selecciona el responsable manualmente."
                )
        
    def clean(self):
        cleaned_data = super().clean()

        cliente = cleaned_data.get("cliente")
        contacto = cleaned_data.get("contacto")
        direccion_servicio = cleaned_data.get("direccion_servicio")
        cotizador_responsable = cleaned_data.get("cotizador_responsable")

        if cliente:
            if not cliente.contactos.filter(activo=True).exists():
                self.add_error(
                    "cliente",
                    "El cliente necesita al menos un contacto activo antes de crear un expediente.",
                )
            if not cliente.direcciones.filter(
                activo=True,
                tipo=DireccionCliente.TipoDireccion.SERVICIO,
            ).exists():
                self.add_error(
                    "cliente",
                    "El cliente necesita al menos una dirección activa de servicio antes de crear un expediente.",
                )
            if not contacto:
                self.add_error("contacto", "Selecciona el contacto para este servicio.")
            if not direccion_servicio:
                self.add_error(
                    "direccion_servicio",
                    "Selecciona la dirección donde se realizará el servicio.",
                )

        if cliente and contacto and contacto.cliente_id != cliente.id:
            self.add_error(
                "contacto",
                "El contacto seleccionado no pertenece al cliente elegido.",
            )

        if cliente and direccion_servicio and direccion_servicio.cliente_id != cliente.id:
            self.add_error(
                "direccion_servicio",
                "La dirección seleccionada no pertenece al cliente elegido.",
            )

        if cotizador_responsable:
            responsable_valido = self.fields[
                "cotizador_responsable"
            ].queryset.filter(
                pk=cotizador_responsable.pk
            ).exists()

            if not responsable_valido:
                self.add_error(
                    "cotizador_responsable",
                    "El cotizador seleccionado no está autorizado para realizar cotizaciones.",
                )

        return cleaned_data


class ProductoCotizableForm(forms.ModelForm):
    class Meta:
        model = ProductoCotizable
        fields = [
            "codigo_interno",
            "nombre",
            "tipo",
            "unidad_cotizacion",
            "descripcion_cotizacion",
            "descripcion_interna",
            "clave_sat",
            "unidad_sat",
            "producto_almacen_relacionado",
            "marca",
            "modelo",
            "medida",
            "peso",
            "especificaciones",
            "imagen",
            "mostrar_imagen_cotizacion",
            "requiere_actualizacion_precio",
            "activo",
        ]

        widgets = {
            "codigo_interno": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Ej. MAT-CABLE-UTP-CAT6"}
            ),
            "nombre": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Ej. Cable UTP Cat6"}
            ),
            "tipo": forms.Select(attrs={"class": "form-select"}),
            "unidad_cotizacion": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "PZA, MTS, SERV, LOTE, ML",
                }
            ),
            "descripcion_cotizacion": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "Descripción formal que aparecerá en la cotización",
                }
            ),
            "descripcion_interna": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Notas internas para ventas o dirección",
                }
            ),
            "clave_sat": forms.Select(attrs={"class": "form-select"}),
            "unidad_sat": forms.Select(attrs={"class": "form-select"}),
            "producto_almacen_relacionado": forms.HiddenInput(
                attrs={"class": "producto-almacen-relacionado-input"}
            ),
            "marca": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Marca, si aplica"}
            ),
            "modelo": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Modelo, si aplica"}
            ),
            "medida": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Medida, tamaño o presentación",
                }
            ),
            "peso": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Peso, si aplica"}
            ),
            "especificaciones": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": "Características técnicas, color, capacidad, material, etc.",
                }
            ),
            "imagen": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "mostrar_imagen_cotizacion": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "requiere_actualizacion_precio": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

        labels = {
            "codigo_interno": "Código interno",
            "nombre": "Nombre",
            "tipo": "Tipo",
            "unidad_cotizacion": "Unidad de cotización",
            "descripcion_cotizacion": "Descripción para cotización",
            "descripcion_interna": "Descripción interna",
            "clave_sat": "Clave SAT",
            "unidad_sat": "Unidad SAT",
            'producto_almacen_relacionado': 'Producto relacionado en almacén',
            "marca": "Marca",
            "modelo": "Modelo",
            "medida": "Medida",
            "peso": "Peso",
            "especificaciones": "Especificaciones",
            "imagen": "Imagen del producto",
            "mostrar_imagen_cotizacion": "Mostrar imagen en cotización",
            "requiere_actualizacion_precio": "Requiere actualización de precio",
            "activo": "Activo",
        }
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

            self.fields['clave_sat'].queryset = ClaveSAT.objects.filter(
                activo=True
            ).order_by('clave')

            self.fields['unidad_sat'].queryset = UnidadSAT.objects.filter(
                activo=True
            ).order_by('clave')

            productos_almacen = (
                ProductoAlmacen.objects.filter(activo=True)
                .select_related('categoria', 'unidad', 'ubicacion_predeterminada')
                .order_by('nombre')
            )

            if (
                self.instance
                and self.instance.pk
                and self.instance.producto_almacen_relacionado_id
            ):
                producto_actual = ProductoAlmacen.objects.filter(
                    pk=self.instance.producto_almacen_relacionado_id
                )

                productos_almacen = (productos_almacen | producto_actual).distinct()

            self.fields['producto_almacen_relacionado'].queryset = productos_almacen

            self.fields['clave_sat'].empty_label = 'Selecciona una clave SAT'
            self.fields['unidad_sat'].empty_label = 'Selecciona una unidad SAT'


class PrecioProductoCotizableForm(forms.ModelForm):
    class Meta:
        model = PrecioProductoCotizable
        fields = [
            "costo",
            "precio_unitario",
            "moneda",
            "proveedor_referencia",
            "url_referencia",
            "fecha_vigencia",
            "vigente",
            "observaciones",
            "activo",
        ]

        widgets = {
            "costo": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
            "precio_unitario": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
            "moneda": forms.Select(attrs={"class": "form-select"}),
            "proveedor_referencia": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Proveedor, tienda o referencia",
                }
            ),
            "url_referencia": forms.URLInput(
                attrs={"class": "form-control", "placeholder": "https://..."}
            ),
            "fecha_vigencia": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            ),
            "vigente": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "observaciones": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Notas sobre este precio",
                }
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

        labels = {
            "costo": "Costo interno",
            "precio_unitario": "Precio unitario de venta",
            "moneda": "Moneda",
            "proveedor_referencia": "Proveedor / referencia",
            "url_referencia": "URL de referencia",
            "fecha_vigencia": "Fecha de vigencia",
            "vigente": "Precio vigente",
            "observaciones": "Observaciones",
            "activo": "Activo",
        }


class CotizacionForm(forms.ModelForm):
    class Meta:
        model = Cotizacion
        fields = [
            "membrete",
            "tipo_formato",
            "condicion_pago",
            "asunto",
            "fecha",
            "porcentaje_ganancia",
            "tiempo_entrega",
            "observaciones_internas",
        ]

        widgets = {
            "membrete": forms.Select(attrs={"class": "form-select"}),
            "tipo_formato": forms.Select(
                attrs={"class": "form-select"}
            ),
            "condicion_pago": forms.Select(
                attrs={"class": "form-select"}
            ),
            "asunto": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 2,
                    "placeholder": (
                        "Ej. Suministro e instalación de equipamiento "
                        "de telecomunicaciones"
                    ),
                }
            ),
            "fecha": forms.DateInput(
                attrs={
                    "class": "form-control",
                    "type": "date",
                }
            ),
            "porcentaje_ganancia": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0",
                }
            ),
            "tiempo_entrega": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ej. Programado",
                }
            ),
            "observaciones_internas": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 2,
                    "placeholder": "Notas internas para ventas o dirección",
                }
            ),
        }


class SiteSurveyJSONImportForm(forms.Form):
    expediente = forms.ModelChoiceField(
        label="Expediente existente (opcional)",
        required=False,
        queryset=ExpedienteServicio.objects.none(),
        empty_label="Importar sin vincular a un expediente",
        widget=forms.Select(
            attrs={
                "class": "form-select js-site-survey-expediente",
                "aria-describedby": "siteSurveyExpedienteAyuda",
            }
        ),
    )
    confirmar_vinculacion = forms.BooleanField(
        label="Confirmo que el Site Survey corresponde al expediente seleccionado.",
        required=False,
        widget=forms.CheckboxInput(
            attrs={"class": "form-check-input js-site-survey-confirmar"}
        ),
    )
    archivo = forms.FileField(
        label="Archivo JSON",
        allow_empty_file=True,
        widget=forms.ClearableFileInput(
            attrs={
                "class": "form-control",
                "accept": ".json,application/json",
                "aria-describedby": "siteSurveyArchivoAyuda",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        usuario_actual = kwargs.pop("usuario_actual", None)
        super().__init__(*args, **kwargs)
        from apps.ventas.services.flujo_expediente import ESTADOS_LEVANTAMIENTO
        from apps.ventas.services.bandeja_cotizador import es_jefatura_ventas

        self.fields["expediente"].queryset = (
            ExpedienteServicio.objects.select_related("cliente")
            .filter(
                activo=True,
                requiere_site_survey=True,
                estado__in=ESTADOS_LEVANTAMIENTO,
            )
            .order_by("-creado_en", "-pk")
        )
        if not es_jefatura_ventas(usuario_actual):
            if usuario_actual and usuario_actual.is_authenticated and usuario_actual.is_active:
                self.fields["expediente"].queryset = self.fields["expediente"].queryset.filter(
                    cotizador_responsable=usuario_actual
                )
            else:
                self.fields["expediente"].queryset = self.fields["expediente"].queryset.none()
        self.fields["expediente"].label_from_instance = self._etiqueta_expediente

    @staticmethod
    def _etiqueta_expediente(expediente):
        descripcion = " ".join((expediente.descripcion_solicitud or "").split())
        if len(descripcion) > 90:
            descripcion = f"{descripcion[:87]}…"
        return (
            f"{expediente.folio} · {expediente.cliente.nombre_comercial} · "
            f"{descripcion or 'Sin descripción'} · {expediente.get_estado_display()}"
        )

    def clean(self):
        cleaned_data = super().clean()
        expediente = cleaned_data.get("expediente")
        confirmado = cleaned_data.get("confirmar_vinculacion")
        if expediente and not confirmado:
            self.add_error(
                "confirmar_vinculacion",
                "Confirma expresamente la vinculación con el expediente seleccionado.",
            )
        if confirmado and not expediente:
            self.add_error(
                "expediente",
                "Selecciona el expediente que deseas vincular.",
            )
        return cleaned_data

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        if not archivo.name.lower().endswith(".json"):
            raise forms.ValidationError("Selecciona un archivo con extensión .json.")
        return archivo


class SiteSurveyAsignacionForm(forms.Form):
    cotizador = forms.ModelChoiceField(
        label="Cotizador responsable",
        queryset=User.objects.none(),
        widget=forms.Select(attrs={"class": "form-select js-site-survey-assignee"}),
    )
    comentario = forms.CharField(
        label="Comentario de asignación (opcional)",
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 4,
            "maxlength": 500,
            "placeholder": "Contexto comercial útil para el cotizador.",
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cotizador"].queryset = obtener_cotizadores_ventas()
        self.fields["cotizador"].label_from_instance = self._etiqueta_cotizador

    @staticmethod
    def _etiqueta_cotizador(usuario):
        return usuario.get_full_name() or usuario.username

class CotizacionDetalleManualForm(forms.ModelForm):
    guardar_en_catalogo = forms.BooleanField(
        required=False,
        label="Guardar en catálogo",
        help_text=(
            "Guarda este concepto como producto o servicio "
            "cotizable para reutilizarlo posteriormente."
        ),
        widget=forms.CheckboxInput(
            attrs={
                "class": "form-check-input",
            }
        ),
    )

    class Meta:
        model = CotizacionDetalle

        fields = [
            "tipo",
            "cantidad",
            "descripcion",
            "unidad",
            "clave_sat",
            "unidad_sat",
            "costo_unitario",
            "porcentaje_ganancia",
            "sin_costo_adicional",
            "mostrar_imagen",
        ]

        widgets = {
            "tipo": forms.Select(
                attrs={
                    "class": "form-select",
                }
            ),

            "cantidad": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0.01",
                }
            ),

            "descripcion": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": (
                        "Descripción del producto, material, "
                        "equipo o servicio"
                    ),
                }
            ),

            "unidad": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": (
                        "PZA, MTS, SERV, LOTE, ML"
                    ),
                }
            ),

            "clave_sat": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Clave SAT",
                }
            ),

            "unidad_sat": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Unidad SAT",
                }
            ),

            "costo_unitario": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0",
                }
            ),

            "porcentaje_ganancia": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01",
                    "min": "0",
                }
            ),

            "sin_costo_adicional": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),

            "mostrar_imagen": forms.CheckboxInput(
                attrs={
                    "class": "form-check-input",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.precio_servicio = None
        self._costo_interno_original = Decimal("0.00")
        if self.instance and self.instance.pk and self.instance.es_servicio:
            self._costo_interno_original = (
                self.instance.costo_unitario or Decimal("0.00")
            )
            self.fields["costo_unitario"].initial = self.instance.precio_unitario

    def clean_unidad(self):
        unidad = str(self.cleaned_data.get("unidad") or "").strip().upper()
        if not unidad or len(unidad) > 30:
            raise forms.ValidationError("La unidad debe tener de 1 a 30 caracteres.")
        return unidad

    def clean(self):
        cleaned = super().clean()
        tipo = cleaned.get("tipo")
        sin_costo = cleaned.get("sin_costo_adicional")
        if sin_costo and tipo not in {
            CotizacionDetalle.TipoConcepto.SERVICIO,
            CotizacionDetalle.TipoConcepto.MANO_OBRA,
        }:
            self.add_error(
                "sin_costo_adicional",
                "Solo los servicios pueden marcarse como sin costo adicional.",
            )
        if tipo in {
            CotizacionDetalle.TipoConcepto.SERVICIO,
            CotizacionDetalle.TipoConcepto.MANO_OBRA,
        }:
            # El formulario conserva un solo control base, igual que la hoja
            # de GDS. Para servicios ese valor es precio comercial, no costo.
            precio_servicio = cleaned.get("costo_unitario")
            if precio_servicio is not None:
                self.precio_servicio = precio_servicio
                cleaned["costo_unitario"] = self._costo_interno_original
            # El porcentaje no forma el precio de los servicios. Se conserva
            # en cero para que la interfaz y los reportes no sugieran recargo.
            cleaned["porcentaje_ganancia"] = Decimal("0.00")
            if sin_costo:
                self.precio_servicio = Decimal("0.00")
        return cleaned
