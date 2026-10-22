from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe
from apps.core.respuestas_archivos import respuesta_archivo_privado
from apps.sistema.decorators import permiso_modulo_required
from .models import PermisoLaboral, Trabajador
from .validators import validar_documento_laboral
from .services.permisos_laborales_service import registrar_permiso, cambiar_estado_permiso


class PermisoLaboralForm(forms.ModelForm):
    class Meta:
        model = PermisoLaboral
        fields = ["trabajador", "fecha_inicio", "fecha_fin", "motivo", "observaciones", "evidencia"]
        widgets = {
            "fecha_inicio": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "fecha_fin": forms.DateInput(
                attrs={"type": "date"}, format="%Y-%m-%d"
            ),
            "motivo": forms.Textarea(attrs={"rows": 3}),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trabajador"].queryset = Trabajador.objects.filter(activo=True).exclude(
            estado_laboral__in=["BAJA", "FINIQUITADO"])
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def clean_evidencia(self):
        evidencia = self.cleaned_data.get("evidencia")
        if evidencia:
            validar_documento_laboral(evidencia)
        return evidencia


@login_required
@permiso_modulo_required("RRHH", "ver")
def index(request):
    permisos = PermisoLaboral.objects.select_related("trabajador", "registrado_por")
    if request.GET.get("trabajador", "").isdigit():
        permisos = permisos.filter(trabajador_id=request.GET["trabajador"])
    return render(request, "recursos_humanos/permisos/index.html", {"permisos": permisos})


@login_required
@permiso_modulo_required("RRHH", "crear")
def crear(request):
    form = PermisoLaboralForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            permiso = registrar_permiso(form.save(commit=False), request.user)
        except ValidationError as error:
            form.add_error(None, "; ".join(error.messages))
        else:
            return redirect("recursos_humanos:permiso_laboral_detail", pk=permiso.pk)
    return render(request, "recursos_humanos/permisos/form.html", {"form": form})


@login_required
@permiso_modulo_required("RRHH", "ver")
def detalle(request, pk):
    permiso = get_object_or_404(PermisoLaboral.objects.select_related("trabajador", "registrado_por"), pk=pk)
    return render(request, "recursos_humanos/permisos/detail.html", {"permiso": permiso})


@login_required
@permiso_modulo_required("RRHH", "autorizar")
@require_POST
def resolver(request, pk):
    get_object_or_404(PermisoLaboral, pk=pk)
    try:
        cambiar_estado_permiso(pk, request.user, request.POST.get("estado"), request.POST.get("observaciones", ""))
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))
    else:
        messages.success(request, "Estado del permiso actualizado y registrado en el historial.")
    return redirect("recursos_humanos:permiso_laboral_detail", pk=pk)


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def evidencia(request, pk):
    permiso = get_object_or_404(PermisoLaboral, pk=pk)
    if not permiso.evidencia:
        raise Http404
    return respuesta_archivo_privado(
        permiso.evidencia.open("rb"),
        nombre=permiso.evidencia.name,
    )
