from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone
from apps.direccion.models import Empresa
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import DependenciaLicitacion, ExpedienteLicitacion
from .campos_tipo import CampoTipo, TIPOS_PROCEDIMIENTO
from .services.empresas import empresas_disponibles, empresa_predeterminada


class ExpedienteForm(forms.Form):
    empresa = forms.ModelChoiceField(queryset=Empresa.objects.none(), empty_label="Seleccione empresa")
    dependencia = forms.ModelChoiceField(queryset=DependenciaLicitacion.objects.none(), empty_label="Seleccione dependencia")
    origen = forms.ChoiceField(choices=[("", "Seleccione origen"), ("CONVOCATORIA_PUBLICA", "Convocatoria pública"), ("INVITACION_DIRECTA", "Invitación directa")])
    numero_procedimiento = forms.CharField(label="Número oficial del procedimiento", max_length=160, required=False)
    objeto = forms.CharField(label="Objeto de la licitación", widget=forms.Textarea(attrs={"rows": 3}))
    tipo_procedimiento = CampoTipo(TIPOS_PROCEDIMIENTO, label="Tipo de procedimiento")
    url_convocatoria = forms.URLField(label="Enlace de la convocatoria", max_length=1000, required=False, assume_scheme="https")
    fecha_publicacion = forms.DateField(label="Fecha de publicación", required=False, widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    fecha_limite = forms.DateTimeField(label="Fecha y hora límite", required=False, widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}))
    responsable = forms.ModelChoiceField(queryset=get_user_model().objects.none(), required=False, empty_label="Sin asignar")
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
    version = forms.IntegerField(min_value=1, required=False, widget=forms.HiddenInput)

    def __init__(self, *args, usuario, expediente=None, **kwargs):
        self.expediente = expediente
        super().__init__(*args, **kwargs)
        self.fields["empresa"].queryset = empresas_disponibles(usuario=usuario)
        self.fields["dependencia"].queryset = DependenciaLicitacion.objects.filter(activa=True)
        activos = get_user_model().objects.filter(is_active=True).order_by("first_name", "last_name", "username")
        ids = [u.pk for u in activos if usuario_tiene_permiso(u, "LICITACIONES", "ver")]
        self.fields["responsable"].queryset = activos.filter(pk__in=ids)
        self.fields["responsable"].label_from_instance = lambda u: u.get_full_name() or u.get_username()
        self.fields["responsable"].label = "Responsable del expediente"
        if expediente is None:
            predeterminada = empresa_predeterminada(usuario=usuario)
            if predeterminada:
                self.initial.setdefault("empresa", predeterminada.pk)
            self.fields.pop("version")
        else:
            self.fields.pop("empresa")
            self.fields["version"].required = True
            for nombre in self.fields:
                valor = getattr(expediente, nombre)
                if nombre in ("dependencia", "responsable"):
                    valor = getattr(expediente, nombre + "_id")
                self.initial.setdefault(nombre, valor)
        for campo in self.fields.values():
            if not campo.widget.is_hidden:
                campo.widget.attrs["class"] = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"

    def clean(self):
        datos = super().clean()
        publicacion, limite = datos.get("fecha_publicacion"), datos.get("fecha_limite")
        if publicacion and limite:
            local = timezone.localtime(limite) if timezone.is_aware(limite) else limite
            if local.date() < publicacion:
                self.add_error("fecha_limite", "La fecha límite no puede preceder a la publicación.")
        return datos
