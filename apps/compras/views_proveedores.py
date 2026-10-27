from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo, registrar_politica_evento

from .forms import ProveedorForm
from .models import Proveedor


registrar_politica_evento("PROVEEDOR_COMPRAS_CREADO", referencias=("proveedor_id",), metadatos=("activo",))
registrar_politica_evento("PROVEEDOR_COMPRAS_ACTUALIZADO", referencias=("proveedor_id",), metadatos=("activo",))


def _auditar(proveedor, usuario, accion):
    registrar_evento_operativo(
        modulo="COMPRAS", accion=accion, resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se actualizó el catálogo institucional de proveedores.",
        entidad_tipo="compras.Proveedor", entidad_id=proveedor.pk,
        entidad_etiqueta=proveedor.nombre, actor=usuario,
        referencias={"proveedor_id": proveedor.pk}, metadatos={"activo": proveedor.activo},
        origen=EventoOperativo.Origen.WEB,
    )


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def proveedores(request):
    q = (request.GET.get("q") or "").strip()
    consulta = Proveedor.objects.all()
    if q:
        consulta = consulta.filter(Q(nombre__icontains=q) | Q(rfc__icontains=q) | Q(contacto__icontains=q))
    return render(request, "compras/proveedores/list.html", {"pagina": Paginator(consulta, 25).get_page(request.GET.get("page")), "q": q})


@login_required
@permiso_modulo_required("COMPRAS", "crear")
@require_http_methods(["GET", "POST"])
def proveedor_nuevo(request):
    form = ProveedorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        proveedor = form.save(commit=False)
        proveedor.creado_por = proveedor.actualizado_por = request.user
        proveedor.save()
        _auditar(proveedor, request.user, "PROVEEDOR_COMPRAS_CREADO")
        messages.success(request, "Proveedor registrado correctamente.")
        return redirect(f"{reverse('compras:proveedores')}?embed=1")
    return render(request, "compras/proveedores/form.html", {"form": form, "titulo": "Registrar proveedor"})


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_http_methods(["GET", "POST"])
def proveedor_editar(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    form = ProveedorForm(request.POST or None, instance=proveedor)
    if request.method == "POST" and form.is_valid():
        proveedor = form.save(commit=False)
        proveedor.actualizado_por = request.user
        proveedor.save()
        _auditar(proveedor, request.user, "PROVEEDOR_COMPRAS_ACTUALIZADO")
        messages.success(request, "Proveedor actualizado correctamente.")
        return redirect(f"{reverse('compras:proveedores')}?embed=1")
    return render(request, "compras/proveedores/form.html", {"form": form, "titulo": "Editar proveedor", "proveedor": proveedor})
