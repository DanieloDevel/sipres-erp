from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
import uuid
from urllib.parse import urlencode

from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.db import transaction
from django.db.models import Case, IntegerField, OuterRef, Q, Subquery, Value, When
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from weasyprint import HTML

from apps.core.navigation import build_navigation_context
from .services.recursos_pdf import crear_url_fetcher_finanzas
from apps.sistema.decorators import permiso_modulo_required

from apps.ventas.models import ClaveSAT, Cliente, ClienteFiscal, Cotizacion, UnidadSAT, CatalogoClaveSAT

from .forms import (
    ConfiguracionFiscalEmisorForm,
    EmisorFiscalForm,
    LoteCatalogoSATForm,
    PrefacturaBorradorForm,
    PrefacturaConceptoFormSet,
    VersionFiscalReceptorForm,
)
from .models import (
    ConfiguracionFiscalEmisor,
    EmisorFiscal,
    ClasificacionFiscalCotizacion,
    LoteCatalogoSAT,
    RegistroCatalogoSATStaging,
    Prefactura,
    VersionDatosFiscalesCliente,
)
from .permissions import ACCION_VER, MODULO_FINANZAS
from .services.unidades_prefactura import unidades_para_prefactura
from .services.emisores import (
    activar_configuracion, crear_configuracion, desactivar_emisor,
    editar_configuracion, guardar_emisor, puede_administrar_configuracion,
    puede_administrar_emisores,
)
from .services.permisos_prefacturas import (
    puede_crear_prefactura,
    puede_editar_prefactura,
    puede_gestionar_datos_receptor,
    puede_aprobar_clasificacion_fiscal,
    puede_preparar_clasificacion_fiscal,
)
from .services.prefacturas import (
    actualizar_prefactura_borrador,
    actualizar_prefactura_vinculada,
    crear_prefactura_independiente,
    configuraciones_vigentes_para_prefactura,
    prefacturas_visibles_para,
)
from .services.cotizaciones_facturables import cotizaciones_para_seleccion_prefactura
from .services.receptores import versionar_datos_fiscales_cliente
from .services.formato_pdf_facturacion import documento_borrador, documento_prefactura
from .services.condiciones_pago import contexto_condiciones, desde_post, etiqueta
from .services.prefacturas import actualizar_condiciones_pago
from .services.catalogos_sat import (
    aprobar_lote,
    cargar_lote,
    promover_lote_sin_activar,
    validar_lote,
)
from .services.clasificacion_fiscal import aprobar_clasificacion, guardar_asignaciones


def _contexto(request, title, *, section="emisores", section_label="Emisores fiscales",
              section_url=None, tab_id="finanzas-emisores", parent_label="", parent_url=""):
    return build_navigation_context(
        module="finanzas", section=section, title=title,
        canonical_url=request.get_full_path(), tab_id=tab_id,
        module_label="Área Contable", module_url=reverse("finanzas:index"),
        section_label=section_label,
        section_url=section_url or reverse("finanzas:emisores"),
        parent_label=parent_label, parent_url=parent_url,
    )


def _contexto_selector_prefactura(usuario, puede_crear):
    if not puede_crear:
        return {
            "emisores_para_prefactura": (),
            "cotizaciones_para_prefactura": (),
        }
    return {
        "emisores_para_prefactura": configuraciones_vigentes_para_prefactura(),
        "cotizaciones_para_prefactura": cotizaciones_para_seleccion_prefactura(usuario),
        "clave_idempotencia_vinculada": uuid.uuid4(),
    }


def _receptores_fiscales_para_formulario(form):
    """Datos de presentación de las versiones vigentes ya elegibles en el form."""
    clientes = form.fields["cliente"].queryset
    regimenes = dict(ClienteFiscal.RegimenFiscal.choices)
    versiones = VersionDatosFiscalesCliente.objects.filter(
        cliente__in=clientes,
        vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE,
    ).values(
        "cliente_id",
        "version",
        "rfc",
        "razon_social",
        "regimen_fiscal",
        "codigo_postal_fiscal",
        "correo_facturacion",
        "domicilio_fiscal",
    )
    return {
        str(version["cliente_id"]): {
            "version": version["version"],
            "rfc": version["rfc"],
            "razon_social": version["razon_social"],
            "regimen_fiscal": regimenes.get(
                version["regimen_fiscal"], version["regimen_fiscal"]
            ),
            "codigo_postal_fiscal": version["codigo_postal_fiscal"],
            "correo_facturacion": version["correo_facturacion"] or "—",
            "domicilio_fiscal": version["domicilio_fiscal"] or "—",
        }
        for version in versiones
    }


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def index(request, *, bandeja=False):
    """Bandeja única de documentos preliminares, dentro del alcance autorizado."""
    url_indice = reverse("finanzas:index")
    navigation_context = build_navigation_context(
        module="finanzas",
        section="prefacturas" if bandeja else "dashboard",
        title="Documentos fiscales" if bandeja else "Dashboard de Facturación",
        canonical_url=request.get_full_path(),
        tab_id="finanzas-documentos" if bandeja else "finanzas-dashboard",
        module_label="Facturación",
        module_url=url_indice,
    )
    puede_crear = puede_crear_prefactura(request.user)
    selector = _contexto_selector_prefactura(request.user, puede_crear)
    from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
    # Reutilizar las mismas reglas de visibilidad de la antigua bandeja.
    from .models import PreparacionPrefacturaVinculada
    from .services.preparacion_vinculada import preparaciones_con_estado, motivo_preparacion_obsoleta
    items = list(prefacturas_visibles_para(request.user))
    preparaciones = list(preparaciones_con_estado(PreparacionPrefacturaVinculada.objects.filter(
        responsable=request.user, prefactura_final__isnull=True,
        cotizacion__expediente__cotizador_responsable=request.user,
    )).select_related("cotizacion__cliente", "configuracion_emisor__emisor", "responsable")) if puede_crear else []
    documentos = ([{"tipo": "prefactura", "item": item, "fecha": item.actualizada_en}
                   for item in items] +
                  [{"tipo": "preparacion", "item": item, "fecha": item.actualizada_en,
                    "motivo_obsoleta": motivo_preparacion_obsoleta(item)}
                   for item in preparaciones])
    documentos.sort(key=lambda fila: (fila["fecha"], fila["item"].pk), reverse=True)
    origenes = {"COTIZACION": 0, "INDEPENDIENTE": 0, "LICITACION": 0}
    emisores = {}
    importes = {}
    for item in items:
        origenes[item.expediente.origen] = origenes.get(item.expediente.origen, 0) + 1
        emisores[item.emisor.alias] = emisores.get(item.emisor.alias, 0) + 1
        importes[item.moneda] = importes.get(item.moneda, 0) + item.total
    return render(
        request,
        "finanzas/documentos.html" if bandeja else "finanzas/index.html",
        {
            "navigation_context": navigation_context,
            "puede_crear_prefactura": puede_crear,
            "documentos": documentos if bandeja else documentos[:5],
            "total_prefacturas": len(items),
            "origenes": origenes,
            "emisores_resumen": sorted(emisores.items(), key=lambda x: (-x[1], x[0])),
            "importes": sorted(importes.items()),
            "listas_revision": sum(bool(item.lista_revision) for item in items),
            "preparaciones_vigentes": sum(fila["tipo"] == "preparacion" and not fila.get("motivo_obsoleta") for fila in documentos),
            "cotizaciones_disponibles": sum(e.puede_seleccionarse for e in selector["cotizaciones_para_prefactura"]),
            "puede_licitaciones_finanzas": acceso_finanzas_licitacion(request.user),
            "total_borradores": sum(not fila.get("motivo_obsoleta") for fila in documentos),
            "total_obsoletas": sum(bool(fila.get("motivo_obsoleta")) for fila in documentos),
            "puede_editar": puede_editar_prefactura(request.user),
            "puede_gestionar_receptor": puede_gestionar_datos_receptor(request.user),
            "puede_preparar_clasificacion": puede_preparar_clasificacion_fiscal(request.user),
            "puede_administrar_catalogos": puede_administrar_configuracion(request.user),
            **selector,
        },
    )


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def emisores(request):
    items = EmisorFiscal.objects.select_related("empresa").prefetch_related("configuraciones")
    return render(request, "finanzas/emisores/lista.html", {
        "emisores": items,
        "puede_administrar": puede_administrar_emisores(request.user),
        "navigation_context": _contexto(request, "Emisores fiscales"),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def emisor_detalle(request, pk):
    emisor = get_object_or_404(
        EmisorFiscal.objects.select_related("empresa").prefetch_related("configuraciones__historial"), pk=pk,
    )
    return render(request, "finanzas/emisores/detalle.html", {
        "emisor": emisor,
        "puede_administrar_emisor": puede_administrar_emisores(request.user),
        "puede_administrar_configuracion": puede_administrar_configuracion(request.user),
        "navigation_context": _contexto(request, emisor.alias),
    })


def _procesar_emisor(request, instancia=None):
    if not puede_administrar_emisores(request.user):
        raise PermissionDenied
    form = EmisorFiscalForm(request.POST or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        try:
            emisor = guardar_emisor(actor=request.user, instancia=instancia, datos=form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "El emisor fiscal se guardó correctamente.")
            return redirect("finanzas:emisor_detalle", pk=emisor.pk)
    titulo = "Editar emisor fiscal" if instancia else "Registrar emisor fiscal"
    return render(request, "finanzas/emisores/formulario.html", {
        "form": form, "titulo": titulo, "emisor": instancia,
        "navigation_context": _contexto(request, titulo),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def emisor_nuevo(request):
    return _procesar_emisor(request)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def emisor_editar(request, pk):
    return _procesar_emisor(request, get_object_or_404(EmisorFiscal, pk=pk))


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def emisor_desactivar(request, pk):
    desactivar_emisor(actor=request.user, emisor_id=pk)
    messages.success(request, "El emisor quedó desactivado sin eliminar su historial.")
    return redirect("finanzas:emisor_detalle", pk=pk)


def _procesar_configuracion(request, emisor, instancia=None):
    if not puede_administrar_configuracion(request.user):
        raise PermissionDenied
    form = ConfiguracionFiscalEmisorForm(request.POST or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        try:
            if instancia:
                config = editar_configuracion(actor=request.user, configuracion_id=instancia.pk,
                                               datos=form.cleaned_data)
            else:
                config = crear_configuracion(actor=request.user, emisor_id=emisor.pk,
                                              datos=form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"La configuración v{config.version} se guardó como borrador.")
            return redirect("finanzas:emisor_detalle", pk=emisor.pk)
    titulo = "Editar configuración fiscal" if instancia else "Nueva versión de configuración"
    return render(request, "finanzas/emisores/formulario.html", {
        "form": form, "titulo": titulo, "emisor": emisor,
        "navigation_context": _contexto(request, titulo, parent_label=emisor.alias,
                                         parent_url=reverse("finanzas:emisor_detalle", args=(emisor.pk,))),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def configuracion_nueva(request, emisor_pk):
    return _procesar_configuracion(request, get_object_or_404(EmisorFiscal, pk=emisor_pk))


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def configuracion_editar(request, pk):
    config = get_object_or_404(ConfiguracionFiscalEmisor.objects.select_related("emisor"), pk=pk)
    return _procesar_configuracion(request, config.emisor, config)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def configuracion_activar(request, pk):
    config_base = get_object_or_404(ConfiguracionFiscalEmisor, pk=pk)
    try:
        config = activar_configuracion(actor=request.user, configuracion_id=pk)
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
        return redirect("finanzas:emisor_detalle", pk=config_base.emisor_id)
    messages.success(request, f"La configuración v{config.version} quedó vigente.")
    return redirect("finanzas:emisor_detalle", pk=config.emisor_id)


def _contexto_prefacturas(request, title, *, parent_label="", parent_url=""):
    return _contexto(
        request,
        title,
        section="prefacturas",
        section_label="Finanzas",
        section_url=reverse("finanzas:index"),
        tab_id="finanzas-prefacturas",
        parent_label=parent_label,
        parent_url=parent_url,
    )


def _conceptos_iniciales(prefactura):
    if not prefactura:
        return None
    return [
        {
            "descripcion": concepto.descripcion,
            "clave_sat_catalogo": concepto.clave_sat_catalogo_id,
            "unidad_sat_catalogo": concepto.unidad_sat_catalogo_id,
            "cantidad": concepto.cantidad,
            "valor_unitario": concepto.valor_unitario,
            "tratamiento_fiscal": concepto.tratamiento_fiscal,
        }
        for concepto in prefactura.conceptos.select_related(
            "clave_sat_catalogo", "unidad_sat_catalogo"
        ).order_by("numero")
    ]


def _datos_conceptos(formset):
    return [
        {
            "descripcion": item["descripcion"],
            "descripcion_origen": item["descripcion"],
            "clave_sat_catalogo_id": item["clave_sat_catalogo"].pk,
            "codigo_clave_sat": item["clave_sat_catalogo"].clave if item["clave_sat_catalogo"].pk is None else None,
            "unidad_sat_catalogo_id": item["unidad_sat_catalogo"].pk,
            "cantidad": item["cantidad"],
            "valor_unitario": item["valor_unitario"],
            "tratamiento_fiscal": item["tratamiento_fiscal"],
        }
        for item in formset.cleaned_data
        if item and not item.get("DELETE")
    ]


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def buscar_claves_sat(request):
    """Autocompletado ligero de claves activas, sin exponer el catálogo completo."""
    if not (puede_crear_prefactura(request.user) or puede_editar_prefactura(request.user)):
        raise PermissionDenied("No cuentas con acceso a la captura fiscal.")

    termino = str(request.GET.get("q", "")).strip()
    if len(termino) < 2 or len(termino) > 80:
        return JsonResponse({"results": []})

    if request.GET.get("origen") in ("independiente", "vinculada"):
        from .services.clave_sat_independiente import catalogo_vigente
        catalogo = catalogo_vigente(vinculado=request.GET.get("origen") == "vinculada")
        coincidencias = list(catalogo.filter(
            Q(clave__istartswith=termino) | Q(descripcion__icontains=termino)
        ).annotate(_orden=Case(
            When(clave__iexact=termino, then=Value(0)),
            When(clave__istartswith=termino, then=Value(1)),
            When(descripcion__istartswith=termino, then=Value(2)),
            default=Value(3), output_field=IntegerField(),
        )).order_by("_orden", "clave").values("clave", "descripcion")[:12])
        resultados = coincidencias
        if request.GET.get("modo") == "inteligente" and not termino.isdigit():
            from apps.ventas.services.sat_catalog_search import CARPETA_INDICE, buscar_claves_sat_local
            indice_disponible = all((CARPETA_INDICE / n).is_file() for n in ("embeddings.npy", "catalogo_ids.npy"))
            candidatos = buscar_claves_sat_local(termino, limite=30,
                descripcion=str(request.GET.get("descripcion", ""))[:2000], usar_semantica=indice_disponible)
            oficiales = {c.clave: c.descripcion for c in catalogo.filter(clave__in=[x["clave"] for x in candidatos])}
            resultados = [{"clave": x["clave"], "descripcion": oficiales[x["clave"]], "motivo": x.get("motivo", "")}
                          for x in candidatos if x["clave"] in oficiales]
            vistos = {x["clave"] for x in resultados}
            resultados = (resultados + [x for x in coincidencias if x["clave"] not in vistos])[:30]
        # El identificador es un token de catálogo, no una PK ni una activación.
        resultados = [{**x, "id": "sat:" + x["clave"]} for x in resultados]
        respuesta = JsonResponse({"results": resultados, "consulta": None})
        respuesta["Cache-Control"] = "no-store"
        return respuesta

    coincidencias = (
        ClaveSAT.objects.filter(activo=True)
        .filter(Q(clave__istartswith=termino) | Q(descripcion__icontains=termino))
        .annotate(
            _orden=Case(
                When(clave__iexact=termino, then=Value(0)),
                When(clave__istartswith=termino, then=Value(1)),
                When(descripcion__istartswith=termino, then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        )
        .order_by("_orden", "clave")
        .values("id", "clave", "descripcion")[:12]
    )
    resultados = list(coincidencias)
    if request.GET.get("modo") == "inteligente" and not termino.isdigit():
        # Reutilizar el motor de Ventas, sin cambiar permisos ni activar claves.
        # El índice no siempre existe en el laboratorio: texto y aprendizaje
        # deben funcionar también sin embeddings.
        from apps.ventas.services.sat_catalog_search import (
            CARPETA_INDICE, buscar_claves_sat_local,
        )
        indice_disponible = all(
            (CARPETA_INDICE / nombre).is_file()
            for nombre in ("embeddings.npy", "catalogo_ids.npy")
        )
        candidatos = buscar_claves_sat_local(
            termino, limite=30,
            descripcion=str(request.GET.get("descripcion", ""))[:2000],
            usar_semantica=indice_disponible,
        )
        codigos = [item["clave"] for item in candidatos]
        hoy = timezone.localdate()
        vigentes = set(CatalogoClaveSAT.objects.filter(
            clave__in=codigos, activo=True,
        ).filter(
            Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy),
            Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy),
        ).values_list("clave", flat=True))
        operativas = {item["clave"]: item for item in ClaveSAT.objects.filter(
            clave__in=codigos, activo=True,
        ).values("id", "clave", "descripcion")}
        # Las sugerencias no habilitadas se muestran solo como referencia.
        inteligentes = []
        for item in candidatos:
            codigo = item["clave"]
            if codigo not in vigentes:
                continue
            operativa = operativas.get(codigo)
            inteligentes.append({
                "id": operativa["id"] if operativa else None,
                "clave": codigo,
                "descripcion": item["descripcion"],
                "motivo": item.get("motivo", ""),
            })
        vistos = {item["clave"] for item in inteligentes}
        resultados = (inteligentes + [item for item in resultados
                       if item["clave"] not in vistos])[:30]
    # Consulta informativa del catálogo amplio, sin habilitar una clave
    # ni sustituir la aprobación fiscal del concepto.
    consulta = None
    if termino.isascii() and termino.isdigit() and len(termino) == 8:
        hoy = timezone.localdate()
        catalogada = CatalogoClaveSAT.objects.filter(
            clave=termino, activo=True,
        ).filter(
            Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy),
            Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy),
        ).values("clave", "descripcion").first()
        if catalogada:
            consulta = {**catalogada, "habilitada": any(
                item["clave"] == termino for item in resultados
            )}
    respuesta = JsonResponse({"results": resultados, "consulta": consulta})
    respuesta["Cache-Control"] = "no-store"
    return respuesta


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def prefacturas(request):
    return index(request, bandeja=True)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def catalogos_sat(request):
    if not puede_administrar_configuracion(request.user):
        raise PermissionDenied("No cuentas con permiso para administrar catálogos fiscales.")
    form = LoteCatalogoSATForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            lote = cargar_lote(actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "El archivo quedó en staging; todavía no modifica catálogos operativos.")
            return redirect("finanzas:catalogo_sat_detalle", pk=lote.pk)
    return render(request, "finanzas/catalogos_sat/lista.html", {
        "form": form,
        "lotes": LoteCatalogoSAT.objects.select_related(
            "cargado_por", "validado_por", "aprobado_por", "promovido_por"
        ),
        "navigation_context": _contexto_prefacturas(request, "Catálogos SAT"),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def catalogo_sat_detalle(request, pk):
    if not puede_administrar_configuracion(request.user):
        raise PermissionDenied
    lote = get_object_or_404(LoteCatalogoSAT, pk=pk)
    busqueda = " ".join(str(request.GET.get("q") or "").split())[:100]
    registros = lote.registros.all()
    if busqueda:
        registros = registros.filter(
            Q(clave__icontains=busqueda) | Q(descripcion__icontains=busqueda)
        )
    pagina = Paginator(registros.order_by("numero_fila"), 50).get_page(
        request.GET.get("pagina")
    )
    return render(request, "finanzas/catalogos_sat/detalle.html", {
        "lote": lote,
        "muestra": pagina.object_list,
        "pagina": pagina,
        "busqueda": busqueda,
        "total_lote": lote.registros.count(),
        "navigation_context": _contexto_prefacturas(request, "Detalle de catálogo SAT"),
    })


def _accion_lote(request, pk, servicio, mensaje):
    if not puede_administrar_configuracion(request.user):
        raise PermissionDenied
    try:
        lote = servicio(actor=request.user, lote_id=pk)
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, mensaje)
    return redirect("finanzas:catalogo_sat_detalle", pk=pk)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def catalogo_sat_validar(request, pk):
    return _accion_lote(request, pk, validar_lote, "El lote fue validado y ya muestra sus diferencias.")


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def catalogo_sat_aprobar(request, pk):
    return _accion_lote(request, pk, aprobar_lote, "El lote fue aprobado; aún no se promovió ni activó ninguna clave.")


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def catalogo_sat_promover(request, pk):
    return _accion_lote(
        request, pk, promover_lote_sin_activar,
        "Las claves faltantes se crearon inactivas; las existentes no fueron reemplazadas.",
    )


def _ultimas_cotizaciones_aceptadas():
    ultima_pk = Cotizacion.objects.filter(consecutivo=OuterRef("consecutivo")).order_by(
        "-version", "-pk"
    ).values("pk")[:1]
    return Cotizacion.objects.filter(
        pk=Subquery(ultima_pk), activo=True, estado=Cotizacion.EstadoCotizacion.ACEPTADA
    ).select_related("cliente", "expediente", "clasificacion_fiscal").order_by("-actualizado_en")


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def clasificaciones_fiscales(request):
    if not puede_preparar_clasificacion_fiscal(request.user):
        raise PermissionDenied
    return render(request, "finanzas/clasificaciones/lista.html", {
        "cotizaciones": _ultimas_cotizaciones_aceptadas(),
        "navigation_context": _contexto_prefacturas(request, "Preparación fiscal"),
    })



def _sugerencias_desde_cotizacion(detalles):
    """Consulta en bloque: datos comerciales originales, sin registrar asignaciones.

    Las descripciones de CatalogoClaveSAT son de referencia; una clave únicamente
    puede precargarse como selección si ClaveSAT/UnidadSAT están activas Y
    respaldadas por registros vigentes de lotes oficiales aprobados.
    """
    codigos_clave = {str(d.clave_sat).strip() for d in detalles if d.clave_sat and str(d.clave_sat).strip()}
    codigos_unidad = {str(d.unidad_sat).strip() for d in detalles if d.unidad_sat and str(d.unidad_sat).strip()}
    descripciones = {
        item["clave"]: item["descripcion"] for item in
        CatalogoClaveSAT.objects.filter(clave__in=codigos_clave).values("clave", "descripcion")
    } if codigos_clave else {}

    hoy = timezone.localdate()
    estados_validos = (LoteCatalogoSAT.Estado.APROBADO, LoteCatalogoSAT.Estado.PROMOVIDO)

    def opciones_vigentes(tipo, codigos, modelo):
        if not codigos:
            return {}
        operativas = {
            obj.clave: obj for obj in modelo.objects.filter(activo=True, clave__in=codigos)
        }
        if not operativas:
            return {}
        vigentes = RegistroCatalogoSATStaging.objects.filter(
            lote__tipo=tipo, lote__estado__in=estados_validos,
            clave__in=set(operativas), valido=True,
        ).filter(
            Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy),
            Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy),
        ).select_related("lote").order_by("-lote__fecha_publicacion", "-lote_id", "pk")
        opciones = {}
        for registro in vigentes:
            if registro.clave not in opciones:
                operativa = operativas[registro.clave]
                opciones[registro.clave] = {
                    "id": operativa.pk, "clave": operativa.clave,
                    "descripcion": operativa.descripcion,
                    "lote_id": registro.lote_id,
                    "version": registro.lote.version_fuente,
                }
        return opciones

    claves_validas = opciones_vigentes(
        LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, codigos_clave, ClaveSAT
    )
    unidades_validas = opciones_vigentes(
        LoteCatalogoSAT.Tipo.CLAVE_UNIDAD, codigos_unidad, UnidadSAT
    )
    salida = {}
    for detalle in detalles:
        codigo = str(detalle.clave_sat or "").strip()
        unidad = str(detalle.unidad_sat or "").strip()
        salida[detalle.pk] = {
            "clave_origen": codigo,
            "clave_descripcion_consulta": descripciones.get(codigo, ""),
            "unidad_origen": unidad,
            "clave_validada": claves_validas.get(codigo),
            "unidad_validada": unidades_validas.get(unidad),
        }
    return salida


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def clasificacion_fiscal_detalle(request, cotizacion_pk):
    if not puede_preparar_clasificacion_fiscal(request.user):
        raise PermissionDenied
    # El acceso directo debe respetar el mismo alcance que la bandeja fiscal.
    cotizacion = get_object_or_404(_ultimas_cotizaciones_aceptadas(), pk=cotizacion_pk)
    detalles = list(cotizacion.detalles.filter(activo=True).order_by("partida", "pk"))
    # Propuestas de solo lectura de la cotización comercial.
    origen = _sugerencias_desde_cotizacion(detalles)
    if request.method == "POST":
        try:
            accion = request.POST.get("accion")
            if accion not in {"guardar", "aprobar"}:
                raise ValidationError("Acción de clasificación no reconocida.")
            asignaciones = {}
            for detalle in detalles:
                valores = {
                    "clave_sat_id": request.POST.get(f"clave_sat_{detalle.pk}"),
                    "unidad_sat_id": request.POST.get(f"unidad_sat_{detalle.pk}"),
                    "lote_clave_id": request.POST.get(f"lote_clave_{detalle.pk}"),
                    "lote_unidad_id": request.POST.get(f"lote_unidad_{detalle.pk}"),
                }
                if any(valores.values()):
                    if not all(valores.values()):
                        # Clave precargada desde Ventas: propuesta, no asignación.
                        propuesta = origen[detalle.pk]["clave_validada"]
                        if (
                            propuesta
                            and str(valores["clave_sat_id"] or "") == str(propuesta["id"])
                            and str(valores["lote_clave_id"] or "") == str(propuesta["lote_id"])
                            and not valores["unidad_sat_id"]
                            and not valores["lote_unidad_id"]
                        ):
                            continue
                        raise ValidationError(
                            f"Completa clave, unidad y procedencia de la partida {detalle.partida}."
                        )
                    asignaciones[detalle.pk] = valores
            # Guardar y aprobar son una única operación atómica; si falla
            # la aprobación no se persiste una selección parcial inesperada.
            with transaction.atomic():
                if asignaciones:
                    guardar_asignaciones(
                        actor=request.user, cotizacion_id=cotizacion.pk,
                        asignaciones=asignaciones,
                    )
                if accion == "aprobar":
                    aprobar_clasificacion(actor=request.user, cotizacion_id=cotizacion.pk)
            if accion == "aprobar":
                messages.success(request, "La clasificación fiscal quedó aprobada e inmutable para esta versión.")
            else:
                messages.success(request, "Los avances fiscales se guardaron sin alterar la cotización comercial.")
        except (ValidationError, ValueError, TypeError) as exc:
            messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
        else:
            return redirect("finanzas:clasificacion_fiscal_detalle", cotizacion_pk=cotizacion.pk)
    clasificacion = ClasificacionFiscalCotizacion.objects.filter(cotizacion=cotizacion).first()
    asignaciones = {
        item.detalle_id: item
        for item in (
            clasificacion.asignaciones.select_related(
                "clave_sat", "unidad_sat", "lote_clave", "lote_unidad"
            ) if clasificacion else ()
        )
    }
    # Reutilizar las claves capturadas por Ventas, pero sin modificar la cotización
    # ni crear asignaciones fiscales al abrir la página.
    filas = [
        {"detalle": detalle, "asignacion": asignaciones.get(detalle.pk),
         "origen": origen[detalle.pk]}
        for detalle in detalles
    ]
    completas = len(asignaciones)
    return render(request, "finanzas/clasificaciones/detalle.html", {
        "cotizacion": cotizacion, "clasificacion": clasificacion, "filas": filas,
        "completas": completas, "pendientes": max(len(detalles) - completas, 0),
        "puede_aprobar": puede_aprobar_clasificacion_fiscal(request.user),
        "navigation_context": _contexto_prefacturas(request, "Clasificación fiscal"),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def buscar_catalogo_fiscal(request):
    if not puede_preparar_clasificacion_fiscal(request.user):
        raise PermissionDenied
    tipo = request.GET.get("tipo")
    termino = " ".join(str(request.GET.get("q") or "").split())[:120]
    if tipo == LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV:
        modelo = ClaveSAT
    elif tipo == LoteCatalogoSAT.Tipo.CLAVE_UNIDAD:
        modelo = UnidadSAT
    else:
        raise Http404
    if not termino or len(termino) < 2:
        return JsonResponse({"results": []})
    hoy = timezone.localdate()
    registros = RegistroCatalogoSATStaging.objects.filter(
        clave=OuterRef("clave"), valido=True, lote__tipo=tipo,
        lote__estado__in=(LoteCatalogoSAT.Estado.APROBADO, LoteCatalogoSAT.Estado.PROMOVIDO),
    ).filter(
        Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy),
        Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy),
    ).order_by("-lote__fecha_publicacion", "-lote_id")
    consulta = modelo.objects.filter(activo=True).filter(
        Q(clave__istartswith=termino) | Q(descripcion__icontains=termino)
    ).annotate(
        lote_aprobado_id=Subquery(registros.values("lote_id")[:1]),
        lote_version=Subquery(registros.values("lote__version_fuente")[:1]),
        prioridad=Case(
            When(clave__iexact=termino, then=Value(0)),
            When(clave__istartswith=termino, then=Value(1)),
            default=Value(2), output_field=IntegerField(),
        ),
    ).filter(lote_aprobado_id__isnull=False).order_by("prioridad", "clave")
    resultados = [
        {"id": item.pk, "clave": item.clave, "descripcion": item.descripcion,
         "lote_id": item.lote_aprobado_id, "version": item.lote_version}
        for item in consulta[:30]
    ]
    respuesta = JsonResponse({"results": resultados})
    respuesta["Cache-Control"] = "no-store"
    return respuesta


def _procesar_prefactura(request, prefactura=None, solicitud_licitacion=None):
    es_edicion = prefactura is not None
    permitido = (
        puede_editar_prefactura(request.user)
        if es_edicion else puede_crear_prefactura(request.user)
    )
    if not permitido:
        raise PermissionDenied("No cuentas con la facultad requerida.")
    if es_edicion and prefactura.responsable_id != request.user.pk:
        raise PermissionDenied("Solo el responsable actual puede editar este borrador.")

    if prefactura and prefactura.expediente.origen == "LICITACION":
        solicitud_licitacion = prefactura.solicitud_licitacion
    if solicitud_licitacion:
        from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
        if not acceso_finanzas_licitacion(request.user):
            raise PermissionDenied('La prefacturación de Licitaciones es exclusiva del área.')  # LIC-UX-LIC-21
    if solicitud_licitacion and (hasattr(solicitud_licitacion, 'factura') or solicitud_licitacion.expediente.estado != 'EN_CUMPLIMIENTO'):
        raise PermissionDenied("La prefactura vinculada ya no es editable.")
    # El modal solo transporta la PK de una configuración vigente.
    # La selección no crea una prefactura y el POST será validado de nuevo
    # por el ModelChoiceField y el servicio transaccional.
    initial = None
    if not es_edicion and request.method == "GET":
        seleccion = request.GET.get("configuracion_emisor")
        if seleccion is not None:
            if (not seleccion or len(seleccion) > 20
                    or not seleccion.isascii() or not seleccion.isdecimal()):
                raise Http404("Emisor fiscal no disponible.")
            configuracion = get_object_or_404(
                configuraciones_vigentes_para_prefactura(), pk=int(seleccion)
            )
            initial = {"configuracion_emisor": configuracion.pk}

    form = PrefacturaBorradorForm(
        request.POST or None,
        actor=request.user,
        prefactura=prefactura,
        initial=initial,
    )
    conceptos_iniciales = _conceptos_iniciales(prefactura)
    if solicitud_licitacion:
        # LIC-UX-LIC-23: la dependencia es el receptor, no un cliente de Ventas.
        form.fields.pop('cliente',None)
        form.fields['configuracion_emisor'].queryset = form.fields['configuracion_emisor'].queryset.filter(emisor__empresa_id=solicitud_licitacion.expediente.empresa_id)
        dep=solicitud_licitacion.expediente.dependencia
        vigente=VersionDatosFiscalesCliente.objects.filter(dependencia=dep,vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE).first()
        fiscal_inicial=(vigente.datos_snapshot() if vigente else (prefactura.receptor_snapshot if prefactura else {}))
        fiscal_inicial=dict(fiscal_inicial or {})
        fiscal_inicial['rfc']=solicitud_licitacion.rfc_receptor
        fiscal_form=VersionFiscalReceptorForm(initial=fiscal_inicial)
        for campo in ('rfc','razon_social','regimen_fiscal','codigo_postal_fiscal','domicilio_fiscal','correo_facturacion'):
            form.fields[campo]=fiscal_form.fields[campo]
            form.initial[campo]=fiscal_inicial.get(campo,'')
        form.fields['rfc'].disabled=True
        if not es_edicion:
            if form.fields['configuracion_emisor'].queryset.count() == 1:
                form.initial['configuracion_emisor'] = form.fields['configuracion_emisor'].queryset.first().pk
            conceptos_iniciales = [dict(descripcion=r['descripcion'],cantidad=r['cantidad'],valor_unitario=r['valor_unitario'],tratamiento_fiscal='IVA_16') for r in solicitud_licitacion.partidas]
    formset = PrefacturaConceptoFormSet(request.POST or None,prefix="conceptos",initial=conceptos_iniciales)
    if solicitud_licitacion:
        for cf in formset:
            for campo in ('descripcion','cantidad','valor_unitario'):
                cf.fields[campo].widget.attrs['readonly'] = True
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        datos_dep={campo:form.cleaned_data[campo] for campo in ('rfc','razon_social','regimen_fiscal','codigo_postal_fiscal','domicilio_fiscal','correo_facturacion')} if solicitud_licitacion else None
        try:
            accion = request.POST.get("accion", "guardar")
            if accion not in ("guardar", "pdf", "finalizar"):
                raise ValidationError("Acción no reconocida.")
            if es_edicion:
                resultado = actualizar_prefactura_borrador(
                    actor=request.user,
                    prefactura_id=prefactura.pk,
                    configuracion_id=form.cleaned_data["configuracion_emisor"].pk,
                    observaciones=form.cleaned_data["observaciones"],
                    conceptos=_datos_conceptos(formset),
                    version_esperada=form.cleaned_data["version_contenido"],
                    condiciones_pago=desde_post(request.POST) if "metodo_pago" in request.POST else None,
                    completar=accion == "finalizar",
                    datos_dependencia=datos_dep,
                )
            else:
                resultado = crear_prefactura_independiente(
                    actor=request.user,
                    cliente_id=None if solicitud_licitacion else form.cleaned_data["cliente"].pk,
                    configuracion_id=form.cleaned_data["configuracion_emisor"].pk,
                    observaciones=form.cleaned_data["observaciones"],
                    conceptos=_datos_conceptos(formset),
                    clave_idempotencia=form.cleaned_data["clave_idempotencia"],
                    condiciones_pago=desde_post(request.POST),
                    completar=accion == "finalizar",
                    solicitud_licitacion_id=solicitud_licitacion.pk if solicitud_licitacion else None,
                    datos_dependencia=datos_dep,
                )
        except ValidationError as exc:
            form.add_error(None, ValidationError(exc.messages) if solicitud_licitacion else exc)
        else:
            if accion == "pdf":
                return redirect("finanzas:prefactura_pdf", pk=resultado.pk)
            if accion == "finalizar" or resultado.lista_revision:
                # LIC-UX-LIC-20: no volver a una bandeja ni pedir autorización ajena.
                if solicitud_licitacion:
                    messages.success(request, "Datos fiscales preparados. Registra el XML del CFDI emitido externamente.")
                    return redirect("finanzas:licitacion_cobros", pk=solicitud_licitacion.pk)
                messages.success(request, "Prefactura guardada para revisión, sin timbrar.")
                return redirect(reverse("finanzas:prefactura_detalle", kwargs={"pk": resultado.pk}) + "?embed=1")
            messages.success(request, "El borrador de prefactura se guardó correctamente.")
            return redirect("finanzas:prefactura_editar", pk=resultado.pk)

    titulo = ("Editar prefactura" if prefactura.lista_revision else "Editar borrador") if es_edicion else "Nueva prefactura independiente"
    if solicitud_licitacion:
        titulo = "Prefactura de licitación"
    return render(request, "finanzas/prefacturas/formulario.html", {
        "solicitud_licitacion": solicitud_licitacion,
        "form": form,
        "formset": formset,
        **contexto_condiciones(desde_post(request.POST) if request.method == "POST" else (prefactura.condiciones_pago if prefactura else {}), ({"rfc":solicitud_licitacion.rfc_receptor,"regimen_fiscal":form["regimen_fiscal"].value()} if solicitud_licitacion else (prefactura.receptor_snapshot if prefactura else None))),
        "prefactura": prefactura,
        "titulo": titulo,
        "receptores_fiscales_formulario": {} if solicitud_licitacion else _receptores_fiscales_para_formulario(form),
        "puede_administrar_emisores_lic": puede_administrar_emisores(request.user),
        "puede_gestionar_receptor": not solicitud_licitacion and puede_gestionar_datos_receptor(request.user),
        "regimenes_receptor": ClienteFiscal.RegimenFiscal.choices,
        "navigation_context": _contexto_prefacturas(request, titulo),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def prefactura_nueva(request):
    return _procesar_prefactura(request)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def prefactura_editar(request, pk):
    prefactura = _prefactura_visible(request, pk)
    if not puede_editar_prefactura(request.user) or prefactura.responsable_id != request.user.pk:
        raise PermissionDenied("Solo el responsable puede editar esta prefactura.")
    if prefactura.estado != Prefactura.Estado.BORRADOR:
        raise PermissionDenied("El documento no es editable.")
    if prefactura.expediente.cotizacion_id:
        return prefactura_vinculada_preparar(request, prefactura_existente=prefactura)
    return _procesar_prefactura(request, prefactura)


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_POST
def prefactura_vinculada_crear(request):
    """Compatibilidad: nunca crea documentos ni reenvía una captura antigua."""
    if not puede_crear_prefactura(request.user):
        raise PermissionDenied("No tienes permiso para preparar prefacturas.")
    parametros = {}
    for campo in ("cotizacion", "configuracion_emisor"):
        valor = request.POST.get(campo, "")
        if not valor.isascii() or not valor.isdecimal() or len(valor) > 18 or int(valor) <= 0:
            messages.error(request, "Selecciona una cotización y un emisor válidos.")
            return redirect("finanzas:index")
        parametros[campo] = int(valor)
    parametros["embed"] = "1"
    # GET canónico revalida alcance, autorización, versión y emisor.
    # No se trasladan acciones, claves de idempotencia ni partidas del POST legado.
    return redirect(reverse("finanzas:prefactura_vinculada_preparar") + "?" + urlencode(parametros))


def _prefactura_visible(request, pk):
    return get_object_or_404(
        prefacturas_visibles_para(request.user).select_related(
            "expediente__cotizacion__expediente", "configuracion_emisor__emisor",
            "receptor_version", "creador_original", "actualizada_por",
        ),
        pk=pk,
    )


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def prefactura_detalle(request, pk):
    prefactura = _prefactura_visible(request, pk)
    puede_editar_condiciones = (puede_editar_prefactura(request.user) and prefactura.responsable_id == request.user.pk and prefactura.estado == Prefactura.Estado.BORRADOR)
    if prefactura.expediente.origen == "LICITACION":
        solicitud_lic = prefactura.solicitud_licitacion
        puede_editar_condiciones = puede_editar_condiciones and not hasattr(solicitud_lic, 'factura') and solicitud_lic.expediente.estado == 'EN_CUMPLIMIENTO'
    if request.method == "POST":
        if not puede_editar_condiciones:
            raise PermissionDenied("Solo el responsable puede editar las condiciones.")
        try:
            actualizar_condiciones_pago(actor=request.user, prefactura_id=pk, version_esperada=request.POST.get("version_contenido"), datos=desde_post(request.POST))
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        else:
            messages.success(request, "Condiciones fiscales guardadas sin modificar las partidas.")
            return redirect(reverse("finanzas:prefactura_detalle", kwargs={"pk": pk}) + "?embed=1")
    return render(
        request,
        "finanzas/prefacturas/detalle.html",
        {
            "prefactura": prefactura,
            "puede_editar_condiciones": puede_editar_condiciones,
            "etiquetas_condiciones": {k: etiqueta(k, prefactura.condiciones_pago.get(k)) for k in ("metodo_pago", "forma_pago", "uso_cfdi")},
            **contexto_condiciones(desde_post(request.POST) if request.method == "POST" else prefactura.condiciones_pago, prefactura.receptor_snapshot, prefactura.expediente.cotizacion if prefactura.expediente.cotizacion_id else None),
            "conceptos": prefactura.conceptos.select_related(
                "clave_sat_catalogo", "unidad_sat_catalogo"
            ).order_by("numero"),
            "navigation_context": _contexto_prefacturas(
                request, prefactura.identificador_corto
            ),
        },
    )


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def prefactura_pdf(request, pk):
    prefactura = _prefactura_visible(request, pk)
    conceptos = list(prefactura.conceptos.select_related(
        "clave_sat_catalogo", "unidad_sat_catalogo"
    ).order_by("numero"))
    html = render_to_string(
        "finanzas/prefacturas/pdf.html",
        {"documento": documento_prefactura(prefactura, conceptos)},
    )
    base_url = request.build_absolute_uri("/")
    pdf = HTML(
        string=html,
        base_url=base_url,
        url_fetcher=crear_url_fetcher_finanzas(base_url=base_url),
    ).write_pdf()
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'inline; filename="{prefactura.identificador_corto}.pdf"'
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def receptor_versionar(request):
    if not puede_gestionar_datos_receptor(request.user):
        raise PermissionDenied("No cuentas con permiso para gestionar receptores fiscales.")
    modal = request.GET.get("modal") == "1"
    cliente_id = request.GET.get("cliente") if request.method == "GET" else request.POST.get("cliente")
    initial = {}
    if cliente_id:
        if not cliente_id.isascii() or not cliente_id.isdecimal() or len(cliente_id) > 18:
            raise Http404("Cliente no disponible.")
        cliente = get_object_or_404(Cliente, pk=int(cliente_id), activo=True)
        initial["cliente"] = cliente.pk
        maestro = ClienteFiscal.objects.filter(cliente=cliente, activo=True).first()
        vigente = VersionDatosFiscalesCliente.objects.filter(
            cliente=cliente, vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE
        ).first()
        fuente = vigente or maestro
        if fuente:
            for campo in ("rfc", "razon_social", "regimen_fiscal", "codigo_postal_fiscal",
                          "domicilio_fiscal", "correo_facturacion"):
                initial[campo] = getattr(fuente, campo) or ""
    elif modal:
        return JsonResponse({"error": "Selecciona un cliente."}, status=400)
    if modal and request.method == "GET":
        return JsonResponse({"cliente": cliente.pk, "nombre": cliente.nombre_comercial,
            "datos": {campo: initial.get(campo, "") for campo in (
                "rfc", "razon_social", "regimen_fiscal", "codigo_postal_fiscal",
                "domicilio_fiscal", "correo_facturacion")}})
    form = VersionFiscalReceptorForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            version = versionar_datos_fiscales_cliente(
                actor=request.user,
                cliente_id=form.cleaned_data["cliente"].pk,
                datos=form.datos_fiscales(),
                motivo=form.cleaned_data["motivo"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            if modal:
                return JsonResponse({"cliente": version.cliente_id, "version": version.version,
                    "rfc": version.rfc, "razon_social": version.razon_social,
                    "regimen_fiscal": dict(ClienteFiscal.RegimenFiscal.choices).get(version.regimen_fiscal, version.regimen_fiscal),
                    "codigo_postal_fiscal": version.codigo_postal_fiscal,
                    "domicilio_fiscal": version.domicilio_fiscal or "",
                    "correo_facturacion": version.correo_facturacion or ""})
            messages.success(
                request, f"Se registró la versión fiscal {version.version} del receptor."
            )
            return redirect("finanzas:prefactura_nueva")
    if modal:
        return JsonResponse({"errors": dict(form.errors)}, status=400)
    return render(request, "finanzas/receptores/versionar.html", {
        "form": form,
        "navigation_context": _contexto_prefacturas(request, "Versionar receptor fiscal"),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def buscar_unidades_editor(request):
    """Consulta legible, no activación automática de unidades SAT."""
    if not (
        puede_crear_prefactura(request.user)
        or puede_editar_prefactura(request.user)
    ):
        raise PermissionDenied
    from .services.sugerencias_unidades_sat import sugerir_clave_sat

    q = str(request.GET.get("q") or "").strip()[:50]
    if not q:
        return JsonResponse({"results": [], "sugerencia": None})
    clave_candidata, etiqueta = sugerir_clave_sat(q)
    consulta = unidades_para_prefactura()
    filtros = Q(clave__istartswith=q) | Q(descripcion__icontains=q)
    if clave_candidata:
        filtros |= Q(clave=clave_candidata)
    resultados = list(consulta.filter(filtros).order_by("clave").values(
        "clave", "descripcion"
    )[:15])
    # No depender de los 15 primeros resultados: una búsqueda como "M" puede
    # coincidir con cientos de descripciones y ocultar MTR por orden alfabético.
    coincidencia = (
        consulta.filter(clave=clave_candidata).values("clave", "descripcion").first()
        if clave_candidata else None
    )
    sugerencia = None
    if clave_candidata:
        sugerencia = {
            "clave": clave_candidata,
            "descripcion": coincidencia["descripcion"] if coincidencia else etiqueta,
            "habilitada": coincidencia is not None,
            "tipo": "abreviatura_comercial",
        }
    response = JsonResponse({"results": resultados, "sugerencia": sugerencia})
    response["Cache-Control"] = "no-store"
    return response


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_http_methods(["GET", "POST"])
def prefactura_vinculada_preparar(request, prefactura_existente=None):
    """La selección abre un editor de borrador sin exigir SAT/receptor completos."""
    from apps.ventas.models import CatalogoClaveSAT
    from .services.preparacion_vinculada import (
        validar_acceso_editor, leer_preparacion, normalizar_captura,
        guardar_preparacion, finalizar_preparacion,
    )
    if prefactura_existente is not None:
        cotizacion = prefactura_existente.expediente.cotizacion
        configuracion = prefactura_existente.configuracion_emisor
        configuraciones_emisor = list(configuraciones_vigentes_para_prefactura())
        configuracion_id_seleccionada = configuracion.pk
        evaluacion = None
        preparacion = None
        detalles = list(cotizacion.detalles.filter(activo=True).order_by("partida", "pk"))
        conceptos_guardados = list(prefactura_existente.conceptos.order_by("numero"))
        if len(detalles) != len(conceptos_guardados):
            messages.error(request, "Las partidas comerciales cambiaron. No se puede editar.")
            return redirect("finanzas:prefactura_detalle", pk=prefactura_existente.pk)
        valores = {str(d.pk): {"clave_sat": c.clave_sat, "unidad_sat": c.unidad_sat}
                   for d, c in zip(detalles, conceptos_guardados)}
        if request.method == "POST":
            try:
                configuracion_id_seleccionada = int(
                    request.POST.get("configuracion_emisor", "")
                )
            except (TypeError, ValueError):
                configuracion_id_seleccionada = None
            try:
                resultado = actualizar_prefactura_vinculada(
                    actor=request.user, prefactura_id=prefactura_existente.pk,
                    version_esperada=request.POST.get("version_control"),
                    configuracion_id=request.POST.get("configuracion_emisor"),
                    selecciones_fiscales=normalizar_captura(detalles, request.POST),
                    observaciones=request.POST.get("observaciones", ""),
                    condiciones_pago=desde_post(request.POST))
            except (TypeError, ValueError, ValidationError) as exc:
                messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
            else:
                messages.success(request, "Prefactura actualizada sin modificar importes.")
                return redirect(reverse("finanzas:prefactura_detalle", kwargs={"pk": resultado.pk}) + "?embed=1")
    else:
        configuraciones_emisor = ()
        configuracion_id_seleccionada = None
        datos = request.POST if request.method == "POST" else request.GET
        try:
            cotizacion_id = int(datos.get("cotizacion", ""))
            configuracion_id = int(datos.get("configuracion_emisor", ""))
            cotizacion, configuracion, evaluacion = validar_acceso_editor(
                actor=request.user, cotizacion_id=cotizacion_id,
                configuracion_id=configuracion_id,
            )
            preparacion = leer_preparacion(actor=request.user, cotizacion=cotizacion)
        except (TypeError, ValueError, ValidationError) as exc:
            messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
            return redirect("finanzas:index")

        detalles = list(cotizacion.detalles.filter(activo=True).order_by("partida", "pk"))
        if request.method == "POST":
            try:
                selecciones = normalizar_captura(detalles, request.POST)
                preparacion = guardar_preparacion(
                    actor=request.user, cotizacion_id=cotizacion.pk,
                    configuracion_id=configuracion.pk, selecciones=selecciones,
                    observaciones=request.POST.get("observaciones", ""),
                    version_esperada=request.POST.get("version_control", "0"),
                    condiciones_pago=desde_post(request.POST) if "metodo_pago" in request.POST else None,
                )
                if request.POST.get("accion") == "finalizar":
                    prefactura = finalizar_preparacion(
                        actor=request.user, preparacion_id=preparacion.pk,
                        exigir_condiciones=True,
                    )
                    messages.success(request, "Prefactura vinculada creada con todas las partidas.")
                    return redirect("finanzas:prefactura_detalle", pk=prefactura.pk)
            except (TypeError, ValueError, ValidationError) as exc:
                messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
            else:
                messages.success(request, "Avance de preparación guardado. Puedes regresar más tarde.")
                return redirect(
                    reverse("finanzas:prefactura_vinculada_preparar")
                    + f"?cotizacion={cotizacion.pk}&configuracion_emisor={configuracion.pk}&embed=1"
                )

        valores = preparacion.selecciones_fiscales if preparacion else {}
    if request.method == "POST":
        valores = {
            str(detalle.pk): {
                "clave_sat": request.POST.get(f"clave_{detalle.pk}", ""),
                "unidad_sat": request.POST.get(f"unidad_{detalle.pk}", ""),
            }
            for detalle in detalles
        }
    codigos = set()
    for detalle in detalles:
        seleccion = valores.get(str(detalle.pk))
        codigo = (seleccion.get("clave_sat") if seleccion is not None
                  else detalle.clave_sat)
        if codigo:
            codigos.add(str(codigo))
    from .services.clave_sat_independiente import catalogo_vigente
    descripcion_por_codigo = dict(
        catalogo_vigente(vinculado=True).filter(clave__in=codigos).values_list(
            "clave", "descripcion"
        )
    )
    claves_activas = set(ClaveSAT.objects.filter(
        clave__in=codigos, activo=True
    ).values_list("clave", flat=True))
    unidades_activas = dict(unidades_para_prefactura().values_list(
        "clave", "descripcion"
    ))
    filas = []
    for detalle in detalles:
        seleccion = valores.get(str(detalle.pk))
        clave = str((seleccion.get("clave_sat") if seleccion is not None
                     else detalle.clave_sat) or "").strip()
        unidad = str((seleccion.get("unidad_sat") if seleccion is not None
                      else detalle.unidad_sat) or "").strip().upper()
        filas.append({
            "detalle": detalle,
            "clave": clave,
            "unidad": unidad,
            "descripcion_sat": descripcion_por_codigo.get(clave, ""),
            "unidad_descripcion": unidades_activas.get(unidad, "Unidad SAT no elegible: corrige o deja pendiente" if unidad else ""),
            "clave_habilitada": clave in claves_activas,
            "unidad_habilitada": unidad in unidades_activas,
        })
    receptor_vigente = VersionDatosFiscalesCliente.objects.filter(
        cliente_id=cotizacion.cliente_id,
        vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE,
    ).order_by("-version").first()
    regimen_receptor = (
        dict(ClienteFiscal.RegimenFiscal.choices).get(
            receptor_vigente.regimen_fiscal, receptor_vigente.regimen_fiscal
        ) if receptor_vigente else ""
    )
    return render(request, "finanzas/prefacturas/vinculada_editor.html", {
        "cotizacion": cotizacion,
        "configuracion": configuracion,
        "configuraciones_emisor": configuraciones_emisor,
        "configuracion_id_seleccionada": configuracion_id_seleccionada,
        "evaluacion": evaluacion,
        "preparacion": preparacion,
        "prefactura_existente": prefactura_existente,
        "version_edicion": (request.POST.get("version_control", "") if request.method == "POST" else prefactura_existente.version_contenido) if prefactura_existente else None,
        "filas": filas,
        "observaciones": (request.POST.get("observaciones", "")
                           if request.method == "POST" else
                           (prefactura_existente.observaciones if prefactura_existente else (preparacion.observaciones if preparacion else ""))),
        "puede_gestionar_receptor": puede_gestionar_datos_receptor(request.user),
        # Única fuente fiscal para ambos editores: versión vigente del receptor.
        # No crear versiones ni modificar el cliente al visualizar la mesa.
        **contexto_condiciones(desde_post(request.POST) if request.method == "POST" else (prefactura_existente.condiciones_pago if prefactura_existente else (preparacion.condiciones_pago if preparacion else {})), receptor_vigente.datos_snapshot() if receptor_vigente else None, cotizacion),
        "receptor_vigente": receptor_vigente,
        "regimen_receptor": regimen_receptor,
        "regimenes_receptor": ClienteFiscal.RegimenFiscal.choices,
        "navigation_context": _contexto_prefacturas(
            request, f"Mesa de trabajo {cotizacion.folio_presentacion}",
        ),
    })


@login_required
@permiso_modulo_required(MODULO_FINANZAS, ACCION_VER)
@require_GET
def prefactura_vinculada_borrador_pdf(request, pk):
    """Copia preliminar imprimible de la preparación; NO es CFDI ni emisión fiscal."""
    from .models import PreparacionPrefacturaVinculada
    from .services.permisos_prefacturas import puede_crear_prefactura
    from decimal import Decimal, ROUND_HALF_UP
    from .services.preparacion_vinculada import preparaciones_con_estado, motivo_preparacion_obsoleta

    if not puede_crear_prefactura(request.user):
        raise PermissionDenied("No tienes permiso para consultar prefacturas.")
    preparacion = get_object_or_404(
        preparaciones_con_estado(PreparacionPrefacturaVinculada.objects.select_related(
            "cotizacion__cliente", "cotizacion__expediente", "configuracion_emisor__emisor", "responsable"
        )), pk=pk
    )
    if not request.user.is_superuser and preparacion.responsable_id != request.user.pk:
        raise PermissionDenied("Solo el responsable puede consultar este borrador.")
    if preparacion.prefactura_final_id:
        return redirect("finanzas:prefactura_pdf", pk=preparacion.prefactura_final_id)
    cotizacion = preparacion.cotizacion
    if not request.user.is_superuser and cotizacion.expediente.cotizador_responsable_id != request.user.pk:
        raise PermissionDenied("Solo el responsable comercial puede consultar este borrador.")
    if motivo_preparacion_obsoleta(preparacion):
        raise Http404("Preparación obsoleta; consulta la versión comercial vigente.")
    # La versión comercial es un dato de origen inmutable; no se copian ni modifican partidas.
    partidas = list(cotizacion.detalles.filter(activo=True).order_by("partida", "pk"))
    if not partidas:
        raise Http404("La cotización no contiene partidas activas.")
    selecciones = preparacion.selecciones_fiscales or {}
    conceptos = []
    for detalle in partidas:
        datos = selecciones.get(str(detalle.pk), {}) or {}
        conceptos.append({
            "numero": detalle.partida,
            "descripcion": detalle.descripcion or detalle.nombre_concepto,
            "cantidad": detalle.cantidad,
            "unidad_comercial": detalle.unidad,
            "clave_sat": datos.get("clave_sat") or "Pendiente",
            "unidad_sat": datos.get("unidad_sat") or "Pendiente",
            "precio_unitario": detalle.precio_unitario,
            "importe": detalle.importe,
        })
    html = render_to_string("finanzas/prefacturas/vinculada_borrador_pdf.html", {
        "documento": documento_borrador(preparacion, cotizacion, conceptos, timezone.localtime()),
    })
    base_url = request.build_absolute_uri("/")
    pdf = HTML(
        string=html,
        base_url=base_url,
        url_fetcher=crear_url_fetcher_finanzas(base_url=base_url),
    ).write_pdf()
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'inline; filename="PREF-BORRADOR-{cotizacion.pk}-{preparacion.pk}.pdf"'
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
