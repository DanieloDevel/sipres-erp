from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.sistema.decorators import permiso_modulo_required

from .forms_entregas_internas import EntregaInternaDetalleFormSet, EntregaInternaForm
from .models import EntregaInternaAlmacen
from .services.entregas_internas import ErrorEntregaInterna, registrar_entrega_interna


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def entregas_internas_index(request):
    entregas = EntregaInternaAlmacen.objects.select_related(
        "trabajador__area", "almacenista",
    ).prefetch_related("detalles")
    q = request.GET.get("q", "").strip()
    if q:
        entregas = entregas.filter(
            Q(folio__icontains=q)
            | Q(trabajador__nombre__icontains=q)
            | Q(trabajador__apellido_paterno__icontains=q)
            | Q(detalles__producto_nombre__icontains=q)
        ).distinct()
    pagina = Paginator(entregas, 25).get_page(request.GET.get("page"))
    return render(request, "almacen/entregas_internas/index.html", {"pagina": pagina, "q": q})


@login_required
@permiso_modulo_required("ALMACEN", "entregar_material")
def entrega_interna_registrar(request):
    form = EntregaInternaForm(request.POST or None, request.FILES or None)
    formset = EntregaInternaDetalleFormSet(request.POST or None, prefix="partidas")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        try:
            entrega = registrar_entrega_interna(
                trabajador=form.cleaned_data["trabajador"],
                vale_autorizado=form.cleaned_data["vale_fisico_autorizado"],
                evidencia=form.cleaned_data["evidencia"],
                observaciones=form.cleaned_data["observaciones"],
                partidas=formset.cleaned_data, usuario=request.user,
            )
        except ErrorEntregaInterna as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Entrega interna registrada y existencias actualizadas.")
            return redirect(f"{reverse('almacen:entrega_interna_detalle', args=[entrega.pk])}?embed=1")
    return render(request, "almacen/entregas_internas/form.html", {"form": form, "formset": formset})


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def entrega_interna_detalle(request, pk):
    entrega = get_object_or_404(
        EntregaInternaAlmacen.objects.select_related(
            "trabajador__area", "trabajador__puesto", "almacenista",
        ).prefetch_related(
            "detalles__producto", "detalles__existencia_origen__ubicacion__almacen",
            "evidencias__cargada_por", "historial__usuario",
        ), pk=pk,
    )
    return render(request, "almacen/entregas_internas/detalle.html", {"entrega": entrega})
