from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.core.navigation import build_navigation_context
from apps.sistema.decorators import permiso_modulo_required

from .permissions import ACCION_VER, MODULO_FINANZAS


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
