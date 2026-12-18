import uuid
import re
import unicodedata
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.core.paginator import Paginator
from django.db.models import (
    Count, DecimalField, Exists, F, OuterRef, Prefetch, Q, Sum, Value,
)
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.almacen.models import (
    AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, ProductoAlmacen,
    UbicacionAlmacen, UnidadMedidaAlmacen,
)
from apps.almacen.services.imagenes_productos import asignar_referencias_visuales

from .forms import (
    RevisionPartidaSolicitudForm, SolicitarValidacionAlcanceForm,
    SolicitudReabastecimientoForm,
)
from .models import PartidaSolicitudCompra, SolicitudCompra, ValidacionAlcanceCompra
from .services import ErrorSolicitudCompra, crear_solicitud_reabastecimiento, revisar_partida_solicitud


_CLASES_BUSQUEDA_SIN_ACENTOS = {
    "a": "[aáàäâãå]", "c": "[cç]", "e": "[eéèëê]",
    "i": "[iíìïî]", "n": "[nñ]", "o": "[oóòöôõ]", "u": "[uúùüû]",
}


def _patron_busqueda_sin_acentos(valor):
    normalizado = "".join(
        caracter for caracter in unicodedata.normalize("NFD", valor.casefold())
        if unicodedata.category(caracter) != "Mn"
    )
    return "".join(
        _CLASES_BUSQUEDA_SIN_ACENTOS.get(caracter, re.escape(caracter))
        for caracter in normalizado
    )


@login_required
@permiso_modulo_required("COMPRAS", "ver")
def index(request):
    from django.utils import timezone
    from django.db.models.functions import TruncMonth
    from .models import (OrdenCompra, SolicitudPagoCompra, PagoExternoCompra,
                         EnvioOrdenCompra, ValidacionAlcanceCompra,
                         SolicitudAutorizacionCompra, PresentacionCandidatosCompra)
    from apps.licitaciones.models import AdquisicionLicitacion
    from apps.licitaciones.services.pagos import ESTADOS_COMPRAS
    hoy = timezone.localdate()
    periodo = request.GET.get("periodo", "mes")
    if periodo not in ("mes", "anio", "todo"):
        periodo = "mes"
    inicio = hoy.replace(day=1) if periodo == "mes" else hoy.replace(month=1, day=1) if periodo == "anio" else None
    solicitudes = SolicitudCompra.objects.filter(activo=True)
    ordenes = OrdenCompra.objects.exclude(estado="CANCELADA")
    pagos = PagoExternoCompra.objects.filter(estado="REPORTADO", solicitud_pago__orden__in=ordenes)
    def periodo_qs(qs, campo):
        return qs.filter(**{campo+"__date__gte": inicio, campo+"__date__lte": hoy}) if inicio else qs
    recibidas = periodo_qs(solicitudes, "creado_en")
    oc_periodo = periodo_qs(ordenes, "creada_en")
    pagos_periodo = periodo_qs(pagos, "fecha_pago")
    revision = solicitudes.filter(estado__in=["RECIBIDA", "REVISION_PARCIAL"])
    alcance = ValidacionAlcanceCompra.objects.filter(solicitud__in=solicitudes, estado="PENDIENTE")
    historicas = SolicitudAutorizacionCompra.objects.filter(comparativo__solicitud__in=solicitudes, estado="PENDIENTE")
    candidatos = PresentacionCandidatosCompra.objects.filter(comparativo__solicitud__in=solicitudes, estado="PRESENTADA").filter(Q(adjudicacion__isnull=True)|Q(adjudicacion__estado="EN_PREPARACION"))
    solicitudes_pago = SolicitudPagoCompra.objects.filter(orden__in=ordenes)
    envios = EnvioOrdenCompra.objects.filter(orden__in=ordenes, estado="ENVIADO")
    resumen = recibidas.aggregate(total=Count("pk"), servicios=Count("pk", filter=Q(origen="SERVICIO")), reabastecimientos=Count("pk", filter=Q(origen="REABASTECIMIENTO")))
    monedas = sorted(set(oc_periodo.values_list("moneda",flat=True)) | set(pagos_periodo.values_list("moneda",flat=True)))
    moneda = request.GET.get("moneda", "MXN")
    if moneda not in monedas and monedas: moneda = monedas[0]
    oc = oc_periodo.filter(moneda=moneda)
    pp = pagos_periodo.filter(moneda=moneda)
    def total(qs, campo): return qs.aggregate(v=Sum(campo))["v"] or Decimal("0")
    def dinero(v): return f"{v:,.2f}"
    autorizadas = total(oc,"total_autorizado")
    reportadas = total(pp,"importe")
    serie = {}
    for qs,campo,valor,idx in [(oc,"creada_en","total_autorizado",0),(pp,"fecha_pago","importe",1)]:
        for r in qs.order_by().annotate(mes=TruncMonth(campo)).values("mes").annotate(v=Sum(valor)).order_by("mes"):
            serie.setdefault(r["mes"],[Decimal(0),Decimal(0)])[idx]=r["v"]
    filas = sorted(serie.items())[-12:]
    maximo = max([v for _,vs in filas for v in vs]+[Decimal(1)])
    tendencia = [(m.strftime("%m/%y"),dinero(v[0]),dinero(v[1]),int(v[0]*100/maximo),int(v[1]*100/maximo)) for m,v in filas]
    proveedores = [(r["proveedor__nombre"],dinero(r["v"])) for r in oc.order_by().values("proveedor__nombre").annotate(v=Sum("total_autorizado")).order_by("-v")[:5]]
    lic = AdquisicionLicitacion.objects.filter(estado__in=ESTADOS_COMPRAS).count()
    kpis = [("Solicitudes recibidas",resumen["total"],"inbox","solicitudes"),("Por revisar",revision.count(),"clipboard-check","solicitudes"),("Pendientes de Dirección",alcance.count()+historicas.count()+candidatos.count(),"shield-check","comparativos_compra"),("Órdenes no canceladas",ordenes.count(),"cart-check","ordenes"),("Solicitudes de pago pendientes",solicitudes_pago.filter(estado="PENDIENTE").count(),"wallet","ordenes"),("Envíos en tránsito",envios.count(),"truck","ordenes")]
    alertas = [("Solicitudes urgentes sin revisar",revision.filter(prioridad="URGENTE").count(),"solicitudes"),("Validaciones de alcance pendientes",alcance.count(),"solicitudes"),("Autorizaciones históricas pendientes",historicas.count(),"comparativos_compra"),("Presentaciones pendientes de resolución",candidatos.count(),"comparativos_compra"),("Pagos devueltos",solicitudes_pago.filter(estado="DEVUELTA").count(),"ordenes"),("Envíos con fecha estimada vencida",envios.filter(entrega_estimada__lt=hoy).count(),"ordenes")]
    entregas = envios.filter(entrega_estimada__isnull=False).select_related("orden__proveedor").order_by("entrega_estimada","pk")[:8]
    recientes = recibidas.select_related("solicitada_por").order_by("-creado_en")[:8]
    porcentaje = round(100*resumen["servicios"]/resumen["total"]) if resumen["total"] else 0
    return render(request,"compras/index.html",locals())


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
    categoria = (request.GET.get("categoria") or "").strip()
    rack = (request.GET.get("rack") or "").strip()
    almacen_id = (request.GET.get("almacen") or "").strip()
    solo_stock_bajo = (request.GET.get("stock_bajo") or "").lower() in {
        "1", "true", "si",
    }
    almacen = None
    if almacen_id:
        almacen = get_object_or_404(AlmacenFisico, pk=almacen_id, activo=True)

    decimal_stock = DecimalField(max_digits=18, decimal_places=3)
    consulta = ProductoAlmacen.objects.filter(activo=True).select_related(
        "categoria", "unidad",
    )
    if termino:
        for token in termino.split():
            patron = _patron_busqueda_sin_acentos(token)
            consulta = consulta.filter(
                Q(codigo__iregex=patron)
                | Q(nombre__iregex=patron)
                | Q(descripcion__iregex=patron)
                | Q(marca__iregex=patron)
                | Q(modelo__iregex=patron)
                | Q(numero_parte__iregex=patron)
                | Q(codigo_barras__iregex=patron)
                | Q(sku__iregex=patron)
            )
    if categoria:
        consulta = consulta.filter(categoria_id=categoria, categoria__activo=True)

    existencias_modal = ExistenciaAlmacen.objects.filter(
        activo=True,
        ubicacion__activo=True,
        ubicacion__almacen__activo=True,
    ).select_related("ubicacion", "ubicacion__almacen")

    if almacen:
        filtro_existencia = Q(
            existencias__activo=True,
            existencias__ubicacion__activo=True,
            existencias__ubicacion__almacen=almacen,
        )
        consulta = consulta.annotate(
            existencia_almacen=Coalesce(
                Sum("existencias__cantidad_disponible", filter=filtro_existencia),
                Value(Decimal("0.000")),
                output_field=decimal_stock,
            )
        )
        existencias_modal = existencias_modal.filter(ubicacion__almacen=almacen)
    else:
        consulta = consulta.annotate(
            existencia_almacen=Value(None, output_field=decimal_stock)
        )

    if rack:
        posiciones_rack = ExistenciaAlmacen.objects.filter(
            producto_id=OuterRef("pk"),
            activo=True,
            ubicacion__activo=True,
            ubicacion__rack=rack,
        )
        if almacen:
            posiciones_rack = posiciones_rack.filter(ubicacion__almacen=almacen)
        consulta = consulta.annotate(
            coincide_rack=Exists(posiciones_rack)
        ).filter(coincide_rack=True)

    requiere_almacen = solo_stock_bajo and almacen is None
    if solo_stock_bajo:
        if almacen:
            consulta = consulta.filter(
                stock_minimo__gt=0,
                existencia_almacen__lt=F("stock_minimo"),
            )
        else:
            consulta = consulta.none()

    consulta = consulta.prefetch_related(
        Prefetch("existencias", queryset=existencias_modal, to_attr="existencias_modal")
    ).order_by("codigo", "pk")
    pagina = Paginator(consulta, 24).get_page(request.GET.get("page"))

    resultados = []
    for producto in pagina.object_list:
        disponible = producto.existencia_almacen
        minimo = producto.stock_minimo or Decimal("0")
        minimo_configurado = minimo > 0
        bajo_minimo = bool(
            almacen and minimo_configurado and disponible is not None
            and disponible < minimo
        )
        if almacen is None:
            estado_stock = "SIN_ALMACEN"
        elif disponible <= 0:
            estado_stock = "SIN_EXISTENCIAS"
        elif bajo_minimo:
            estado_stock = "BAJO_MINIMO"
        else:
            estado_stock = "DISPONIBLE"
        ubicaciones = sorted({
            existencia.ubicacion.nombre
            for existencia in producto.existencias_modal
            if existencia.ubicacion_id
        })
        racks = sorted({
            existencia.ubicacion.rack
            for existencia in producto.existencias_modal
            if existencia.ubicacion_id and existencia.ubicacion.rack
        })
        resultados.append({
            "id": producto.pk,
            "codigo": producto.codigo,
            "nombre": producto.nombre,
            "descripcion": producto.descripcion or "",
            "marca": producto.marca or "",
            "modelo": producto.modelo or "",
            "numero_parte": producto.numero_parte or "",
            "categoria": producto.categoria.nombre,
            "categoria_id": producto.categoria_id,
            "unidad_id": producto.unidad_id,
            "unidad": producto.unidad.clave,
            "existencia": str(disponible) if disponible is not None else None,
            "stock_minimo": str(minimo),
            "minimo_configurado": minimo_configurado,
            "bajo_minimo": bajo_minimo,
            "estado_stock": estado_stock,
            "ubicaciones": ubicaciones,
            "racks": racks,
            "imagen": producto.imagen_url_protegida or "",
        })

    ubicaciones_filtro = UbicacionAlmacen.objects.filter(
        activo=True,
        almacen__activo=True,
    )
    if almacen:
        ubicaciones_filtro = ubicaciones_filtro.filter(almacen=almacen)
    racks_disponibles = list(
        ubicaciones_filtro.exclude(rack__isnull=True).exclude(rack="")
        .order_by("rack").values_list("rack", flat=True).distinct()
    )
    return JsonResponse({
        "resultados": resultados,
        "paginacion": {
            "pagina": pagina.number,
            "paginas": pagina.paginator.num_pages,
            "total": pagina.paginator.count,
            "tiene_anterior": pagina.has_previous(),
            "tiene_siguiente": pagina.has_next(),
        },
        "filtros": {
            "categorias": list(
                CategoriaAlmacen.objects.filter(activo=True).order_by("nombre")
                .values("id", "nombre")
            ),
            "almacenes": [
                {"id": item.pk, "nombre": str(item)}
                for item in AlmacenFisico.objects.filter(activo=True).order_by(
                    "empresa", "nombre"
                )
            ],
            "racks": racks_disponibles,
        },
        "requiere_almacen": requiere_almacen,
    })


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
