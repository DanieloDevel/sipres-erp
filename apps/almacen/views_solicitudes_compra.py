from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from apps.compras.forms import FiltroSolicitudesEnviadasForm
from apps.compras.services.consultas import (
    filtrar_solicitudes_reabastecimiento,
    solicitudes_reabastecimiento_queryset,
)
from apps.sistema.decorators import permiso_modulo_required


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def solicitudes_compra_enviadas(request):
    filtros = FiltroSolicitudesEnviadasForm(request.GET)
    consulta = solicitudes_reabastecimiento_queryset()
    if filtros.is_valid():
        consulta = filtrar_solicitudes_reabastecimiento(consulta, **filtros.cleaned_data)
    pagina = Paginator(consulta, 20).get_page(request.GET.get("page"))
    return render(request, "almacen/solicitudes_compra/list.html", {
        "pagina": pagina, "filtros": filtros,
    })


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def solicitud_compra_detalle(request, pk):
    solicitud = get_object_or_404(solicitudes_reabastecimiento_queryset(), pk=pk)
    return render(request, "almacen/solicitudes_compra/detail.html", {"solicitud": solicitud})


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def solicitud_compra_documento(request, pk):
    solicitud = get_object_or_404(solicitudes_reabastecimiento_queryset(), pk=pk)
    return render(request, "almacen/solicitudes_compra/documento.html", {"solicitud": solicitud})
