from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.navigation import build_navigation_context
from apps.sistema.decorators import permiso_modulo_required

from .forms import ConfiguracionFiscalEmisorForm, EmisorFiscalForm
from .models import ConfiguracionFiscalEmisor, EmisorFiscal
from .permissions import ACCION_VER, MODULO_FINANZAS
from .services.emisores import (
    activar_configuracion, crear_configuracion, desactivar_emisor,
    editar_configuracion, guardar_emisor, puede_administrar_configuracion,
    puede_administrar_emisores,
)


def _contexto(request, title, *, section="emisores", parent_label="", parent_url=""):
    return build_navigation_context(
        module="finanzas", section=section, title=title,
        canonical_url=request.get_full_path(), tab_id="finanzas-emisores",
        module_label="Área Contable", module_url=reverse("finanzas:index"),
        section_label="Emisores fiscales", section_url=reverse("finanzas:emisores"),
        parent_label=parent_label, parent_url=parent_url,
    )


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def index(request):
    """Muestra el punto de entrada de Finanzas sin consultar datos fiscales."""
    url_indice = reverse("finanzas:index")
    navigation_context = build_navigation_context(
        module="finanzas",
        section="dashboard",
        title="Finanzas",
        canonical_url=request.get_full_path(),
        tab_id="finanzas-dashboard",
        module_label="Área Contable",
        module_url=url_indice,
    )
    return render(
        request,
        "finanzas/index.html",
        {"navigation_context": navigation_context},
    )


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def emisores(request):
    items = EmisorFiscal.objects.select_related("empresa").prefetch_related("configuraciones")
    return render(request, "finanzas/emisores/lista.html", {
        "emisores": items,
        "puede_administrar": puede_administrar_emisores(request.user),
        "navigation_context": _contexto(request, "Emisores fiscales"),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def emisor_detalle(request, pk):
    emisor = get_object_or_404(
        EmisorFiscal.objects.select_related("empresa").prefetch_related("configuraciones__historial"), pk=pk,
    )
    return render(request, "finanzas/emisores/detalle.html", {
        "emisor": emisor,
        "puede_administrar_emisor": puede_administrar_emisores(request.user),
        "puede_administrar_configuracion": puede_administrar_configuracion(request.user),
        "navigation_context": _contexto(request, emisor.alias),
    })


def _procesar_emisor(request, instancia=None):
    if not puede_administrar_emisores(request.user):
        raise PermissionDenied
    form = EmisorFiscalForm(request.POST or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        try:
            emisor = guardar_emisor(actor=request.user, instancia=instancia, datos=form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "El emisor fiscal se guardó correctamente.")
            return redirect("finanzas:emisor_detalle", pk=emisor.pk)
    titulo = "Editar emisor fiscal" if instancia else "Registrar emisor fiscal"
    return render(request, "finanzas/emisores/formulario.html", {
        "form": form, "titulo": titulo, "emisor": instancia,
        "navigation_context": _contexto(request, titulo),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def emisor_nuevo(request):
    return _procesar_emisor(request)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def emisor_editar(request, pk):
    return _procesar_emisor(request, get_object_or_404(EmisorFiscal, pk=pk))


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def emisor_desactivar(request, pk):
    desactivar_emisor(actor=request.user, emisor_id=pk)
    messages.success(request, "El emisor quedó desactivado sin eliminar su historial.")
    return redirect("finanzas:emisor_detalle", pk=pk)


def _procesar_configuracion(request, emisor, instancia=None):
    if not puede_administrar_configuracion(request.user):
        raise PermissionDenied
    form = ConfiguracionFiscalEmisorForm(request.POST or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        try:
            if instancia:
                config = editar_configuracion(actor=request.user, configuracion_id=instancia.pk,
                                               datos=form.cleaned_data)
            else:
                config = crear_configuracion(actor=request.user, emisor_id=emisor.pk,
                                              datos=form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"La configuración v{config.version} se guardó como borrador.")
            return redirect("finanzas:emisor_detalle", pk=emisor.pk)
    titulo = "Editar configuración fiscal" if instancia else "Nueva versión de configuración"
    return render(request, "finanzas/emisores/formulario.html", {
        "form": form, "titulo": titulo, "emisor": emisor,
        "navigation_context": _contexto(request, titulo, parent_label=emisor.alias,
                                         parent_url=reverse("finanzas:emisor_detalle", args=(emisor.pk,))),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def configuracion_nueva(request, emisor_pk):
    return _procesar_configuracion(request, get_object_or_404(EmisorFiscal, pk=emisor_pk))


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def configuracion_editar(request, pk):
    config = get_object_or_404(ConfiguracionFiscalEmisor.objects.select_related("emisor"), pk=pk)
    return _procesar_configuracion(request, config.emisor, config)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def configuracion_activar(request, pk):
    config_base = get_object_or_404(ConfiguracionFiscalEmisor, pk=pk)
    try:
        config = activar_configuracion(actor=request.user, configuracion_id=pk)
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
        return redirect("finanzas:emisor_detalle", pk=config_base.emisor_id)
    messages.success(request, f"La configuración v{config.version} quedó vigente.")
    return redirect("finanzas:emisor_detalle", pk=config.emisor_id)
