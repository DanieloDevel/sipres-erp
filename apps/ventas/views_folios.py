"""Pantallas de folios Excel/SiPREs; toda asignacion usa el servicio central."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.ventas.forms_folios import (
    CancelarReservaFolioForm, ConciliarSerieFolioForm, CorregirFolioExcelForm,
    ReservaFolioExcelForm,
)
from apps.ventas.services.responsables import obtener_cotizadores_ventas
from apps.ventas.models import RegistroFolioCotizacion, SerieFolioCotizacion
from apps.ventas.services.folios_cotizacion import (
    ConfiguracionFolioCotizacionInvalida,
    ErrorFolioCotizacion,
    cancelar_folio,
    confirmar_conciliacion_serie,
    consultar_disponibilidad,
    corregir_metadatos_folio_excel,
    diagnosticar_conciliacion_serie,
    marcar_reserva_utilizada,
    reservar_folio_excel,
)


def _exigir_consulta(user):
    if not (
        usuario_tiene_permiso(user, "VENTAS", "ver")
        or usuario_tiene_permiso(user, "VENTAS", "administrar_folios")
    ):
        raise PermissionDenied("No tienes permiso para consultar los folios.")


def _exigir_administracion(user):
    if not usuario_tiene_permiso(user, "VENTAS", "administrar_folios"):
        raise PermissionDenied("No tienes permiso para administrar folios.")


def _estado_reserva_excel(registro):
    return (
        registro.origen == RegistroFolioCotizacion.Origen.EXCEL_MANUAL
        and registro.estado == RegistroFolioCotizacion.Estado.RESERVADO
    )


def _disponibilidad():
    try:
        return consultar_disponibilidad()
    except ConfiguracionFolioCotizacionInvalida as error:
        return {"disponible": False, "motivo": str(error)}


def _nombre_usuario(usuario):
    if not usuario:
        return ""
    return usuario.get_full_name().strip() or usuario.get_username()


def _ultimos_folios_utilizados():
    """Prepara los dos ultimos folios usados sin reservar ni consumir secuencia."""
    registros = (
        RegistroFolioCotizacion.objects.filter(
            estado=RegistroFolioCotizacion.Estado.UTILIZADO
        )
        .select_related(
            "cotizador",
            "cotizacion",
            "cotizacion__creada_por",
            "cotizacion__expediente__cotizador_responsable",
        )
        .order_by("-utilizado_en", "-asignado_en", "-pk")[:2]
    )
    resultado = []
    for registro in registros:
        cotizacion = registro.cotizacion
        responsable = registro.cotizador
        if not responsable and cotizacion:
            responsable = getattr(cotizacion.expediente, "cotizador_responsable", None)
        if not responsable and cotizacion:
            responsable = cotizacion.creada_por
        resultado.append({
            "registro": registro,
            "asunto": (
                (cotizacion.asunto or "").strip()
                if cotizacion else (registro.descripcion or "").strip()
            ) or "Sin descripción asociada",
            "responsable": _nombre_usuario(responsable) or "Sin responsable asociado",
        })
    return resultado


@login_required
def folios_index(request):
    _exigir_consulta(request.user)
    registros = RegistroFolioCotizacion.objects.select_related(
        "cotizador", "registrado_por", "expediente", "cotizacion", "serie_folio"
    )
    q = request.GET.get("q", "").strip()[:120]
    origen = request.GET.get("origen", "").strip()
    estado = request.GET.get("estado", "").strip()
    cotizador = request.GET.get("cotizador", "").strip()
    fecha_desde = request.GET.get("fecha_desde", "").strip()
    fecha_hasta = request.GET.get("fecha_hasta", "").strip()

    if q:
        registros = registros.filter(
            Q(folio__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(cotizacion__asunto__icontains=q)
            | Q(cotizacion__folio__icontains=q)
            | Q(cotizador__username__icontains=q)
            | Q(cotizador__first_name__icontains=q)
            | Q(cotizador__last_name__icontains=q)
        )
    if origen in RegistroFolioCotizacion.Origen.values:
        registros = registros.filter(origen=origen)
    else:
        origen = ""
    if estado in RegistroFolioCotizacion.Estado.values:
        registros = registros.filter(estado=estado)
    else:
        estado = ""
    if cotizador.isdecimal() and len(cotizador) <= 12:
        registros = registros.filter(cotizador_id=int(cotizador))
    else:
        cotizador = ""
    try:
        desde = parse_date(fecha_desde)
        hasta = parse_date(fecha_hasta)
    except ValueError:
        desde = hasta = None
    if desde:
        registros = registros.filter(asignado_en__date__gte=desde)
    else:
        fecha_desde = ""
    if hasta:
        registros = registros.filter(asignado_en__date__lte=hasta)
    else:
        fecha_hasta = ""

    pagina = Paginator(registros.order_by("-asignado_en", "-pk"), 25).get_page(
        request.GET.get("page")
    )
    disponibilidad = _disponibilidad()
    cantidad_filtros_activos = sum(bool(valor) for valor in (
        q, origen, estado, cotizador, fecha_desde, fecha_hasta,
    ))
    return render(request, "ventas/folios/index.html", {
        "pagina": pagina,
        "q": q,
        "origen": origen,
        "estado": estado,
        "cotizador_id": cotizador,
        "fecha_desde": fecha_desde,
        "fecha_hasta": fecha_hasta,
        "origenes": RegistroFolioCotizacion.Origen.choices,
        "estados": RegistroFolioCotizacion.Estado.choices,
        "cotizadores": obtener_cotizadores_ventas(),
        "puede_administrar": usuario_tiene_permiso(
            request.user, "VENTAS", "administrar_folios"
        ),
        "disponibilidad": disponibilidad,
        "ultimos_folios_utilizados": _ultimos_folios_utilizados(),
        "cantidad_filtros_activos": cantidad_filtros_activos,
    })


@login_required
def folios_reservar_excel(request):
    _exigir_administracion(request.user)
    disponibilidad = _disponibilidad()
    form = ReservaFolioExcelForm(request.POST or None)
    if request.method == "POST":
        if not disponibilidad.get("disponible"):
            messages.error(request, "La serie comercial no esta lista para reservar folios.")
        elif form.is_valid():
            try:
                registro = reservar_folio_excel(
                    descripcion=form.cleaned_data["descripcion"],
                    cotizador=form.cleaned_data["cotizador"],
                    observaciones=form.cleaned_data["observaciones"],
                    usuario=request.user,
                )
            except (ErrorFolioCotizacion, ValidationError) as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request,
                    f"Folio {registro.folio} reservado. Anotalo tambien en la libreta.",
                )
                return redirect("ventas:folio_detalle", pk=registro.pk)
    return render(request, "ventas/folios/reservar.html", {
        "form": form,
        "disponibilidad": disponibilidad,
    })


@login_required
def folios_conciliar(request):
    _exigir_administracion(request.user)
    series = SerieFolioCotizacion.objects.order_by("clave")
    serie = None
    serie_id = request.POST.get("serie_id") or request.GET.get("serie")
    if serie_id:
        serie = get_object_or_404(SerieFolioCotizacion, pk=serie_id)
    elif series.count() == 1:
        serie = series.first()

    form = ConciliarSerieFolioForm(request.POST or None, serie=serie)
    diagnostico = None
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        accion = request.POST.get("accion")
        if accion == "diagnosticar":
            temporal = serie or SerieFolioCotizacion(
                clave=datos["clave"].strip().upper(),
                serie=datos["serie_codigo"].strip().upper(),
                sucursal=datos["sucursal"].strip().upper(),
                prefijo=datos["prefijo"].strip(),
                ancho_numerico=datos["ancho_numerico"],
                siguiente_consecutivo=datos["ultimo_consecutivo_protegido"] + 1,
            )
            diagnostico = diagnosticar_conciliacion_serie(
                temporal, datos["ultimo_consecutivo_protegido"]
            )
        elif accion == "confirmar":
            try:
                confirmada, diagnostico = confirmar_conciliacion_serie(
                    usuario=request.user,
                    serie_id=serie.pk if serie else None,
                    clave=datos["clave"],
                    serie_codigo=datos["serie_codigo"],
                    sucursal=datos["sucursal"],
                    prefijo=datos["prefijo"],
                    ancho_numerico=datos["ancho_numerico"],
                    ultimo_consecutivo_protegido=datos["ultimo_consecutivo_protegido"],
                    observaciones=datos["observaciones"],
                    confirmacion=datos["confirmacion"],
                )
            except (ErrorFolioCotizacion, ValidationError) as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request,
                    f"Conciliación de {confirmada.clave} confirmada. "
                    f"Siguiente folio: {confirmada.formar_folio(confirmada.siguiente_consecutivo)}.",
                )
                return redirect(f"{reverse('ventas:folios_conciliar')}?serie={confirmada.pk}&embed=1")
        else:
            form.add_error(None, "Selecciona una acción válida.")
    elif request.method == "GET" and serie:
        diagnostico = diagnosticar_conciliacion_serie(
            serie, serie.ultimo_consecutivo_protegido
        )

    historicos = (
        RegistroFolioCotizacion.objects.filter(
            serie_folio=serie,
            es_historico=True,
        ).select_related("cotizador", "registrado_por").order_by("-consecutivo")[:25]
        if serie else []
    )
    return render(request, "ventas/folios/conciliar.html", {
        "form": form,
        "series": series,
        "serie": serie,
        "diagnostico": diagnostico,
        "historicos": historicos,
    })


@login_required
def folio_detalle(request, pk):
    _exigir_consulta(request.user)
    registro = get_object_or_404(
        RegistroFolioCotizacion.objects.select_related(
            "cotizador", "registrado_por", "expediente", "cotizacion"
        ),
        pk=pk,
    )
    return render(request, "ventas/folios/detalle.html", {
        "registro": registro,
        "movimientos": registro.historial.select_related("actor").all(),
        "puede_administrar": usuario_tiene_permiso(
            request.user, "VENTAS", "administrar_folios"
        ),
        "reserva_excel": _estado_reserva_excel(registro),
        "puede_corregir": (
            registro.origen == RegistroFolioCotizacion.Origen.EXCEL_MANUAL
            and registro.estado != RegistroFolioCotizacion.Estado.CANCELADO
        ),
        "form_edicion": CorregirFolioExcelForm(initial={
            "descripcion": registro.descripcion,
            "cotizador": registro.cotizador_id,
            "observaciones": registro.observaciones,
        }),
        "form_cancelacion": CancelarReservaFolioForm(),
    })


@login_required
@require_POST
def folio_marcar_utilizado(request, pk):
    _exigir_administracion(request.user)
    registro = get_object_or_404(RegistroFolioCotizacion, pk=pk)
    if not _estado_reserva_excel(registro):
        messages.error(request, "Solo se pueden confirmar reservas Excel vigentes.")
        return redirect("ventas:folio_detalle", pk=pk)
    try:
        marcar_reserva_utilizada(pk, usuario=request.user)
    except (ErrorFolioCotizacion, ValidationError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Folio {registro.folio} marcado como utilizado.")
    return redirect("ventas:folio_detalle", pk=pk)


@login_required
@require_POST
def folio_cancelar(request, pk):
    _exigir_administracion(request.user)
    registro = get_object_or_404(RegistroFolioCotizacion, pk=pk)
    if not _estado_reserva_excel(registro):
        messages.error(request, "Solo se pueden cancelar reservas Excel vigentes.")
        return redirect("ventas:folio_detalle", pk=pk)
    form = CancelarReservaFolioForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Indica un motivo de cancelacion valido.")
        return redirect("ventas:folio_detalle", pk=pk)
    try:
        cancelar_folio(pk, usuario=request.user, observaciones=form.cleaned_data["motivo"])
    except (ErrorFolioCotizacion, ValidationError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Reserva {registro.folio} cancelada. No se reutilizara.")
    return redirect("ventas:folio_detalle", pk=pk)


@login_required
@require_POST
def folio_corregir(request, pk):
    _exigir_administracion(request.user)
    registro = get_object_or_404(RegistroFolioCotizacion, pk=pk)
    form = CorregirFolioExcelForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Revisa los datos de la correccion y el cotizador.")
        return redirect("ventas:folio_detalle", pk=pk)
    try:
        corregir_metadatos_folio_excel(
            registro.pk, usuario=request.user,
            descripcion=form.cleaned_data["descripcion"],
            cotizador=form.cleaned_data["cotizador"],
            observaciones=form.cleaned_data["observaciones"],
        )
    except (ErrorFolioCotizacion, ValidationError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Datos corregidos y registrados en el historial.")
    return redirect("ventas:folio_detalle", pk=pk)
