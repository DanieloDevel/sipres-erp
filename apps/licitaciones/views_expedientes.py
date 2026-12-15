from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .forms_expedientes import ExpedienteForm
from .models import ExpedienteLicitacion, DependenciaLicitacion
from .services.empresas import empresas_disponibles
from .services.expedientes import CAMPOS_EDITABLES, crear_expediente, editar_expediente
from .services.permisos import exigir_permiso
from .services.autorizaciones import solicitar_participacion
from .services.transferencia_economica import contexto


def puede(usuario, accion):
    return usuario_tiene_permiso(usuario, "LICITACIONES", accion)


def consulta():
    return ExpedienteLicitacion.objects.select_related("empresa", "dependencia", "responsable")


@login_required
@require_safe
def expedientes(request):
    exigir_permiso(request.user, "ver")
    registros = list(consulta())
    return render(request, "licitaciones/expedientes.html", {
        "expedientes": registros,
        "estados": ExpedienteLicitacion.Estado.choices,
        "empresas_filtro": sorted({(e.empresa_id, str(e.empresa)) for e in registros}, key=lambda x: x[1]),
        "puede_crear": puede(request.user, "crear"),
        "borradores": sum(e.estado == ExpedienteLicitacion.Estado.BORRADOR for e in registros),
        "pendientes": sum(e.estado == ExpedienteLicitacion.Estado.PENDIENTE_AUTORIZACION for e in registros),
    })


def agregar_errores(form, exc):
    if hasattr(exc, "error_dict"):
        for nombre, errores in exc.error_dict.items():
            for error in errores:
                form.add_error(nombre if nombre in form.fields else None, error)
    else:
        form.add_error(None, exc)


@login_required
@require_http_methods(["GET", "POST"])
def expediente_form(request, uuid=None):
    actor = exigir_permiso(request.user, "editar" if uuid else "crear")
    expediente = get_object_or_404(consulta(), uuid=uuid) if uuid else None
    if expediente and expediente.estado != expediente.Estado.BORRADOR:
        messages.error(request, "Solo pueden editarse expedientes en borrador.")
        return redirect("licitaciones:expediente_detalle", uuid=expediente.uuid)
    form = ExpedienteForm(request.POST if request.method == "POST" else None, usuario=actor, expediente=expediente)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        datos = {k: d[k] for k in CAMPOS_EDITABLES}
        responsable_id = d["responsable"].pk if d["responsable"] else None
        try:
            if expediente:
                resultado = editar_expediente(usuario=actor, expediente_id=expediente.pk,
                    version_esperada=d["version"], datos=datos, dependencia_id=d["dependencia"].pk,
                    responsable_id=responsable_id)
            else:
                resultado = crear_expediente(usuario=actor, empresa_id=d["empresa"].pk,
                    dependencia_id=d["dependencia"].pk, datos=datos, responsable_id=responsable_id)
        except ValidationError as exc:
            agregar_errores(form, exc)
        else:
            messages.success(request, f"Expediente {resultado.folio} guardado correctamente.")
            return redirect("licitaciones:expediente_detalle", uuid=resultado.uuid)
    return render(request, "licitaciones/expediente_form.html", {
        "form": form, "expediente": expediente,
        "sin_dependencias": not DependenciaLicitacion.objects.filter(activa=True).exists(),
        "sin_empresas": not empresas_disponibles(usuario=actor).exists(),
        "puede_crear_dependencia": puede(actor, "crear"),
    })


class SolicitudParticipacionForm(forms.Form):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    justificacion = forms.CharField(
        label="Justificación de participación", strip=True, max_length=5000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4,
                                     "placeholder": "Explique por qué conviene participar en este procedimiento."}),
    )


@login_required
@require_http_methods(["GET", "POST"])
def expediente_detalle(request, uuid):
    actor = exigir_permiso(request.user, "ver")
    expediente = get_object_or_404(consulta().select_related("creado_por", "actualizado_por"), uuid=uuid)
    formulario = SolicitudParticipacionForm(initial={"version": expediente.version})
    if request.method == "POST":
        actor = exigir_permiso(actor, "enviar")
        formulario = SolicitudParticipacionForm(request.POST)
        if formulario.is_valid():
            try:
                solicitar_participacion(
                    usuario=actor, expediente_id=expediente.pk,
                    version_esperada=formulario.cleaned_data["version"],
                    justificacion=formulario.cleaned_data["justificacion"],
                )
            except ValidationError as exc:
                agregar_errores(formulario, exc)
                expediente.refresh_from_db()
            else:
                messages.success(request, "Solicitud de participación registrada para Dirección.")
                return redirect("licitaciones:expediente_detalle", uuid=expediente.uuid)
    historial = list(expediente.autorizaciones.select_related("solicitado_por", "resuelto_por").order_by("-version"))
    return render(request, "licitaciones/expediente_detalle.html", {
        "e": expediente,
        "transferencia": contexto(expediente,actor) if expediente.estado==expediente.Estado.EN_PREPARACION else None,
        "puede_editar": expediente.estado == expediente.Estado.BORRADOR and puede(actor, "editar"),
        "puede_enviar": expediente.estado == expediente.Estado.BORRADOR and puede(actor, "enviar"),
        "form_solicitud": formulario,
        "error_solicitud": request.method == "POST" and bool(formulario.errors),
        "historial": historial,
        "ultima_solicitud": historial[0] if historial else None,
        "origen_nombre": {"CONVOCATORIA_PUBLICA": "Convocatoria pública", "INVITACION_DIRECTA": "Invitación directa"}.get(expediente.origen, expediente.origen),
    })
