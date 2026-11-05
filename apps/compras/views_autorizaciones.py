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
from apps.almacen.services.imagenes_productos import asignar_referencias_visuales

from .forms import (
    DecisionAdjudicacionCompraForm, DelegacionAdjudicacionCompraForm,
    DecisionAutorizacionCompraForm, DelegacionAutorizacionCompraForm,
    DecisionValidacionAlcanceForm, DevolverCandidatosCompraForm,
    SolicitarAutorizacionCompraForm,
    SolicitarValidacionAlcanceForm,
)
from .models import (
    AdjudicacionCompra, DecisionAlcancePartidaCompra, DelegacionAutorizacionCompra,
    PresentacionCandidatosCompra, SolicitudAutorizacionCompra,
    SolicitudCompra, ValidacionAlcanceCompra,
)
from .services.alcances import decidir_validacion_alcance, solicitar_validacion_alcance
from .services.candidatos import devolver_presentacion_candidatos
from .services.adjudicaciones import (
    autorizar_adjudicacion, delegar_adjudicacion, guardar_adjudicacion,
    puede_decidir_adjudicacion, rechazar_adjudicacion,
    revocar_delegacion_adjudicacion,
)
from .services.autorizaciones import (
    decidir_autorizacion, delegar_autorizacion, enviar_autorizacion,
    revocar_delegacion, snapshot_vigente,
)


def _mensaje_error(error):
    return " ".join(getattr(error, "messages", None) or [str(error)])


def _referencias_visuales_alcance(validacion):
    """Conserva la identidad exacta del producto al presentar el alcance.

    Reutiliza la resolución visual de Almacén, también para partidas de
    servicio cuyo producto viene de una validación o cotización original.
    No escribe datos ni cambia las cantidades de la validación.
    """
    partidas = list(validacion.solicitud.partidas.all())
    asignar_referencias_visuales(partidas)
    referencias_por_id = {partida.pk: partida.referencia_visual for partida in partidas}
    for decision in validacion.decisiones.all():
        decision.partida.referencia_visual = referencias_por_id.get(decision.partida_id)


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
def solicitar_validacion_alcance_view(request, solicitud_id):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "editar"):
        raise PermissionDenied
    solicitud = get_object_or_404(SolicitudCompra, pk=solicitud_id, activo=True)
    ultima = solicitud.validaciones_alcance.order_by("-version", "-pk").first()
    if ultima and ultima.estado == ValidacionAlcanceCompra.Estado.AUTORIZADA:
        messages.warning(
            request,
            "Este alcance ya está autorizado. No se envió una nueva validación. "
            "Una rectificación debe tramitarse expresamente como nueva versión.",
        )
        return redirect(f"{reverse('compras:solicitud_detalle', args=[solicitud_id])}?embed=1")
    form = SolicitarValidacionAlcanceForm(request.POST)
    if form.is_valid():
        try:
            validacion, creada = solicitar_validacion_alcance(
                solicitud_id=solicitud_id,
                usuario=request.user,
                **form.cleaned_data,
            )
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            mensaje = (
                f"{validacion.folio} fue enviada a Dirección."
                if creada else "La validación ya había sido enviada."
            )
            messages.success(request, mensaje)
    else:
        messages.error(request, "Revisa la justificación de la validación de alcance.")
    return redirect(f"{reverse('compras:solicitud_detalle', args=[solicitud_id])}?embed=1")


@login_required
@require_GET
def validacion_alcance_detalle_compras(request, pk):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
        raise PermissionDenied
    validacion = get_object_or_404(
        ValidacionAlcanceCompra.objects.select_related(
            "solicitud", "solicitada_por", "decidida_por",
        ).prefetch_related(
            "decisiones__partida", "historial__actor",
            "solicitud__partidas__producto",
            "solicitud__partidas__validacion_origen__producto_exacto",
            "solicitud__partidas__validacion_origen__producto_alternativo",
            "solicitud__partidas__validacion_origen__detalle_requisicion__cotizacion_detalle",
        ), pk=pk,
    )
    _referencias_visuales_alcance(validacion)
    return render(request, "compras/alcances/detail.html", {"validacion": validacion})


@login_required
@require_GET
def validaciones_alcance_direccion(request):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    consulta = ValidacionAlcanceCompra.objects.select_related(
        "solicitud", "solicitada_por", "decidida_por",
    ).order_by("-actualizado_en", "-pk")
    estado = (request.GET.get("estado") or "").strip()
    q = (request.GET.get("q") or "").strip()
    if estado in ValidacionAlcanceCompra.Estado.values:
        consulta = consulta.filter(estado=estado)
    if q:
        consulta = consulta.filter(
            Q(folio__icontains=q) | Q(solicitud__folio__icontains=q)
        )
    pagina = Paginator(consulta, 25).get_page(request.GET.get("page"))
    return render(request, "direccion/autorizaciones/compras/alcances_list.html", {
        "pagina": pagina, "estado": estado, "q": q,
        "estados": ValidacionAlcanceCompra.Estado.choices,
    })


@login_required
@require_GET
def validacion_alcance_direccion_detalle(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    validacion = get_object_or_404(
        ValidacionAlcanceCompra.objects.select_related(
            "solicitud", "solicitada_por", "decidida_por",
        ).prefetch_related(
            "decisiones__partida", "historial__actor",
            "solicitud__partidas__producto",
            "solicitud__partidas__validacion_origen__producto_exacto",
            "solicitud__partidas__validacion_origen__producto_alternativo",
            "solicitud__partidas__validacion_origen__detalle_requisicion__cotizacion_detalle",
        ), pk=pk,
    )
    _referencias_visuales_alcance(validacion)
    return render(request, "direccion/autorizaciones/compras/alcance_detail.html", {
        "validacion": validacion,
        "form": DecisionValidacionAlcanceForm(initial={"clave_idempotencia": uuid.uuid4()}),
        "tratamientos": DecisionAlcancePartidaCompra.TratamientoExclusion.choices,
    })


@login_required
@require_POST
def decidir_validacion_alcance_view(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    form = DecisionValidacionAlcanceForm(request.POST)
    if form.is_valid():
        validacion = get_object_or_404(
            ValidacionAlcanceCompra.objects.prefetch_related("solicitud__partidas"), pk=pk,
        )
        decisiones = [{
            "partida_id": partida.pk,
            "cantidad_autorizada": request.POST.get(f"cantidad_{partida.pk}"),
            "tratamiento_exclusion": request.POST.get(f"tratamiento_{partida.pk}", ""),
            "justificacion": request.POST.get(f"justificacion_{partida.pk}", ""),
        } for partida in validacion.solicitud.partidas.all()]
        try:
            decidir_validacion_alcance(
                validacion_id=pk, usuario=request.user,
                decisiones=decisiones, **form.cleaned_data,
            )
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            messages.success(request, "La decisión de alcance fue registrada.")
    else:
        messages.error(request, "Revisa la decisión y sus observaciones.")
    return redirect(f"{reverse('direccion:validacion_alcance_compra_detalle', args=[pk])}?embed=1")


@login_required
@require_GET
def presentaciones_candidatos_direccion(request):
    puede_direccion = usuario_tiene_permiso(request.user, "DIRECCION", "autorizar")
    if not puede_direccion:
        raise PermissionDenied
    consulta = PresentacionCandidatosCompra.objects.select_related(
        "comparativo__solicitud", "validacion_alcance", "enviada_por", "devuelta_por",
    ).order_by("-actualizado_en", "-pk")
    estado = (request.GET.get("estado") or "").strip()
    q = (request.GET.get("q") or "").strip()
    if estado in PresentacionCandidatosCompra.Estado.values:
        consulta = consulta.filter(estado=estado)
    if q:
        consulta = consulta.filter(
            Q(folio__icontains=q) | Q(comparativo__solicitud__folio__icontains=q)
        )
    pagina = Paginator(consulta, 25).get_page(request.GET.get("page"))
    return render(request, "direccion/autorizaciones/compras/candidatos_list.html", {
        "pagina": pagina, "estado": estado, "q": q,
        "estados": PresentacionCandidatosCompra.Estado.choices,
    })


@login_required
@require_GET
def presentacion_candidatos_direccion_detalle(request, pk):
    presentacion = get_object_or_404(
        PresentacionCandidatosCompra.objects.select_related(
            "comparativo__solicitud", "validacion_alcance", "enviada_por", "devuelta_por",
        ).prefetch_related(
            "historial__actor", "evidencias__documento",
            "adjudicacion__ganadores", "adjudicacion__delegaciones__delegado",
        ), pk=pk,
    )
    try:
        adjudicacion = presentacion.adjudicacion
    except AdjudicacionCompra.DoesNotExist:
        adjudicacion = None
    puede_direccion = usuario_tiene_permiso(request.user, "DIRECCION", "autorizar")
    puede_decidir = puede_direccion or bool(
        adjudicacion and puede_decidir_adjudicacion(adjudicacion, request.user)
    )
    if not puede_decidir:
        raise PermissionDenied
    ganadores = {
        ganador.candidato_id: ganador
        for ganador in adjudicacion.ganadores.all()
    } if adjudicacion else {}
    # Leer exclusivamente los candidatos incluidos en el snapshot inmutable.
    # Las cotizaciones no presentadas no son opciones adjudicables por Dirección.
    lineas_presentadas = [
        dict(linea) for linea in presentacion.snapshot_candidatos.get("candidatos", [])
    ]
    partidas_ids = {int(linea["partida_solicitud_id"]) for linea in lineas_presentadas}
    partidas_origen = list(
        presentacion.comparativo.solicitud.partidas.filter(pk__in=partidas_ids)
    )
    asignar_referencias_visuales(partidas_origen)
    imagenes = {partida.pk: partida.referencia_visual for partida in partidas_origen}
    for linea in lineas_presentadas:
        linea["referencia_visual"] = imagenes.get(int(linea["partida_solicitud_id"]))
    for linea in lineas_presentadas:
        ganador = ganadores.get(int(linea["candidato_id"]))
        linea["seleccionado"] = bool(ganador)
        linea["justificacion_direccion"] = ganador.justificacion if ganador else ""
    return render(request, "direccion/autorizaciones/compras/candidatos_detail.html", {
        "presentacion": presentacion,
        "adjudicacion": adjudicacion,
        "puede_decidir": puede_decidir,
        "puede_delegar": False,
        "decision_form": DecisionAdjudicacionCompraForm(initial={
            "clave_idempotencia": uuid.uuid4(),
        }),
        "delegacion_form": DelegacionAdjudicacionCompraForm(),
        "lineas_presentadas": lineas_presentadas,
        "puede_editar_adjudicacion": (
            puede_decidir
            and presentacion.estado == PresentacionCandidatosCompra.Estado.PRESENTADA
            and (adjudicacion is None or adjudicacion.estado == AdjudicacionCompra.Estado.EN_PREPARACION)
        ),
        "devolver_form": DevolverCandidatosCompraForm(initial={
            "clave_idempotencia": uuid.uuid4(),
        }),
    })


def _decisiones_adjudicacion_post(presentacion, post):
    partidas = {
        int(linea["partida_solicitud_id"])
        for linea in presentacion.snapshot_candidatos.get("candidatos", [])
    }
    return [
        {
            "candidato_id": post.get(f"ganador_{partida_id}"),
            "justificacion": post.get(
                f"justificacion_candidato_{post.get(f'ganador_{partida_id}')}", "",
            ),
        }
        for partida_id in sorted(partidas)
        if post.get(f"ganador_{partida_id}")
    ]


@login_required
@require_POST
def decidir_adjudicacion_view(request, pk):
    presentacion = get_object_or_404(
        PresentacionCandidatosCompra.objects.select_related(
            "comparativo__solicitud", "validacion_alcance",
        ), pk=pk,
    )
    form = DecisionAdjudicacionCompraForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Revisa la acción y sus observaciones.")
        return redirect(f"{reverse('direccion:presentacion_candidatos_detalle', args=[pk])}?embed=1")
    clave = form.cleaned_data["clave_idempotencia"]
    accion = form.cleaned_data["accion"]
    try:
        adjudicacion, _ = guardar_adjudicacion(
            presentacion_id=pk, usuario=request.user,
            decisiones=_decisiones_adjudicacion_post(presentacion, request.POST),
            observaciones=form.cleaned_data["observaciones"],
            clave_idempotencia=uuid.uuid5(clave, "borrador-adjudicacion"),
        )
        if accion == "AUTORIZAR":
            autorizar_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=request.user,
                observaciones=form.cleaned_data["observaciones"],
                clave_idempotencia=clave,
            )
            messages.success(request, "La adjudicación y el gasto quedaron autorizados.")
        elif accion == "RECHAZAR":
            rechazar_adjudicacion(
                adjudicacion_id=adjudicacion.pk, usuario=request.user,
                motivo=form.cleaned_data["observaciones"], clave_idempotencia=clave,
            )
            messages.success(request, "La adjudicación fue rechazada.")
        else:
            messages.success(request, "La decisión quedó guardada en preparación.")
    except (PermissionDenied, ValidationError) as error:
        if isinstance(error, PermissionDenied):
            raise
        messages.error(request, _mensaje_error(error))
    return redirect(f"{reverse('direccion:presentacion_candidatos_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def delegar_adjudicacion_view(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    adjudicacion = get_object_or_404(AdjudicacionCompra, pk=pk)
    form = DelegacionAdjudicacionCompraForm(request.POST)
    if form.is_valid():
        try:
            delegar_adjudicacion(
                adjudicacion_id=pk, usuario=request.user, **form.cleaned_data,
            )
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            messages.success(request, "La adjudicación fue delegada para esta operación.")
    else:
        messages.error(request, "Revisa los datos de la delegación.")
    return redirect(f"{reverse('direccion:presentacion_candidatos_detalle', args=[adjudicacion.presentacion_id])}?embed=1")


@login_required
@require_POST
def revocar_delegacion_adjudicacion_view(request, pk):
    try:
        delegacion = revocar_delegacion_adjudicacion(
            delegacion_id=pk, usuario=request.user,
        )
    except ValidationError as error:
        messages.error(request, _mensaje_error(error))
        adjudicacion = get_object_or_404(AdjudicacionCompra, delegaciones__pk=pk)
    else:
        adjudicacion = delegacion.adjudicacion
        messages.success(request, "La delegación fue revocada.")
    return redirect(f"{reverse('direccion:presentacion_candidatos_detalle', args=[adjudicacion.presentacion_id])}?embed=1")


@login_required
@require_GET
def adjudicacion_detalle_compras(request, pk):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
        raise PermissionDenied
    adjudicacion = get_object_or_404(
        AdjudicacionCompra.objects.select_related(
            "presentacion__comparativo__solicitud", "autorizada_por", "preparada_por",
        ).prefetch_related("ganadores__proveedor", "ganadores__partida_solicitud", "historial__actor"),
        pk=pk,
    )
    destino_partidas = []
    for ganador in adjudicacion.ganadores.select_related("partida_solicitud").order_by("partida_solicitud__orden"):
        destinos = list(ganador.partida_solicitud.destinos.select_related(
            "almacen_destino", "detalle_requisicion",
        ).order_by("pk"))
        total_origen = sum((destino.cantidad_asignada for destino in destinos), 0)
        destino_partidas.append({
            "ganador": ganador,
            "destinos": destinos,
            "requiere_reparto": len(destinos) > 1 and total_origen != ganador.cantidad,
        })
    return render(request, "compras/adjudicaciones/detail.html", {
        "adjudicacion": adjudicacion,
        "ordenes_existentes": list(adjudicacion.ordenes.select_related("proveedor").all()),
        "puede_crear_ordenes": usuario_tiene_permiso(request.user, "COMPRAS", "crear"),
        "clave_idempotencia": uuid.uuid4(),
        "destino_partidas": destino_partidas,
    })


@login_required
@require_POST
def devolver_presentacion_candidatos_view(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar"):
        raise PermissionDenied
    form = DevolverCandidatosCompraForm(request.POST)
    if form.is_valid():
        try:
            devolver_presentacion_candidatos(
                presentacion_id=pk, usuario=request.user, **form.cleaned_data,
            )
        except ValidationError as error:
            messages.error(request, _mensaje_error(error))
        else:
            messages.success(request, "La presentación fue devuelta a Compras para correcciones.")
    else:
        messages.error(request, "Indica el motivo de la devolución.")
    return redirect(f"{reverse('direccion:presentacion_candidatos_detalle', args=[pk])}?embed=1")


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
