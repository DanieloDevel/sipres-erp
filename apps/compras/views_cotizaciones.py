import uuid
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.respuestas_archivos import respuesta_archivo_privado
from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from .forms import (
    CandidatoOfertaCompraForm, CotizacionProveedorForm,
    PresentarCandidatosCompraForm, SeleccionPropuestaForm,
    ValidacionAlternativaForm,
)
from .models import (
    CandidatoOfertaCompra, ComparativoCompra, CotizacionProveedor,
    DocumentoCotizacionProveedor, PartidaCotizacionProveedor,
    PartidaSolicitudCompra, PresentacionCandidatosCompra, SolicitudCompra,
    ValidacionAlcanceCompra,
)
from apps.direccion.models import Empresa
from apps.almacen.services.imagenes_productos import asignar_referencias_visuales
from .services.cotizaciones_proveedor import (
    actualizar_cotizacion_proveedor, crear_cotizacion_proveedor,
    preparar_comparativo, seleccionar_oferta,
    validar_alternativa, presentar_ofertas_comparables,
)
from .services.autorizaciones import construir_snapshot_autorizacion
from .services.alcances import cantidades_autorizadas, validacion_alcance_vigente
from .services.candidatos import guardar_candidato, presentar_candidatos


def _error_texto(error):
    return " ".join(getattr(error, "messages", None) or [str(error)])


@login_required
@permiso_modulo_required("COMPRAS", "ver")
@require_GET
def propuestas_autorizadas(request):
    """Bandeja funcional de cotizaciones por alcance expresamente autorizado."""
    consulta = SolicitudCompra.objects.filter(
        activo=True,
        flujo_comercial_version=SolicitudCompra.FlujoComercial.ALCANCE_V1,
        validaciones_alcance__estado=ValidacionAlcanceCompra.Estado.AUTORIZADA,
    ).select_related("almacen_solicitante", "requisicion_origen").annotate(
        numero_propuestas=Count("cotizaciones_proveedor", distinct=True),
    ).distinct().order_by("-actualizado_en", "-pk")
    q = (request.GET.get("q") or "").strip()
    if q:
        consulta = consulta.filter(Q(folio__icontains=q) | Q(motivo__icontains=q))
    pagina = Paginator(consulta, 25).get_page(request.GET.get("page"))
    for solicitud in pagina.object_list:
        validacion = validacion_alcance_vigente(solicitud)
        solicitud.alcance_autorizado = validacion
        solicitud.partidas_autorizadas = [
            decision for decision in validacion.decisiones.select_related("partida__producto").all()
            if decision.cantidad_autorizada > 0
        ] if validacion else []
        asignar_referencias_visuales([d.partida for d in solicitud.partidas_autorizadas])
    return render(request, "compras/cotizaciones/autorizadas.html", {
        "pagina": pagina, "q": q,
        "puede_capturar": usuario_tiene_permiso(request.user, "COMPRAS", "crear"),
    })


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def cotizaciones_proveedor(request):
    consulta = CotizacionProveedor.objects.select_related("solicitud", "proveedor", "capturada_por")
    q = (request.GET.get("q") or "").strip()
    if q:
        consulta = consulta.filter(Q(proveedor__nombre__icontains=q) | Q(solicitud__folio__icontains=q))
    return render(request, "compras/cotizaciones/list.html", {"pagina": Paginator(consulta, 25).get_page(request.GET.get("page")), "q": q})


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def comparativos_compra(request):
    consulta = ComparativoCompra.objects.select_related(
        "solicitud", "preparado_por",
    ).prefetch_related(
        "selecciones__oferta__cotizacion__proveedor",
    ).annotate(
        partidas_proceden=Count(
            "solicitud__partidas",
            filter=Q(solicitud__partidas__estado_revision=PartidaSolicitudCompra.EstadoRevision.PROCEDE),
            distinct=True,
        ),
        propuestas=Count("solicitud__cotizaciones_proveedor", distinct=True),
    ).order_by("-actualizado_en", "-pk")
    q = (request.GET.get("q") or "").strip()
    estado = (request.GET.get("estado") or "").strip()
    if q:
        consulta = consulta.filter(
            Q(solicitud__folio__icontains=q)
            | Q(solicitud__requisicion_origen__folio__icontains=q)
        )
    if estado in ComparativoCompra.Estado.values:
        consulta = consulta.filter(estado=estado)
    pagina = Paginator(consulta, 25).get_page(request.GET.get("page"))
    for item in pagina.object_list:
        item.proveedores_seleccionados = sorted({
            seleccion.oferta.cotizacion.proveedor.nombre
            for seleccion in item.selecciones.all()
        })
    return render(request, "compras/cotizaciones/comparativos_list.html", {
        "pagina": pagina, "q": q, "estado": estado,
        "estados": ComparativoCompra.Estado.choices,
    })


def _domicilios_empresas():
    """Domicilios fiscales disponibles como sugerencias, no direcciones de entrega validadas."""
    empresas = Empresa.objects.filter(activa=True).exclude(domicilio_fiscal__isnull=True).values(
        "nombre_comercial", "domicilio_fiscal",
    )
    direcciones = []
    for item in empresas:
        direccion = " ".join((item["domicilio_fiscal"] or "").split())
        # No ofrecer direcciones recortadas: podrían perder el número exterior o CP.
        if direccion and len(direccion) <= 250:
            direcciones.append({"empresa": item["nombre_comercial"], "direccion": direccion})
    return direcciones


@login_required
@permiso_modulo_required("COMPRAS", "crear")
@require_http_methods(["GET", "POST"])
def cotizacion_nueva(request, solicitud_id):
    solicitud = get_object_or_404(SolicitudCompra, pk=solicitud_id, activo=True)
    elegibles = solicitud.partidas.filter(estado_revision=PartidaSolicitudCompra.EstadoRevision.PROCEDE).select_related("producto", "unidad")
    limites = cantidades_autorizadas(solicitud)
    if solicitud.flujo_comercial_version == SolicitudCompra.FlujoComercial.ALCANCE_V1 and not limites:
        raise PermissionDenied("La solicitud todavía no tiene cantidades autorizadas para cotizar.")
    if limites is not None:
        elegibles = elegibles.filter(pk__in=[pk for pk, cantidad in limites.items() if cantidad > 0])
        for partida in elegibles:
            partida.cantidad_autorizada_cotizar = limites[partida.pk]
    elegibles = list(elegibles)
    asignar_referencias_visuales(elegibles)
    form = CotizacionProveedorForm(request.POST or None, request.FILES or None, solicitud=solicitud)
    if request.method == "POST" and form.is_valid():
        datos = {campo: form.cleaned_data[campo] for campo in form.Meta.fields}
        try:
            cotizacion = crear_cotizacion_proveedor(
                solicitud=solicitud, usuario=request.user, datos=datos,
                partidas=form.cleaned_data["partidas_json"], documento=form.cleaned_data.get("documento"),
                clave_idempotencia=form.cleaned_data["clave_idempotencia"],
            )
        except ValidationError as error:
            form.add_error(None, _error_texto(error))
        else:
            messages.success(request, "Cotización de proveedor capturada.")
            return redirect(f"{reverse('compras:cotizacion_detalle', args=[cotizacion.pk])}?embed=1")
    return render(request, "compras/cotizaciones/form.html", {
        "solicitud": solicitud, "elegibles": elegibles, "form": form,
        "modo_simple": form.modo_simple, "domicilios_empresas": _domicilios_empresas(),
    })


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def cotizacion_detalle(request, pk):
    cotizacion = get_object_or_404(CotizacionProveedor.objects.select_related("solicitud", "proveedor", "capturada_por").prefetch_related("partidas__partida_solicitud", "documentos"), pk=pk)
    return render(request, "compras/cotizaciones/detail.html", {
        "cotizacion": cotizacion,
        "puede_editar": usuario_tiene_permiso(request.user, "COMPRAS", "editar"),
    })


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_http_methods(["GET", "POST"])
def cotizacion_editar(request, pk):
    cotizacion = get_object_or_404(
        CotizacionProveedor.objects.select_related("solicitud", "proveedor").prefetch_related(
            "partidas__partida_solicitud", "documentos",
        ), pk=pk,
    )
    initial = {
        "clave_idempotencia": cotizacion.clave_idempotencia,
        "version_edicion": cotizacion.version_edicion,
    }
    asignar_referencias_visuales([o.partida_solicitud for o in cotizacion.partidas.all()])
    form = CotizacionProveedorForm(
        request.POST or None, request.FILES or None, instance=cotizacion,
        solicitud=cotizacion.solicitud, initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        datos = {campo: form.cleaned_data[campo] for campo in form.Meta.fields}
        try:
            cotizacion = actualizar_cotizacion_proveedor(
                cotizacion_id=cotizacion.pk, usuario=request.user, datos=datos,
                partidas=form.cleaned_data["partidas_json"],
                version_edicion=form.cleaned_data["version_edicion"],
                documento=form.cleaned_data.get("documento"),
            )
        except ValidationError as error:
            form.add_error(None, _error_texto(error))
        else:
            messages.success(request, "Cotización de proveedor actualizada y comparativo recalculado.")
            return redirect(f"{reverse('compras:cotizacion_detalle', args=[cotizacion.pk])}?embed=1")
    return render(request, "compras/cotizaciones/form.html", {
        "solicitud": cotizacion.solicitud, "cotizacion": cotizacion,
        "form": form, "modo_edicion": True,
        "modo_simple": form.modo_simple, "domicilios_empresas": _domicilios_empresas(),
    })


@login_required
@require_GET
def documento_cotizacion(request, pk):
    documento = get_object_or_404(DocumentoCotizacionProveedor.objects.select_related("cotizacion"), pk=pk)
    puede_compras = usuario_tiene_permiso(request.user, "COMPRAS", "ver")
    puede_direccion = usuario_tiene_permiso(request.user, "DIRECCION", "autorizar")
    puede_delegado = usuario_tiene_permiso(request.user, "COMPRAS", "autorizar") and documento.presentaciones_autorizacion.filter(
        autorizacion__delegaciones__delegado=request.user,
        autorizacion__delegaciones__estado="ACTIVA",
    ).filter(
        Q(autorizacion__delegaciones__vence_en__isnull=True)
        | Q(autorizacion__delegaciones__vence_en__gt=timezone.now())
    ).exists()
    if not (puede_compras or puede_direccion or puede_delegado):
        raise PermissionDenied
    try:
        archivo = documento.archivo.open("rb")
    except (FileNotFoundError, OSError):
        from django.http import Http404
        raise Http404
    return respuesta_archivo_privado(archivo, nombre=documento.archivo.name, inline=True)


@login_required
def comparativo(request, solicitud_id):
    puede_ver_compras = usuario_tiene_permiso(request.user, "COMPRAS", "ver")
    puede_validar_tecnica = usuario_tiene_permiso(request.user, "PROYECTOS", "editar")
    if not (puede_ver_compras or puede_validar_tecnica):
        raise PermissionDenied
    solicitud = get_object_or_404(SolicitudCompra.objects.prefetch_related(
        "partidas__ofertas_proveedor__cotizacion__proveedor", "partidas__seleccion_compra__oferta",
        "cotizaciones_proveedor__proveedor", "cotizaciones_proveedor__partidas",
        "comparativo__candidatos__oferta", "comparativo__presentaciones_candidatos",
    ), pk=solicitud_id, activo=True)
    comparativo_obj = ComparativoCompra.objects.filter(solicitud=solicitud).first()
    flujo_candidatos = solicitud.flujo_comercial_version == SolicitudCompra.FlujoComercial.ALCANCE_V1
    alcance_vigente = validacion_alcance_vigente(solicitud) if flujo_candidatos else None
    limites_alcance = cantidades_autorizadas(solicitud) if flujo_candidatos else {}
    autorizaciones = comparativo_obj.autorizaciones.select_related("solicitada_por", "decidida_por").all() if comparativo_obj else []
    puede_presentar_version = False
    if comparativo_obj and comparativo_obj.estado == ComparativoCompra.Estado.PREPARADO:
        try:
            _, huella_actual, _ = construir_snapshot_autorizacion(comparativo_obj)
            puede_presentar_version = not comparativo_obj.autorizaciones.filter(huella_snapshot=huella_actual).exists()
        except ValidationError:
            pass
    partidas_base = list(solicitud.partidas.all())
    if flujo_candidatos:
        partidas_base = [
            partida for partida in partidas_base
            if limites_alcance.get(partida.pk, Decimal("0")) > 0
        ]
        for partida in partidas_base:
            partida.cantidad_autorizada_cotizar = limites_alcance[partida.pk]
    partidas_comparables = presentar_ofertas_comparables(partidas_base)
    candidatos_activos = {
        candidato.oferta_id: candidato
        for candidato in (
            comparativo_obj.candidatos.filter(
                activo=True,
                validacion_alcance=alcance_vigente,
            ).select_related("oferta")
            if comparativo_obj else []
        )
    }
    for partida in partidas_comparables:
        for oferta in partida.ofertas_presentadas:
            oferta.candidato_compra = candidatos_activos.get(oferta.pk)
    presentaciones_candidatos = (
        comparativo_obj.presentaciones_candidatos.select_related(
            "enviada_por", "devuelta_por", "validacion_alcance",
        ).all() if comparativo_obj else []
    )
    return render(request, "compras/cotizaciones/comparativo.html", {
        "solicitud": solicitud, "comparativo": comparativo_obj,
        "partidas_comparables": partidas_comparables,
        "cotizaciones_resumen": solicitud.cotizaciones_proveedor.all(),
        "comparativo_preparado": bool(
            comparativo_obj and comparativo_obj.estado == ComparativoCompra.Estado.PREPARADO
        ),
        "numero_ofertas": sum(len(partida.ofertas_presentadas) for partida in partidas_comparables),
        "numero_selecciones": comparativo_obj.selecciones.count() if comparativo_obj else 0,
        "puede_editar": usuario_tiene_permiso(request.user, "COMPRAS", "editar"),
        "puede_cotizar": usuario_tiene_permiso(request.user, "COMPRAS", "crear"),
        "puede_validar_tecnica": puede_validar_tecnica,
        "autorizaciones": autorizaciones,
        "puede_presentar_version": puede_presentar_version,
        "clave_autorizacion": uuid.uuid4(),
        "flujo_candidatos": flujo_candidatos,
        "numero_candidatos": len(candidatos_activos),
        "presentaciones_candidatos": presentaciones_candidatos,
        "presentacion_pendiente": bool(
            comparativo_obj and comparativo_obj.estado == ComparativoCompra.Estado.CANDIDATOS_PRESENTADOS
        ),
        "clave_presentacion_candidatos": uuid.uuid4(),
    })


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_POST
def candidato_oferta(request, solicitud_id):
    form = CandidatoOfertaCompraForm(request.POST)
    if form.is_valid():
        try:
            _, cambio = guardar_candidato(
                solicitud_id=solicitud_id,
                oferta_id=form.cleaned_data["oferta_id"],
                usuario=request.user,
                justificacion=form.cleaned_data["justificacion"],
                activo=form.cleaned_data["accion"] == "AGREGAR",
            )
        except (ValidationError, PartidaCotizacionProveedor.DoesNotExist) as error:
            messages.error(request, _error_texto(error))
        else:
            messages.success(
                request,
                "Candidato actualizado." if cambio else "El candidato ya tenía esos datos.",
            )
    else:
        messages.error(request, "Revisa la acción y la justificación del candidato.")
    return redirect(f"{reverse('compras:comparativo', args=[solicitud_id])}?embed=1")


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_POST
def presentar_candidatos_view(request, solicitud_id):
    form = PresentarCandidatosCompraForm(request.POST)
    if form.is_valid():
        try:
            presentacion, creada = presentar_candidatos(
                solicitud_id=solicitud_id, usuario=request.user,
                **form.cleaned_data,
            )
        except ValidationError as error:
            messages.error(request, _error_texto(error))
        else:
            messages.success(
                request,
                f"{presentacion.folio} fue enviada a Dirección."
                if creada else "La presentación ya había sido enviada.",
            )
    else:
        messages.error(request, "No fue posible presentar los candidatos.")
    return redirect(f"{reverse('compras:comparativo', args=[solicitud_id])}?embed=1")


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_POST
def seleccionar(request, solicitud_id, partida_id):
    form = SeleccionPropuestaForm(request.POST)
    if form.is_valid():
        try:
            seleccionar_oferta(solicitud_id=solicitud_id, partida_id=partida_id, usuario=request.user, **form.cleaned_data)
            messages.success(request, "Propuesta preferida registrada.")
        except (ValidationError, PartidaCotizacionProveedor.DoesNotExist) as error:
            messages.error(request, _error_texto(error))
    else:
        messages.error(request, "Revisa la cantidad y la justificación.")
    return redirect(f"{reverse('compras:comparativo', args=[solicitud_id])}?embed=1")


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_POST
def preparar(request, solicitud_id):
    try:
        preparar_comparativo(solicitud_id=solicitud_id, usuario=request.user)
        messages.success(request, "Comparativo preparado para una autorización posterior de Dirección.")
    except ValidationError as error:
        messages.error(request, _error_texto(error))
    return redirect(f"{reverse('compras:comparativo', args=[solicitud_id])}?embed=1")


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@require_POST
def validar_alternativa_view(request, oferta_id):
    form = ValidacionAlternativaForm(request.POST)
    if form.is_valid():
        try:
            oferta = validar_alternativa(oferta_id=oferta_id, usuario=request.user, **form.cleaned_data)
            messages.success(request, "Validación técnica registrada.")
            return redirect(f"{reverse('compras:comparativo', args=[oferta.cotizacion.solicitud_id])}?embed=1")
        except ValidationError as error:
            messages.error(request, _error_texto(error))
    return redirect(request.META.get("HTTP_REFERER") or reverse("compras:solicitudes"))
