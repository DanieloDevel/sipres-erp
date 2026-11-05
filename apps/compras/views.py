import uuid
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.almacen.models import AlmacenFisico, ProductoAlmacen, UnidadMedidaAlmacen
from apps.almacen.services.imagenes_productos import asignar_referencias_visuales

from .forms import (
    RevisionPartidaSolicitudForm, SolicitarValidacionAlcanceForm,
    SolicitudReabastecimientoForm,
)
from .models import PartidaSolicitudCompra, SolicitudCompra, ValidacionAlcanceCompra
from .services import ErrorSolicitudCompra, crear_solicitud_reabastecimiento, revisar_partida_solicitud


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def index(request):
    resumen = SolicitudCompra.objects.filter(activo=True).aggregate(
        total=Count("pk"),
        servicios=Count("pk", filter=Q(origen=SolicitudCompra.Origen.SERVICIO)),
        reabastecimientos=Count("pk", filter=Q(origen=SolicitudCompra.Origen.REABASTECIMIENTO)),
    )
    recientes = SolicitudCompra.objects.filter(activo=True).select_related(
        "solicitada_por", "requisicion_origen", "almacen_solicitante"
    )[:8]
    return render(request, "compras/index.html", {"resumen": resumen, "recientes": recientes})


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def solicitudes(request):
    consulta = SolicitudCompra.objects.filter(activo=True).select_related(
        "solicitada_por", "requisicion_origen__expediente", "almacen_solicitante", "comparativo",
    ).prefetch_related("partidas")
    busqueda = (request.GET.get("q") or "").strip()
    origen = (request.GET.get("origen") or "").strip()
    estado = (request.GET.get("estado") or "").strip()
    if busqueda:
        consulta = consulta.filter(
            Q(folio__icontains=busqueda)
            | Q(motivo__icontains=busqueda)
            | Q(partidas__descripcion_snapshot__icontains=busqueda)
            | Q(requisicion_origen__folio__icontains=busqueda)
        ).distinct()
    if origen in SolicitudCompra.Origen.values:
        consulta = consulta.filter(origen=origen)
    if estado in SolicitudCompra.Estado.values:
        consulta = consulta.filter(estado=estado)
    pagina = Paginator(consulta, 20).get_page(request.GET.get("page"))
    return render(request, "compras/solicitudes/list.html", {
        "pagina": pagina, "busqueda": busqueda, "origen": origen, "estado": estado,
        "origenes": SolicitudCompra.Origen.choices, "estados": SolicitudCompra.Estado.choices,
    })


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def solicitud_detalle(request, pk):
    solicitud = get_object_or_404(
        SolicitudCompra.objects.select_related(
            "solicitada_por", "requisicion_origen__expediente__cliente", "almacen_solicitante", "comparativo",
        ).prefetch_related(
            "partidas__producto", "partidas__unidad", "partidas__revisada_por",
            "partidas__validacion_origen__producto_exacto",
            "partidas__validacion_origen__producto_alternativo",
            "partidas__validacion_origen__detalle_requisicion__cotizacion_detalle__producto_cotizable",
            "partidas__destinos__detalle_requisicion",
            "partidas__destinos__almacen_destino",
            "validaciones_alcance__decisiones__partida",
        ), pk=pk, activo=True,
    )
    asignar_referencias_visuales(solicitud.partidas.all())
    validacion_alcance = solicitud.validaciones_alcance.order_by("-version", "-pk").first()
    alcance_autorizado = (
        validacion_alcance
        and validacion_alcance.estado == ValidacionAlcanceCompra.Estado.AUTORIZADA
    )
    flujo_legado = not solicitud.flujo_comercial_version
    puede_editar_compras = usuario_tiene_permiso(request.user, "COMPRAS", "editar")
    return render(request, "compras/solicitudes/detail.html", {
        "solicitud": solicitud,
        "puede_revisar": puede_editar_compras,
        "puede_cotizar": usuario_tiene_permiso(request.user, "COMPRAS", "crear") and (
            flujo_legado or alcance_autorizado
        ),
        # No mostrar un segundo envío rutinario si Dirección ya autorizó.
        # Las rectificaciones posteriores requieren un circuito excepcional explícito.
        "puede_solicitar_alcance": puede_editar_compras and solicitud.estado in {
            SolicitudCompra.Estado.REVISADA, SolicitudCompra.Estado.NO_PROCEDE,
        } and not (
            validacion_alcance and validacion_alcance.estado in {
                ValidacionAlcanceCompra.Estado.PENDIENTE,
                ValidacionAlcanceCompra.Estado.AUTORIZADA,
            }
        ),
        "validacion_alcance": validacion_alcance,
        "alcance_autorizado": alcance_autorizado,
        "flujo_legado": flujo_legado,
        "solicitar_alcance_form": SolicitarValidacionAlcanceForm(initial={
            "clave_idempotencia": uuid.uuid4(),
        }),
        "puede_ver_proyectos": usuario_tiene_permiso(request.user, "PROYECTOS", "ver"),
        "puede_ver_ventas": usuario_tiene_permiso(request.user, "VENTAS", "ver"),
        "decisiones_revision": PartidaSolicitudCompra.EstadoRevision.choices,
        "comparativo": getattr(solicitud, "comparativo", None),
    })


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_http_methods(["GET", "POST"])
def reabastecimiento_nuevo(request):
    if request.method == "GET":
        form = SolicitudReabastecimientoForm(initial={
            "clave_idempotencia": uuid.uuid4(), "partidas_json": "[]",
        })
    else:
        form = SolicitudReabastecimientoForm(request.POST)
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data.copy()
        datos["partidas"] = datos.pop("partidas_json")
        try:
            solicitud, creada = crear_solicitud_reabastecimiento(usuario=request.user, **datos)
        except ErrorSolicitudCompra as error:
            form.add_error(None, error.messages[0])
        else:
            if creada:
                messages.success(request, f"Solicitud {solicitud.folio} enviada a Compras.")
            else:
                messages.info(request, f"La solicitud {solicitud.folio} ya había sido registrada.")
            return redirect(f"{reverse('almacen:solicitudes_compra_enviadas')}?embed=1")
    return render(request, "compras/solicitudes/reabastecimiento_form.html", {
        "form": form,
        "unidades": UnidadMedidaAlmacen.objects.filter(activo=True).order_by("nombre"),
    })


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_http_methods(["GET"])
def buscar_productos(request):
    termino = (request.GET.get("q") or "").strip()
    almacen = get_object_or_404(AlmacenFisico, pk=request.GET.get("almacen"), activo=True)
    if len(termino) < 2:
        return JsonResponse({"resultados": []})
    consulta = ProductoAlmacen.objects.filter(activo=True).filter(
        Q(codigo__icontains=termino) | Q(nombre__icontains=termino)
        | Q(descripcion__icontains=termino) | Q(marca__icontains=termino)
        | Q(modelo__icontains=termino) | Q(numero_parte__icontains=termino)
    ).select_related("unidad").annotate(
        existencia_almacen=Sum(
            "existencias__cantidad_disponible",
            filter=Q(existencias__activo=True, existencias__ubicacion__activo=True,
                     existencias__ubicacion__almacen=almacen),
        )
    ).order_by("codigo")[:20]
    return JsonResponse({"resultados": [{
        "id": producto.pk, "codigo": producto.codigo, "nombre": producto.nombre,
        "descripcion": producto.descripcion or "", "marca": producto.marca or "",
        "modelo": producto.modelo or "", "numero_parte": producto.numero_parte or "",
        "unidad_id": producto.unidad_id, "unidad": producto.unidad.clave,
        "existencia": str(producto.existencia_almacen or Decimal("0")),
        "imagen": producto.imagen_url_protegida or "",
    } for producto in consulta]})


@login_required
@permiso_modulo_required("COMPRAS", "editar")
@require_http_methods(["POST"])
def revisar_partida(request, pk, partida_id):
    partida = get_object_or_404(PartidaSolicitudCompra, pk=partida_id, solicitud_id=pk)
    form = RevisionPartidaSolicitudForm(request.POST)
    if not form.is_valid():
        messages.error(request, "No fue posible registrar la revisión: " + " ".join(
            error for errores in form.errors.values() for error in errores
        ))
    else:
        revisar_partida_solicitud(
            partida_id=partida.pk, usuario=request.user,
            decision=form.cleaned_data["decision"],
            observaciones=form.cleaned_data["observaciones"],
        )
        messages.success(request, "Decisión de partida registrada.")
    return redirect(f"{reverse('compras:solicitud_detalle', args=[pk])}?embed=1")


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def solicitud_documento(request, pk):
    solicitud = get_object_or_404(
        SolicitudCompra.objects.select_related(
            "solicitada_por", "requisicion_origen__expediente", "almacen_solicitante"
        ).prefetch_related(
            "partidas__producto", "partidas__revisada_por", "partidas__destinos",
            "partidas__validacion_origen__producto_exacto",
            "partidas__validacion_origen__producto_alternativo",
            "partidas__validacion_origen__detalle_requisicion__cotizacion_detalle__producto_cotizable",
        ),
        pk=pk, activo=True,
    )
    asignar_referencias_visuales(solicitud.partidas.all())
    return render(request, "compras/solicitudes/documento.html", {"solicitud": solicitud})
