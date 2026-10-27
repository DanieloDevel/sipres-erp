import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.sistema.services.permisos_service import usuario_tiene_permiso

from .forms import (
    DecisionAutorizacionCompraForm, DelegacionAutorizacionCompraForm,
    SolicitarAutorizacionCompraForm,
)
from .models import DelegacionAutorizacionCompra, SolicitudAutorizacionCompra
from .services.autorizaciones import (
    decidir_autorizacion, delegar_autorizacion, enviar_autorizacion,
    revocar_delegacion, snapshot_vigente,
)


def _mensaje_error(error):
    return " ".join(getattr(error, "messages", None) or [str(error)])


def _puede_ver_autorizacion(usuario, autorizacion):
    return (
        usuario_tiene_permiso(usuario, "COMPRAS", "ver")
        or usuario_tiene_permiso(usuario, "DIRECCION", "autorizar")
        or autorizacion.delegaciones.filter(
            delegado=usuario, estado=DelegacionAutorizacionCompra.Estado.ACTIVA,
        ).exists()
    )


@login_required
@require_POST
def solicitar_autorizacion(request, comparativo_id):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "editar"):
        raise PermissionDenied
    form = SolicitarAutorizacionCompraForm(request.POST)
    if form.is_valid():
        try:
            autorizacion, creada = enviar_autorizacion(
                comparativo_id=comparativo_id, usuario=request.user,
                observaciones=form.cleaned_data["observaciones"],
                clave_idempotencia=form.cleaned_data["clave_idempotencia"],
            )
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            messages.success(request, f"{autorizacion.folio} fue enviada a Dirección." if creada else "La solicitud ya había sido enviada.")
    else:
        messages.error(request, "No fue posible enviar la autorización. Recarga e intenta nuevamente.")
    return redirect(f"{reverse('compras:comparativo', args=[comparativo_id])}?embed=1")


@login_required
@require_GET
def autorizacion_detalle_compras(request, pk):
    autorizacion = get_object_or_404(
        SolicitudAutorizacionCompra.objects.select_related(
            "comparativo__solicitud", "solicitada_por", "decidida_por",
        ).prefetch_related("evidencias__documento", "historial__actor", "delegaciones__delegado"),
        pk=pk,
    )
    if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
        raise PermissionDenied
    return render(request, "compras/autorizaciones/detail.html", {
        "autorizacion": autorizacion, "snapshot_vigente": snapshot_vigente(autorizacion),
    })


@login_required
def autorizaciones_direccion(request):
    es_direccion = usuario_tiene_permiso(request.user, "DIRECCION", "autorizar")
    consulta = SolicitudAutorizacionCompra.objects.select_related(
        "comparativo__solicitud", "solicitada_por", "decidida_por",
    ).prefetch_related("delegaciones__delegado")
    if not es_direccion:
        consulta = consulta.filter(
            delegaciones__delegado=request.user,
            delegaciones__estado=DelegacionAutorizacionCompra.Estado.ACTIVA,
        ).distinct()
        if not consulta.exists():
            raise PermissionDenied
    q = (request.GET.get("q") or "").strip()
    estado = (request.GET.get("estado") or "").strip()
    if q:
        consulta = consulta.filter(
            Q(folio__icontains=q) | Q(comparativo__solicitud__folio__icontains=q)
        )
    if estado in SolicitudAutorizacionCompra.Estado.values:
        consulta = consulta.filter(estado=estado)
    pagina = Paginator(consulta.order_by("-actualizado_en", "-pk"), 25).get_page(request.GET.get("page"))
    return render(request, "direccion/autorizaciones/compras/list.html", {
        "pagina": pagina, "q": q, "estado": estado,
        "estados": SolicitudAutorizacionCompra.Estado.choices,
        "es_direccion": es_direccion,
    })


@login_required
@require_http_methods(["GET"])
def autorizacion_direccion_detalle(request, pk):
    autorizacion = get_object_or_404(
        SolicitudAutorizacionCompra.objects.select_related(
            "comparativo__solicitud", "solicitada_por", "decidida_por",
        ).prefetch_related(
            "evidencias__documento", "historial__actor",
            "delegaciones__delegado", "delegaciones__delegante",
        ), pk=pk,
    )
    if not _puede_ver_autorizacion(request.user, autorizacion):
        raise PermissionDenied
    es_direccion = usuario_tiene_permiso(request.user, "DIRECCION", "autorizar")
    delegacion = autorizacion.delegaciones.filter(
        delegado=request.user, estado=DelegacionAutorizacionCompra.Estado.ACTIVA,
    ).first()
    puede_decidir = autorizacion.estado == SolicitudAutorizacionCompra.Estado.PENDIENTE and (
        es_direccion
        or bool(
            delegacion
            and delegacion.vigente
            and usuario_tiene_permiso(request.user, "COMPRAS", "autorizar")
        )
    )
    return render(request, "direccion/autorizaciones/compras/detail.html", {
        "autorizacion": autorizacion, "es_direccion": es_direccion,
        "puede_decidir": puede_decidir, "snapshot_vigente": snapshot_vigente(autorizacion),
        "decision_form": DecisionAutorizacionCompraForm(),
        "delegacion_form": DelegacionAutorizacionCompraForm() if es_direccion else None,
    })


@login_required
@require_POST
def decidir_autorizacion_view(request, pk):
    form = DecisionAutorizacionCompraForm(request.POST)
    if form.is_valid():
        try:
            decidir_autorizacion(autorizacion_id=pk, usuario=request.user, **form.cleaned_data)
        except PermissionDenied:
            raise
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            messages.success(request, "La decisión económica fue registrada.")
    else:
        messages.error(request, "Revisa la decisión y sus observaciones.")
    return redirect(f"{reverse('direccion:autorizacion_compra_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def delegar_autorizacion_view(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    form = DelegacionAutorizacionCompraForm(request.POST)
    if form.is_valid():
        try:
            delegar_autorizacion(autorizacion_id=pk, delegante=request.user, **form.cleaned_data)
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            messages.success(request, "La decisión fue delegada exclusivamente para esta operación.")
    else:
        messages.error(request, "Revisa los datos de la delegación.")
    return redirect(f"{reverse('direccion:autorizacion_compra_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def revocar_delegacion_view(request, pk, delegacion_id):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    try:
        revocar_delegacion(
            delegacion_id=delegacion_id, autorizacion_id=pk, usuario=request.user,
        )
    except ValidationError as error:
        messages.error(request, _mensaje_error(error))
    else:
        messages.success(request, "La delegación fue revocada.")
    return redirect(f"{reverse('direccion:autorizacion_compra_detalle', args=[pk])}?embed=1")
