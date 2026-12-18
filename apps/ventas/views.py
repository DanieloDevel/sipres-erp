from django.core.exceptions import PermissionDenied
# =========================================================
# PYTHON
# =========================================================

import json
import re
import unicodedata
import uuid

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from difflib import SequenceMatcher
from io import BytesIO
from urllib.parse import quote

# =========================================================
# DJANGO
# =========================================================

from django.contrib import messages
from django.contrib.auth.decorators import login_required

from django.core.files.base import ContentFile

from django.db import IntegrityError, transaction
from django.db.models import (
    Count,
    Max,
    Prefetch,
    Q,
    Sum,
)

from django.http import (
    Http404,
    HttpResponse,
    HttpResponseRedirect,
    JsonResponse,
)

from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)

from django.template.loader import render_to_string

from django.urls import reverse
from django.core.exceptions import ValidationError

from django.utils import timezone

from django.utils.dateparse import parse_date, parse_time

from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import csrf_protect

from django.core.paginator import Paginator
from django.core.cache import cache
from django.conf import settings

# =========================================================
# LIBRERÍAS EXTERNAS
# =========================================================

from PIL import (
    Image,
    ImageOps,
    UnidentifiedImageError,
)

from weasyprint import HTML

from apps.core.weasyprint_recursos import crear_url_fetcher_estaticos
from apps.core.validadores_archivos import validar_dimensiones_imagen

# =========================================================
# SIPRES - SISTEMA
# =========================================================

from apps.sistema.decorators import (
    permiso_modulo_required,
    permiso_cualquier_modulo_required,
)
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.auditoria_ventas import (
    estado_cotizacion,
    estado_expediente,
    registrar_evento_ventas,
    totales_cotizacion,
)
from apps.ventas.services.responsables import obtener_responsable_ventas_fijo
from apps.ventas.services.folios_cotizacion import (
    asignar_folio_cotizacion,
    proteger_creacion_cotizacion,
)
from apps.ventas.services.presentacion_correcciones import presentar_correccion
from apps.ventas.services.autorizaciones import (
    aprobar_revision,
    notificar_correccion,
    notificar_revision_pendiente,
    reenviar_cotizacion_corregida,
    solicitar_correccion,
)
from apps.ventas.services.pagos import (
    ErrorPagoCotizacion,
    obtener_o_crear_control_anticipo as obtener_o_crear_control_anticipo_bloqueado,
    registrar_pago_cotizacion,
)
from apps.ventas.services.activacion_operativa import evaluar_activacion_por_pago
from apps.ventas.services.gemini_titulos import (
    CuotaGeminiTitulos,
    ErrorGeminiTitulos,
    sugerir_textos,
)

# =========================================================
# SIPRES - ALMACÉN
# =========================================================

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    PreparacionServicioAlmacen,
    ProductoAlmacen,
    ValidacionRequisicionAlmacen,
)
from apps.almacen.services.disponibilidad import consultar_disponibilidad_producto

from apps.almacen.services import (
    crear_borrador_visita_inicial,
    ErrorSolicitudPreparacion,
    solicitar_visita_inicial,
    preparacion_enviada_almacen,
    obtener_conciliacion_visita,
    obtener_conciliacion_servicio,
    vale_operativo_preparacion,
    vales_preparacion_terminados,
)

# =========================================================
# VENTAS - FORMS
# =========================================================

from .forms import (
    ClienteFiscalForm,
    ClienteForm,
    ContactoClienteForm,
    CotizacionDetalleManualForm,
    CotizacionForm,
    DireccionClienteForm,
    ExpedienteServicioForm,
    PrecioProductoCotizableForm,
    ProductoCotizableForm,
    SiteSurveyAsignacionForm,
    SiteSurveyJSONImportForm,
)

# =========================================================
# VENTAS - MODELS
# =========================================================

from .models import (
    AprendizajeClaveSAT,
    ClaveSAT,
    Cliente,
    ClienteFiscal,
    ConfiguracionEnvioCotizaciones,
    ContactoCliente,
    ControlAnticipoCotizacion,
    Cotizacion,
    CotizacionDetalle,
    ConceptoAdicionalServicio,
    CorreccionCotizacion,
    DireccionCliente,
    ExpedienteServicio,
    PagoCotizacion,
    PrecioProductoCotizable,
    ProductoCotizable,
    ReglaSugerenciaServicio,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    RevisionCotizacion,
    RevisionPropuestaSiteSurvey,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
    SugerenciaServicioIgnorada,
    UnidadSAT,
)
from apps.ventas.services.adicionales import (
    importar_concepto_adicional,
    saldo_concepto,
)
from apps.recursos_humanos.services.instaladores_service import (
    persona_puede_ser_responsable_tecnico,
    personas_responsables_tecnicos_activas,
    tecnicos_instaladores_activos,
)
from apps.recursos_humanos.models import PersonaOperativa

# =========================================================
# VENTAS - SERVICES
# =========================================================

from apps.ventas.services.cotizacion_asunto_local import (
    generar_sugerencias_asunto_desde_texto,
    generar_sugerencias_asunto_site_survey,
)
from .services.ajustes_cliente import (
    EVENTO_AJUSTE_CLIENTE, acciones_ajuste_cliente, solicitud_ajuste_cliente,
)
from .services.bandeja_cotizador import (
    es_coordinacion_ventas,
    es_jefatura_ventas,
    puede_gestionar_site_surveys,
    cotizaciones_alcance,
    puede_ver_expediente_cotizador,
)
from .services.asignaciones_site_survey import asignar_cotizador_site_survey
from .services.responsables import obtener_cotizadores_ventas
from apps.ventas.services.propuestas_site_survey import (
    liberar_revisiones_de_detalle,
    presentar_propuestas,
    recuperar_propuesta,
    registrar_revision,
)
from apps.ventas.services.site_survey_ingestion import (
    crear_site_survey_desde_payload,
    limites_site_survey,
    cargar_json_site_survey,
    obtener_valor as obtener_valor_site_survey,
    payloads_identicos,
    validar_payload_site_survey,
    vincular_site_survey_a_expediente,
)

from apps.ventas.services.cotizacion_validator import (
    cotizacion_admite_total_cero,
    obtener_nombre_detalle,
    validar_cotizacion,
)

from apps.ventas.services.sat_catalog_search import (
    buscar_claves_sat_local,
)
from apps.almacen.services import (
    ErrorProgramacionVisita,
    programar_visita_servicio,
)
from apps.ventas.services.seguimiento_servicios_service import (
    ETAPAS,
    obtener_trazabilidad_servicio,
)
from apps.proyectos.services.requisiciones import (
    generar_requisicion_material_desde_cotizacion,
)

# =========================================================
# Codigo
# =========================================================


def normalizar_termino_sat(texto):
    texto = str(texto or "").strip().lower()

    texto = unicodedata.normalize(
        "NFKD",
        texto,
    )

    texto = "".join(
        caracter for caracter in texto if not unicodedata.combining(caracter)
    )

    texto = re.sub(
        r"[^a-z0-9\s]",
        " ",
        texto,
    )

    texto = re.sub(
        r"\s+",
        " ",
        texto,
    )

    return texto.strip()


@login_required
@permiso_modulo_required("VENTAS", "ver")
def buscar_claves_sat_ajax(request):
    q = request.GET.get("q", "").strip()
    descripcion = request.GET.get("descripcion", "").strip()[:2000]
    categoria = request.GET.get("categoria", "").strip()[:120]

    if len(q) < 2:
        return JsonResponse(
            {
                "ok": False,
                "results": [],
                "error": (
                    "Escribe al menos 2 caracteres " "para buscar una clave SAT."
                ),
            },
            status=400,
        )

    try:
        resultados = buscar_claves_sat_local(
            q,
            limite=20,
            descripcion=descripcion,
            categoria=categoria,
        )

    except Exception:
        return JsonResponse(
            {
                "ok": False,
                "results": [],
                "error": ("No se pudo consultar el catálogo " "de claves SAT."),
            },
            status=500,
        )

    return JsonResponse(
        {
            "ok": True,
            "results": resultados,
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def guardar_clave_sat_detalle_ajax(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related(
            "cotizacion",
            "producto_cotizable",
        ),
        pk=pk,
        activo=True,
    )

    cotizacion = detalle.cotizacion

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "error": "La cotización ya no se puede editar.",
            },
            status=403,
        )

    clave = re.sub(r"\D", "", request.POST.get("clave", "").strip())
    descripcion = request.POST.get("descripcion", "").strip()
    termino_busqueda = request.POST.get(
        "termino_busqueda",
        "",
    ).strip()

    termino_normalizado = normalizar_termino_sat(termino_busqueda)

    if not re.fullmatch(r"\d{8}", clave):
        return JsonResponse(
            {
                "ok": False,
                "error": "La clave SAT debe tener 8 dígitos.",
            },
            status=400,
        )

    if not descripcion:
        descripcion = f"Clave SAT {clave}"

    clave_sat, _ = ClaveSAT.objects.update_or_create(
        clave=clave,
        defaults={
            "descripcion": descripcion,
            "activo": True,
        },
    )

    detalle.clave_sat = clave
    detalle.save(
        update_fields=[
            "clave_sat",
            "actualizado_en",
        ]
    )

    producto_actualizado = False

    if detalle.producto_cotizable_id:
        ProductoCotizable.objects.filter(
            pk=detalle.producto_cotizable_id,
        ).update(
            clave_sat=clave_sat,
        )
        producto_actualizado = True

    aprendizaje_guardado = False

    if termino_busqueda and termino_normalizado and len(termino_normalizado) >= 2:
        aprendizaje, creado = AprendizajeClaveSAT.objects.get_or_create(
            termino_normalizado=termino_normalizado,
            clave=clave,
            defaults={
                "termino_busqueda": termino_busqueda,
                "descripcion": descripcion,
                "producto_cotizable": (
                    detalle.producto_cotizable
                    if detalle.producto_cotizable_id
                    else None
                ),
                "veces_confirmada": 1,
            },
        )

        if not creado:
            aprendizaje.termino_busqueda = termino_busqueda
            aprendizaje.descripcion = descripcion
            aprendizaje.veces_confirmada += 1

            if detalle.producto_cotizable_id:
                aprendizaje.producto_cotizable = detalle.producto_cotizable

            aprendizaje.save(
                update_fields=[
                    "termino_busqueda",
                    "descripcion",
                    "veces_confirmada",
                    "producto_cotizable",
                    "actualizado_en",
                ]
            )

        aprendizaje_guardado = True

    return JsonResponse(
        {
            "ok": True,
            "clave": clave_sat.clave,
            "descripcion": clave_sat.descripcion,
            "producto_actualizado": producto_actualizado,
            "aprendizaje_guardado": aprendizaje_guardado,
        }
    )






def obtener_o_crear_control_anticipo(cotizacion, usuario=None):
    return obtener_o_crear_control_anticipo_bloqueado(cotizacion.pk, usuario)


def redondear_moneda_pdf(valor):
    if valor is None:
        valor = Decimal("0.00")

    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def ventas_index(request):
    from django.db.models import OuterRef, Subquery
    from collections import Counter, defaultdict
    from datetime import date
    from decimal import Decimal
    from django.utils import timezone

    jefe = es_jefatura_ventas(request.user)
    base = Cotizacion.objects.filter(activo=True)
    latest = base.filter(consecutivo=OuterRef("consecutivo")).order_by("-version", "-pk")
    base = base.filter(Q(consecutivo__isnull=True) | Q(pk=Subquery(latest.values("pk")[:1])))
    if not jefe:
        base = cotizaciones_alcance(request.user, base)
    hoy = timezone.localdate()
    periodo = request.GET.get("periodo", "mes")
    if periodo not in ("mes", "anio", "todo"):
        periodo = "mes"
    if periodo != "todo":
        base = base.filter(fecha__gte=date(hoy.year, hoy.month if periodo == "mes" else 1, 1), fecha__lte=hoy)
    membrete = request.GET.get("membrete", "")
    if membrete in dict(Cotizacion.Membrete.choices):
        base = base.filter(membrete=membrete)
    else:
        membrete = ""
    filas = list(base.select_related("cliente", "expediente__cotizador_responsable", "creada_por").order_by("-fecha", "-pk"))
    E = Cotizacion.EstadoCotizacion
    conteos = Counter(c.estado for c in filas)
    cero = Decimal("0")
    def importe(items):
        return sum((c.total for c in items), cero)
    aceptadas = [c for c in filas if c.estado == E.ACEPTADA]
    abiertas = [c for c in filas if c.estado not in (E.ACEPTADA, E.RECHAZADA, E.CANCELADA)]
    validas = [c for c in filas if c.estado != E.CANCELADA]
    cerrado = len(aceptadas) + conteos[E.RECHAZADA]
    def dinero(n):
        return f"${n:,.2f}"
    kpis = [("Importe cotizado", dinero(importe(validas))), ("Importe aceptado", dinero(importe(aceptadas))), ("Cartera abierta", dinero(importe(abiertas))), ("Cotizaciones vigentes", len(filas)), ("Conversión", f"{100*len(aceptadas)/cerrado:.1f}%" if cerrado else "—"), ("Ticket promedio", dinero(importe(aceptadas)/len(aceptadas)) if aceptadas else "—")]
    estados = [(label, conteos[key], round(100*conteos[key]/max(1,len(filas)))) for key,label in E.choices]
    meses = defaultdict(lambda: [cero,cero])
    clientes = defaultdict(lambda: cero)
    vendedores = defaultdict(lambda: cero)
    for c in validas:
        mes = c.fecha.strftime("%Y-%m")
        meses[mes][0] += c.total
        if c.estado == E.ACEPTADA:
            meses[mes][1] += c.total
            clientes[c.cliente.nombre_comercial] += c.total
            u = c.expediente.cotizador_responsable or c.creada_por
            vendedores[(u.get_full_name() or u.get_username()) if u else "Sin asignar"] += c.total
    maximo = max([v[0] for v in meses.values()] + [Decimal("1")])
    tendencia = [(m,dinero(v[0]),dinero(v[1]),max(0,round(100*v[0]/maximo)),max(0,round(100*v[1]/maximo))) for m,v in sorted(meses.items())]
    pendientes = ExpedienteServicio.objects.filter(activo=True,cotizador_responsable__isnull=False).exclude(pk__in=Cotizacion.objects.filter(activo=True).values("expediente_id"))
    if not jefe:
        pendientes = pendientes.filter(cotizador_responsable=request.user)
    context = dict(kpis=kpis, estados=estados, tendencia=tendencia, periodo=periodo, membrete=membrete, membretes=Cotizacion.Membrete.choices, recientes=filas[:10], clientes_top=[(n,dinero(v)) for n,v in sorted(clientes.items(),key=lambda x:x[1],reverse=True)[:5]], vendedores_top=[(n,dinero(v)) for n,v in sorted(vendedores.items(),key=lambda x:x[1],reverse=True)[:5]], jefe=jefe, pendientes_asignados=pendientes.count(), pendientes_revision=conteos[E.EN_REVISION_VENTAS], pendientes_envio=conteos[E.APROBADA], pendientes_cliente=conteos[E.ENVIADA_CLIENTE])
    return render(request, "ventas/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def clientes_index(request):
    q = request.GET.get("q", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    estado = request.GET.get("estado", "").strip()

    clientes = Cliente.objects.all().order_by("nombre_comercial")

    if q:
        clientes = clientes.filter(
            Q(nombre_comercial__icontains=q)
            | Q(telefono__icontains=q)
            | Q(correo__icontains=q)
            | Q(datos_fiscales__rfc__icontains=q)
            | Q(datos_fiscales__razon_social__icontains=q)
        )

    if tipo:
        clientes = clientes.filter(tipo_cliente=tipo)

    if estado == "activos":
        clientes = clientes.filter(activo=True)
    elif estado == "inactivos":
        clientes = clientes.filter(activo=False)

    context = {
        "clientes": clientes,
        "q": q,
        "tipo": tipo,
        "estado": estado,
        "tipos_cliente": Cliente.TipoCliente.choices,
    }

    return render(request, "ventas/clientes/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "crear")
def cliente_create(request):
    desde_asistente = (
        request.GET.get("asistente") == "1" or request.POST.get("asistente") == "1"
    )
    if request.method == "POST":
        form = ClienteForm(
            request.POST,
            usuario=request.user,
            requerir_datos_expediente=desde_asistente,
        )

        if form.is_valid():
            with transaction.atomic():
                cliente = form.save()
                if desde_asistente:
                    ContactoCliente.objects.create(
                        cliente=cliente,
                        nombre=form.cleaned_data["contacto_nombre"],
                        puesto=form.cleaned_data.get("contacto_puesto") or None,
                        telefono=form.cleaned_data.get("contacto_telefono")
                        or cliente.telefono,
                        correo=form.cleaned_data.get("contacto_correo")
                        or cliente.correo,
                        principal=True,
                        activo=True,
                    )
                    DireccionCliente.objects.create(
                        cliente=cliente,
                        tipo=DireccionCliente.TipoDireccion.SERVICIO,
                        nombre_referencia="Dirección principal de servicio",
                        direccion=form.cleaned_data["direccion_servicio"],
                        ciudad=form.cleaned_data.get("direccion_ciudad") or None,
                        estado=form.cleaned_data.get("direccion_estado") or None,
                        codigo_postal=form.cleaned_data.get("direccion_codigo_postal")
                        or None,
                        principal=True,
                        activo=True,
                    )
                registrar_evento_ventas(
                    accion="CLIENTE_CREADO",
                    descripcion="Se creó un cliente.",
                    actor=request.user,
                    entidad_tipo="ventas.Cliente", entidad_id=cliente.pk,
                    entidad_etiqueta=cliente.nombre_comercial,
                    despues={"atributos": {"tipo": cliente.tipo_cliente, "activo": cliente.activo}},
                    referencias={"cliente_id": cliente.pk},
                    clave_deduplicacion=f"ventas:cliente:creado:{cliente.pk}",
                )
            messages.success(
                request,
                f'Cliente "{cliente.nombre_comercial}" registrado correctamente.',
            )
            if desde_asistente:
                return redirect(
                    f"{reverse('ventas:expediente_create')}?cliente={cliente.pk}&asistente=1&embed=1"
                )
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ClienteForm(
            usuario=request.user,
            requerir_datos_expediente=desde_asistente,
            initial={
                "activo": True,
            },
        )

    context = {
        "form": form,
        "modo": "crear",
        "titulo": "Nuevo cliente",
        "desde_asistente": desde_asistente,
    }

    return render(request, "ventas/clientes/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cliente_detail(request, pk):
    cliente = get_object_or_404(
        Cliente.objects.prefetch_related(
            "contactos",
            "direcciones",
            "expedientes",
            "cotizaciones",
        ),
        pk=pk,
    )

    context = {
        "cliente": cliente,
        "contactos": cliente.contactos.all(),
        "direcciones": cliente.direcciones.all(),
        "expedientes": cliente.expedientes.all()[:10],
        "cotizaciones": cliente.cotizaciones.all()[:10],
    }

    return render(request, "ventas/clientes/detail.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def cliente_update(request, pk):
    cliente = get_object_or_404(Cliente.objects.select_for_update(), pk=pk)

    if request.method == "POST":
        form = ClienteForm(request.POST, instance=cliente, usuario=request.user)

        if form.is_valid():
            antes = {"tipo": cliente.tipo_cliente, "activo": cliente.activo}
            campos = list(form.changed_data)
            cliente = form.save()
            if campos:
                registrar_evento_ventas(
                    accion="CLIENTE_EDITADO",
                    descripcion="Se actualizaron datos comerciales de un cliente.",
                    actor=request.user,
                    entidad_tipo="ventas.Cliente", entidad_id=cliente.pk,
                    entidad_etiqueta=cliente.nombre_comercial,
                    antes={"atributos": antes},
                    despues={"atributos": {"tipo": cliente.tipo_cliente, "activo": cliente.activo}},
                    referencias={"cliente_id": cliente.pk},
                    metadatos={"campos_modificados": campos},
                )
            messages.success(
                request,
                f'Cliente "{cliente.nombre_comercial}" actualizado correctamente.',
            )
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ClienteForm(instance=cliente, usuario=request.user)

    context = {
        "form": form,
        "cliente": cliente,
        "modo": "editar",
        "titulo": "Editar cliente",
    }

    return render(request, "ventas/clientes/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cliente_fiscal_update(request, cliente_pk):
    cliente = get_object_or_404(Cliente, pk=cliente_pk)

    try:
        fiscal = cliente.datos_fiscales
    except ClienteFiscal.DoesNotExist:
        fiscal = None

    if request.method == "POST":
        form = ClienteFiscalForm(request.POST, request.FILES, instance=fiscal)

        if form.is_valid():
            datos_fiscales = form.save(commit=False)
            datos_fiscales.cliente = cliente
            datos_fiscales.save()

            messages.success(request, "Datos fiscales guardados correctamente.")
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ClienteFiscalForm(
            instance=fiscal,
            initial={
                "activo": True,
            },
        )

    context = {
        "form": form,
        "cliente": cliente,
        "titulo": "Datos fiscales",
    }

    return render(request, "ventas/clientes/fiscal_form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def contacto_create(request, cliente_pk):
    cliente = get_object_or_404(Cliente, pk=cliente_pk)

    if request.method == "POST":
        form = ContactoClienteForm(request.POST)

        if form.is_valid():
            contacto = form.save(commit=False)
            contacto.cliente = cliente
            contacto.save()

            messages.success(request, "Contacto registrado correctamente.")
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ContactoClienteForm(
            initial={
                "activo": True,
            }
        )

    context = {
        "form": form,
        "cliente": cliente,
        "titulo": "Nuevo contacto",
        "modo": "crear",
    }

    return render(request, "ventas/clientes/contacto_form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def contacto_update(request, pk):
    contacto = get_object_or_404(ContactoCliente, pk=pk)
    cliente = contacto.cliente

    if request.method == "POST":
        form = ContactoClienteForm(request.POST, instance=contacto)

        if form.is_valid():
            form.save()
            messages.success(request, "Contacto actualizado correctamente.")
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ContactoClienteForm(instance=contacto)

    context = {
        "form": form,
        "cliente": cliente,
        "contacto": contacto,
        "titulo": "Editar contacto",
        "modo": "editar",
    }

    return render(request, "ventas/clientes/contacto_form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def direccion_create(request, cliente_pk):
    cliente = get_object_or_404(Cliente, pk=cliente_pk)

    if request.method == "POST":
        form = DireccionClienteForm(request.POST)

        if form.is_valid():
            direccion = form.save(commit=False)
            direccion.cliente = cliente
            direccion.save()

            messages.success(request, "Dirección registrada correctamente.")
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = DireccionClienteForm(
            initial={
                "activo": True,
            }
        )

    context = {
        "form": form,
        "cliente": cliente,
        "titulo": "Nueva dirección",
        "modo": "crear",
    }

    return render(request, "ventas/clientes/direccion_form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def direccion_update(request, pk):
    direccion = get_object_or_404(DireccionCliente, pk=pk)
    cliente = direccion.cliente

    if request.method == "POST":
        form = DireccionClienteForm(request.POST, instance=direccion)

        if form.is_valid():
            form.save()
            messages.success(request, "Dirección actualizada correctamente.")
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = DireccionClienteForm(instance=direccion)

    context = {
        "form": form,
        "cliente": cliente,
        "direccion": direccion,
        "titulo": "Editar dirección",
        "modo": "editar",
    }

    return render(request, "ventas/clientes/direccion_form.html", context)



def _fila_seguimiento_site_survey(site_survey):
    """
    Construye una fila ligera para Site Surveys que todavía
    no tienen expediente formal.
    """

    if not site_survey.fecha_revision:
        etapa_codigo = "RECEPCION_SITE_SURVEY"
        etapa_nombre = "Site Survey recibido"
        siguiente = "Revisar Site Survey"

    elif not site_survey.cliente_vinculado_id:
        etapa_codigo = "VINCULACION_COMERCIAL"
        etapa_nombre = "Vinculación comercial"
        siguiente = "Registrar o vincular cliente"

    else:
        etapa_codigo = "VINCULACION_COMERCIAL"
        etapa_nombre = "Vinculación comercial"
        siguiente = "Crear expediente"

    ultimo_movimiento_fecha = (
        site_survey.fecha_revision
        or site_survey.recibido_en
    )

    return {
        "tipo_raiz": "SITE_SURVEY_PENDIENTE",
        "objeto": site_survey,

        "folio": site_survey.folio_externo,
        "referencia_secundaria": "Pendiente de expediente",

        "cliente": (
            site_survey.cliente_vinculado.nombre_comercial
            if site_survey.cliente_vinculado_id
            else site_survey.cliente_nombre
        ),

        "asunto": site_survey.titulo_proyecto,

        "estado_general": "EN_PROCESO",

        "etapa_actual": {
            "codigo": etapa_codigo,
            "nombre": etapa_nombre,
            "responsable": "VENTAS",
        },

        "responsable_actual": "VENTAS",
        "responsable_label": "Ventas",

        "siguiente_accion": {
            "texto": siguiente,
        },

        "alertas": [],

        "ultimo_movimiento": {
            "codigo": (
                "SITE_SURVEY_REVISADO"
                if site_survey.fecha_revision
                else "SITE_SURVEY_RECIBIDO"
            ),
            "nombre": (
                "Site Survey revisado"
                if site_survey.fecha_revision
                else "Site Survey recibido"
            ),
            "fecha": ultimo_movimiento_fecha,
        },

        "url": (
            reverse(
                "ventas:site_survey_detail",
                args=[site_survey.pk],
            )
            + "?embed=1"
        ),
    }


def _fila_seguimiento_expediente(expediente, usuario):
    """
    Convierte la trazabilidad derivada del expediente
    en una fila apta para la bandeja.
    """

    trazabilidad = obtener_trazabilidad_servicio(
        expediente,
        usuario=usuario,
    )

    cotizacion = trazabilidad.get("cotizacion_vigente")

    responsables_labels = {
        "VENTAS": "Ventas",
        "DIRECCION": "Dirección",
        "PROYECTOS": "Proyectos",
        "ALMACEN": "Almacén",
        "INSTALADORES": "En sitio",
        "TERMINADO": "Terminado",
    }

    responsable_actual = trazabilidad["responsable_actual"]
    visita = trazabilidad.get("visita_actual")
    responsables = []
    if visita:
        personas = list(visita.instaladores_operativos.all())
        personas += list(visita.participantes_operativos.all())
        trabajadores_canonicos = {
            item.trabajador_id for item in personas if item.trabajador_id
        }
        responsables = [item.nombre_completo for item in personas]
        responsables += [
            item.nombre_completo
            for item in visita.instaladores_programados.exclude(
                pk__in=trabajadores_canonicos
            )
        ]
        responsables += [
            item.nombre_completo
            for item in visita.participantes_adicionales.exclude(
                pk__in=trabajadores_canonicos
            )
        ]

    return {
        "tipo_raiz": "EXPEDIENTE",
        "objeto": expediente,

        "folio": expediente.folio,

        "referencia_secundaria": (
            cotizacion.folio_presentacion
            if cotizacion
            else ""
        ),

        "cliente": (
            expediente.cliente.nombre_comercial
            if expediente.cliente_id
            else "Sin cliente"
        ),

        "asunto": (
            cotizacion.asunto
            if cotizacion and cotizacion.asunto
            else expediente.descripcion_solicitud
        ),

        "estado_general": trazabilidad["estado_general"],
        "etapa_actual": trazabilidad["etapa_actual"],

        "responsable_actual": responsable_actual,

        "responsable_label": responsables_labels.get(
            responsable_actual,
            responsable_actual,
        ),

        "siguiente_accion": trazabilidad["siguiente_accion"],
        "visita_numero": visita.numero_visita if visita else None,
        "fecha_programada": visita.fecha_programada if visita else None,
        "hora_programada": visita.hora_programada if visita else None,
        "personal_programado": responsables,
        "alertas": trazabilidad["alertas"],

        "ultimo_movimiento": trazabilidad.get(
            "ultimo_movimiento"
        ),

        "url": (
            reverse(
                "ventas:expediente_detail",
                args=[expediente.pk],
            )
            + "?embed=1&origen=seguimiento"
        ),
    }


def _clave_orden_seguimiento(fila):
    """
    Permite ordenar juntos eventos DateField y DateTimeField.
    """

    movimiento = fila.get("ultimo_movimiento") or {}
    fecha = movimiento.get("fecha")

    if not fecha:
        return (0, 0, 0, 0, 0, 0)

    return (
        fecha.year,
        fecha.month,
        fecha.day,
        getattr(fecha, "hour", 0),
        getattr(fecha, "minute", 0),
        getattr(fecha, "second", 0),
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("VENTAS", "ver"),
        ("PROYECTOS", "ver"),
        ("DIRECCION", "ver"),
    ],
    denegar_con_403=True,
)
def seguimiento_servicios_index(request):
    q = request.GET.get("q", "").strip()
    etapa = request.GET.get("etapa", "").strip()

    responsable = (
        request.GET
        .get("responsable", "")
        .strip()
        .upper()
    )

    estado_general = (
        request.GET
        .get("estado_general", "")
        .strip()
        .upper()
    )

    # =========================================================
    # EXPEDIENTES FORMALES
    # =========================================================

    expedientes = (
        ExpedienteServicio.objects
        .select_related(
            "cliente",
            "contacto",
            "direccion_servicio",
            "responsable_ventas",
            "cotizador_responsable",
            "creado_por",
        )
        .filter(
            activo=True,
        )
        .order_by(
            "-creado_en",
            "-pk",
        )
    )

    # =========================================================
    # SITE SURVEYS TODAVÍA SIN EXPEDIENTE
    # =========================================================

    site_surveys_previos = (
        SiteSurveyEntrada.objects
        .select_related(
            "cliente_vinculado",
            "revisado_por",
        )
        .filter(
            activo=True,
            expediente__isnull=True,
        )
        .exclude(
            estado=SiteSurveyEntrada.Estado.DESCARTADO,
        )
        .order_by(
            "-recibido_en",
            "-pk",
        )
    )

    # =========================================================
    # BÚSQUEDA
    # =========================================================

    if q:
        expedientes = expedientes.filter(
            Q(folio__icontains=q)
            | Q(
                cliente__nombre_comercial__icontains=q
            )
            | Q(
                descripcion_solicitud__icontains=q
            )
            | Q(
                site_survey_externo_id__icontains=q
            )
            | Q(
                cotizaciones__folio__icontains=q
            )
            | Q(
                cotizaciones__asunto__icontains=q
            )
            | Q(
                site_surveys_entrada__folio_externo__icontains=q
            )
        ).distinct()

        site_surveys_previos = site_surveys_previos.filter(
            Q(folio_externo__icontains=q)
            | Q(titulo_proyecto__icontains=q)
            | Q(cliente_nombre__icontains=q)
            | Q(cliente_contacto__icontains=q)
            | Q(cliente_direccion__icontains=q)
        )

    # =========================================================
    # CONSTRUIR FILAS
    # =========================================================

    filas = [
        _fila_seguimiento_expediente(
            expediente,
            request.user,
        )
        for expediente in expedientes
    ]

    filas.extend(
        _fila_seguimiento_site_survey(site_survey)
        for site_survey in site_surveys_previos
    )

    # =========================================================
    # KPI
    # =========================================================

    kpis = {
        "en_proceso": sum(
            1
            for fila in filas
            if fila["estado_general"] == "EN_PROCESO"
        ),

        "requiere_atencion": sum(
            1
            for fila in filas
            if fila["estado_general"]
            == "REQUIERE_ATENCION"
        ),

        "terminados": sum(
            1
            for fila in filas
            if fila["estado_general"] == "TERMINADO"
        ),

        "total": len(filas),
    }

    # =========================================================
    # VALIDAR FILTROS
    # =========================================================

    codigos_etapas = set(ETAPAS.keys())

    responsables_validos = {
        "VENTAS",
        "DIRECCION",
        "PROYECTOS",
        "ALMACEN",
        "INSTALADORES",
        "TERMINADO",
    }

    estados_validos = {
        "EN_PROCESO",
        "REQUIERE_ATENCION",
        "TERMINADO",
    }

    if etapa not in codigos_etapas:
        etapa = ""

    if responsable not in responsables_validos:
        responsable = ""

    if estado_general not in estados_validos:
        estado_general = ""

    # =========================================================
    # APLICAR FILTROS
    # =========================================================

    if etapa:
        filas = [
            fila
            for fila in filas
            if fila["etapa_actual"]["codigo"] == etapa
        ]

    if responsable:
        filas = [
            fila
            for fila in filas
            if fila["responsable_actual"] == responsable
        ]

    if estado_general:
        filas = [
            fila
            for fila in filas
            if fila["estado_general"] == estado_general
        ]

    # =========================================================
    # ORDEN
    # =========================================================

    filas.sort(
        key=_clave_orden_seguimiento,
        reverse=True,
    )

    # =========================================================
    # PAGINACIÓN
    # =========================================================

    paginator = Paginator(
        filas,
        20,
    )

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    # =========================================================
    # CONTEXTO
    # =========================================================

    context = {
        "page_obj": page_obj,
        "total_resultados": paginator.count,

        "q": q,
        "etapa": etapa,
        "responsable": responsable,
        "estado_general": estado_general,

        "kpis": kpis,

        "etapas": [
            (
                codigo,
                definicion.nombre,
            )
            for codigo, definicion in ETAPAS.items()
        ],

        "responsables": [
            ("VENTAS", "Ventas"),
            ("DIRECCION", "Dirección"),
            ("PROYECTOS", "Proyectos"),
            ("ALMACEN", "Almacén"),
            ("INSTALADORES", "En sitio"),
            ("TERMINADO", "Terminado"),
        ],

        "estados_generales": [
            ("EN_PROCESO", "En proceso"),
            (
                "REQUIERE_ATENCION",
                "Requiere atención",
            ),
            ("TERMINADO", "Terminado"),
        ],
    }

    return render(
        request,
        "ventas/seguimiento/index.html",
        context,
    )

@login_required
@permiso_modulo_required("VENTAS", "ver")
def expedientes_index(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    origen = request.GET.get("origen", "").strip()

    expedientes = (
        ExpedienteServicio.objects.select_related(
            "cliente",
            "contacto",
            "direccion_servicio",
            "responsable_ventas",
            "cotizador_responsable",
            "creado_por",
        )
        .filter(activo=True)
        .order_by("-creado_en", "-id")
    )

    if not es_jefatura_ventas(request.user):
        expedientes = expedientes.filter(
            Q(cotizador_responsable=request.user)
            | Q(cotizaciones__creada_por=request.user, cotizaciones__activo=True)
        ).distinct()

    if q:
        expedientes = expedientes.filter(
            Q(folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(contacto__nombre__icontains=q)
            | Q(descripcion_solicitud__icontains=q)
            | Q(site_survey_externo_id__icontains=q)
        )

    if estado:
        expedientes = expedientes.filter(estado=estado)

    if origen:
        expedientes = expedientes.filter(origen_solicitud=origen)

    context = {
        "expedientes": expedientes,
        "q": q,
        "estado": estado,
        "origen": origen,
        "estados_expediente": ExpedienteServicio.EstadoExpediente.choices,
        "origenes_solicitud": ExpedienteServicio.OrigenSolicitud.choices,
    }

    return render(request, "ventas/expedientes/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "crear")
@transaction.atomic
def expediente_create(request):
    responsable_ventas = obtener_responsable_ventas_fijo()
    if not responsable_ventas:
        messages.error(
            request,
            "Debe existir exactamente una jefatura activa de Ventas antes de crear expedientes.",
        )
        return redirect(f"{reverse('ventas:index')}?embed=1")
    desde_asistente = (
        request.GET.get("asistente") == "1" or request.POST.get("asistente") == "1"
    )
    desde_cliente = (
        request.GET.get("origen") == "cliente"
        or request.POST.get("origen") == "cliente"
    )
    cliente_origen_id = (
        request.GET.get("cliente") or request.POST.get("cliente_origen_id")
    )
    cliente_inicial = Cliente.objects.filter(
        pk=cliente_origen_id, activo=True
    ).first()
    if request.method == "POST":
        form = ExpedienteServicioForm(
            request.POST,
            request.FILES,
            usuario_actual=request.user,
        )

        if form.is_valid():
            expediente = form.save(commit=False)
            expediente.creado_por = request.user
            expediente.responsable_ventas = responsable_ventas
            expediente.estado = (
                ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY
                if expediente.requiere_site_survey
                else ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
            )
            expediente.save()
            registrar_evento_ventas(
                accion="EXPEDIENTE_CREADO",
                descripcion="Se creó un expediente de servicio.",
                actor=request.user,
                entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                entidad_etiqueta=expediente.folio,
                expediente=expediente,
                despues={"estado": estado_expediente(expediente)},
                referencias={"cliente_id": expediente.cliente_id},
                clave_deduplicacion=f"ventas:expediente:creado:{expediente.pk}",
            )

            messages.success(
                request,
                f'Expediente "{expediente.folio}" registrado correctamente.',
            )

            return redirect("ventas:expediente_detail", pk=expediente.pk)
    else:
        contacto_inicial = None
        direccion_inicial = None

        if cliente_inicial:
            contacto_inicial = cliente_inicial.contactos.filter(
                activo=True,
            ).order_by("-principal", "nombre", "pk").first()
            direccion_inicial = cliente_inicial.direcciones.filter(
                activo=True,
                tipo=DireccionCliente.TipoDireccion.SERVICIO,
            ).order_by("-principal", "nombre_referencia", "pk").first()

        form = ExpedienteServicioForm(
            usuario_actual=request.user,
            initial={
                "cliente": cliente_inicial,
                "contacto": contacto_inicial,
                "direccion_servicio": direccion_inicial,
                "telefono_contacto": (
                    getattr(contacto_inicial, "telefono", None)
                    or getattr(cliente_inicial, "telefono", None)
                    or ""
                ),
                "correo_contacto": (
                    getattr(contacto_inicial, "correo", None)
                    or getattr(cliente_inicial, "correo", None)
                    or ""
                ),
                "requiere_site_survey": True,
                "activo": True,
            },
        )

    context = {
        "form": form,
        "titulo": "Nuevo expediente de servicio",
        "modo": "crear",
        "desde_asistente": desde_asistente,
        "desde_cliente": desde_cliente and cliente_inicial is not None,
        "cliente_origen": cliente_inicial,
        "responsable_ventas_fijo": responsable_ventas,
    }

    return render(request, "ventas/expedientes/form.html", context)


@login_required
@permiso_cualquier_modulo_required(
    [
        ("VENTAS", "ver"),
        ("PROYECTOS", "ver"),
        ("DIRECCION", "ver"),
    ],
    denegar_con_403=True,
)
def expediente_detail(request, pk):
    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_related(
            "cliente",
            "contacto",
            "direccion_servicio",
            "responsable_ventas",
            "cotizador_responsable",
            "creado_por",
        ).prefetch_related(
            "cotizaciones",
        ),
        pk=pk,
    )

    if usuario_tiene_permiso(request.user, "VENTAS", "ver") and not (
        es_jefatura_ventas(request.user)
        or usuario_tiene_permiso(request.user, "PROYECTOS", "ver")
        or usuario_tiene_permiso(request.user, "DIRECCION", "ver")
        or puede_ver_expediente_cotizador(request.user, expediente)
    ):
        raise PermissionDenied("El expediente no está asignado a tu bandeja.")

    # =========================================================
    # SITE SURVEY RELACIONADO
    # =========================================================

    site_survey = (
        expediente.site_surveys_entrada
        .filter(activo=True)
        .order_by(
            "-recibido_en",
            "-pk",
        )
        .first()
    )

    # =========================================================
    # CONTEXTO DE NAVEGACIÓN
    # =========================================================

    cotizacion_origen_id = (
        request.GET.get(
            "cotizacion_id",
            "",
        )
        .strip()
    )

    site_survey_origen_id = (
        request.GET.get(
            "site_survey_id",
            "",
        )
        .strip()
    )

    if not cotizacion_origen_id.isdigit():
        cotizacion_origen_id = ""

    if not site_survey_origen_id.isdigit():
        site_survey_origen_id = ""

    if cotizacion_origen_id and not expediente.cotizaciones.filter(
        pk=cotizacion_origen_id
    ).exists():
        cotizacion_origen_id = ""

    if site_survey_origen_id and not expediente.site_surveys_entrada.filter(
        pk=site_survey_origen_id,
        activo=True,
    ).exists():
        site_survey_origen_id = ""

    cotizacion_origen_contexto = (
        request.GET.get(
            "cotizacion_origen",
            "",
        )
        .strip()
    )

    if cotizacion_origen_contexto not in {
        "envio",
        "versiones",
        "aceptadas",
        "proyectos_aprobadas",
        "site_survey",
    }:
        cotizacion_origen_contexto = ""

    origen = (
        request.GET.get(
            "origen",
            "",
        )
        .strip()
    )

    puede_ver_ventas = usuario_tiene_permiso(request.user, "VENTAS", "ver")
    puede_ver_proyectos = usuario_tiene_permiso(request.user, "PROYECTOS", "ver")
    puede_ver_direccion = usuario_tiene_permiso(request.user, "DIRECCION", "ver")

    if origen == "seguimiento":
        url_volver = f"{reverse('ventas:seguimiento_servicios')}?embed=1"
        etiqueta_volver = "Volver a seguimiento"
    elif origen == "cotizacion" and cotizacion_origen_id:
        if puede_ver_ventas:
            url_volver = (
                f"{reverse('ventas:cotizacion_detail', args=[cotizacion_origen_id])}"
                f"?embed=1{('&origen=' + cotizacion_origen_contexto) if cotizacion_origen_contexto else ''}"
            )
        else:
            url_volver = (
                f"{reverse('ventas:cotizacion_consulta_transversal', args=[cotizacion_origen_id])}"
                f"?embed=1&expediente_id={expediente.pk}"
            )
        etiqueta_volver = "Volver a cotización"
    elif origen == "site_survey" and site_survey_origen_id:
        if puede_ver_ventas:
            url_volver = (
                f"{reverse('ventas:site_survey_detail', args=[site_survey_origen_id])}"
                "?embed=1"
            )
        else:
            url_volver = (
                f"{reverse('ventas:site_survey_consulta_transversal', args=[site_survey_origen_id])}"
                f"?embed=1&expediente_id={expediente.pk}"
            )
        etiqueta_volver = "Volver al Site Survey"
    elif puede_ver_ventas:
        url_volver = f"{reverse('ventas:expedientes')}?embed=1"
        etiqueta_volver = "Volver a expedientes"
    elif puede_ver_proyectos:
        url_volver = f"{reverse('proyectos:cotizaciones_aprobadas')}?embed=1"
        etiqueta_volver = "Volver a Proyectos"
    elif puede_ver_direccion:
        url_volver = f"{reverse('direccion:programacion_servicios')}?embed=1"
        etiqueta_volver = "Volver a programación"

    # =========================================================
    # TRAZABILIDAD DEL SERVICIO
    # =========================================================

    trazabilidad = obtener_trazabilidad_servicio(
        expediente,
        usuario=request.user,
    )

    # =========================================================
    # CONTEXTO
    # =========================================================

    context = {
        "expediente": expediente,
        "alcance_edicion_expediente": puede_ver_expediente_cotizador(request.user, expediente),

        "cotizaciones": (
            expediente.cotizaciones
            .all()
            .order_by(
                "-creado_en",
                "-id",
            )
        ),

        "origen": origen,

        "cotizacion_origen_id": cotizacion_origen_id,
        "cotizacion_origen_contexto": cotizacion_origen_contexto,
        "site_survey_origen_id": site_survey_origen_id,
        "url_volver": url_volver,
        "etiqueta_volver": etiqueta_volver,

        "site_survey": site_survey,

        "expediente_cerrado": (
            expediente.estado
            == ExpedienteServicio.EstadoExpediente.CERRADO
        ),

        # Seguimiento / trazabilidad
        "trazabilidad": trazabilidad,
    }

    return render(
        request,
        "ventas/expedientes/detail.html",
        context,
    )

@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def expediente_update(request, pk):
    expediente = get_object_or_404(ExpedienteServicio.objects.select_for_update(), pk=pk)
    # El permiso del modulo no sustituye el alcance comercial del expediente.
    if not puede_ver_expediente_cotizador(request.user, expediente):
        raise PermissionDenied("El expediente no está asignado a tu bandeja.")

    if expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        if request.method == "POST":
            raise PermissionDenied(
                "El expediente está cerrado y no admite modificaciones ordinarias."
            )

        messages.warning(
            request,
            "El expediente está cerrado. Su información solo puede consultarse.",
        )
        return redirect(
            f"{reverse('ventas:expediente_detail', args=[pk])}?embed=1"
        )
    responsable_ventas = obtener_responsable_ventas_fijo()
    if not responsable_ventas:
        messages.error(
            request,
            "Debe existir exactamente una jefatura activa de Ventas para editar el expediente.",
        )
        return redirect(f"{reverse('ventas:expediente_detail', args=[pk])}?embed=1")

    if request.method == "POST":
        form = ExpedienteServicioForm(
            request.POST,
            request.FILES,
            instance=expediente,
            usuario_actual=request.user,
        )

        if form.is_valid():
            antes = estado_expediente(expediente)
            campos = list(form.changed_data)
            expediente = form.save(commit=False)
            expediente.responsable_ventas = responsable_ventas
            expediente.save()
            if expediente.estado in (
                ExpedienteServicio.EstadoExpediente.SOLICITUD_RECIBIDA,
                ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
                ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            ):
                expediente.estado = (
                    ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY
                    if expediente.requiere_site_survey
                    else ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
                )
                expediente.save(update_fields=["estado", "actualizado_en"])
            despues = estado_expediente(expediente)
            if campos:
                registrar_evento_ventas(
                    accion="EXPEDIENTE_EDITADO",
                    descripcion="Se actualizó un expediente de servicio.",
                    actor=request.user,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                    entidad_etiqueta=expediente.folio,
                    expediente=expediente,
                    antes={"estado": antes},
                    despues={"estado": despues},
                    metadatos={"campos_modificados": campos},
                )
            if antes.get("estado") != despues.get("estado"):
                registrar_evento_ventas(
                    accion="EXPEDIENTE_ESTADO_CAMBIADO",
                    descripcion="Cambió el estado de un expediente.",
                    actor=request.user,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                    entidad_etiqueta=expediente.folio,
                    expediente=expediente,
                    antes={"estado": antes},
                    despues={"estado": despues},
                    metadatos={"causa": "EDICION_EXPEDIENTE"},
                )
            messages.success(
                request, f'Expediente "{expediente.folio}" actualizado correctamente.'
            )
            return redirect("ventas:expediente_detail", pk=expediente.pk)
    else:
        form = ExpedienteServicioForm(
            instance=expediente,
            usuario_actual=request.user,
        )

    context = {
        "form": form,
        "expediente": expediente,
        "titulo": "Editar expediente de servicio",
        "modo": "editar",
        "responsable_ventas_fijo": responsable_ventas,
    }

    return render(request, "ventas/expedientes/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def buscar_productos_almacen_ajax(request):
    q = request.GET.get("q", "").strip()

    if len(q) < 2:
        return JsonResponse({"results": []})

    productos = ProductoAlmacen.objects.select_related(
        "categoria",
        "unidad",
        "ubicacion_predeterminada",
    ).filter(activo=True)

    terminos = q.split()

    for termino in terminos:
        productos = productos.filter(
            Q(codigo__icontains=termino)
            | Q(sku__icontains=termino)
            | Q(codigo_barras__icontains=termino)
            | Q(nombre__icontains=termino)
            | Q(descripcion__icontains=termino)
            | Q(marca__icontains=termino)
            | Q(modelo__icontains=termino)
            | Q(numero_parte__icontains=termino)
            | Q(categoria__nombre__icontains=termino)
            | Q(ubicacion_predeterminada__nombre__icontains=termino)
            | Q(ubicacion_predeterminada__codigo__icontains=termino)
        )

    productos = productos.order_by("nombre")[:15]

    resultados = []

    for producto in productos:
        ubicacion = "Sin ubicación"

        if (
            producto.ubicacion_predeterminada
            and producto.ubicacion_predeterminada.es_operativa
        ):
            ubicacion = producto.ubicacion_predeterminada.etiqueta_completa

            if producto.ubicacion_predeterminada.codigo:
                ubicacion = f"{producto.ubicacion_predeterminada.codigo} · {ubicacion}"

        categoria = producto.categoria.nombre if producto.categoria else "Sin categoría"
        unidad = producto.unidad.nombre if producto.unidad else ""

        resultados.append(
            {
                "id": producto.id,
                "codigo": producto.codigo or "",
                "nombre": producto.nombre,
                "marca": producto.marca or "",
                "modelo": producto.modelo or "",
                "categoria": categoria,
                "unidad": unidad,
                "ubicacion": ubicacion,
                "stock": str(producto.stock_disponible),
                "label": f"{producto.codigo} - {producto.nombre}",
            }
        )

    return JsonResponse({"results": resultados})


@login_required
@permiso_modulo_required("VENTAS", "ver")
def consultar_existencia_detalle_ajax(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related(
            "cotizacion",
            "producto_cotizable__producto_almacen_relacionado",
        ),
        pk=pk,
        activo=True,
    )

    producto_cotizable = detalle.producto_cotizable
    if not producto_cotizable:
        return JsonResponse(
            {
                "ok": False,
                "message": "Esta partida no pertenece al catálogo de productos.",
            },
            status=400,
        )

    producto_almacen = producto_cotizable.producto_almacen_relacionado
    if not producto_almacen:
        return JsonResponse(
            {
                "ok": False,
                "message": "Esta partida no tiene un producto de Almacén relacionado.",
            },
            status=400,
        )

    resultado = consultar_disponibilidad_producto(
        producto_almacen,
        detalle.cantidad,
    )

    def decimal_texto(valor):
        return format(valor, "f")

    return JsonResponse(
        {
            "ok": True,
            "informativo": True,
            "aviso": (
                "La disponibilidad corresponde al estado actual del almacén y "
                "puede cambiar hasta que el material sea reservado."
            ),
            "detalle": {
                "id": detalle.pk,
                "partida": detalle.partida,
                "cantidad_cotizada": decimal_texto(resultado["cantidad_requerida"]),
            },
            "producto": {
                "id": producto_almacen.pk,
                "codigo": producto_almacen.codigo,
                "nombre": producto_almacen.nombre,
                "activo": producto_almacen.activo,
            },
            "stock": {
                "total": decimal_texto(resultado["stock_total"]),
                "reservado": decimal_texto(resultado["stock_reservado"]),
                "disponible": decimal_texto(resultado["stock_disponible"]),
            },
            "estado": {
                "clave": resultado["estado"],
                "etiqueta": resultado["estado_etiqueta"],
                "mensaje": resultado["mensaje"],
            },
            "existencias": [
                {
                    "id": existencia["existencia_id"],
                    "cantidad_total": decimal_texto(existencia["cantidad_total"]),
                    "cantidad_reservada": decimal_texto(
                        existencia["cantidad_reservada"]
                    ),
                    "cantidad_disponible": decimal_texto(
                        existencia["cantidad_disponible"]
                    ),
                    "almacen": existencia["almacen"],
                    "ubicacion": existencia["ubicacion"],
                }
                for existencia in resultado["existencias"]
            ],
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "ver")
def catalogo_index(request):
    q = request.GET.get("q", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    estado = request.GET.get("estado", "").strip()
    relacion_almacen = request.GET.get("relacion_almacen", "").strip()

    productos = (
        ProductoCotizable.objects.select_related(
            "clave_sat",
            "unidad_sat",
            "producto_almacen_relacionado",
            "producto_almacen_relacionado__categoria",
            "producto_almacen_relacionado__unidad",
            "producto_almacen_relacionado__ubicacion_predeterminada",
        )
        .all()
        .order_by("nombre")
    )

    if q:
        productos = productos.filter(
            Q(codigo_interno__icontains=q)
            | Q(nombre__icontains=q)
            | Q(descripcion_cotizacion__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(clave_sat__clave__icontains=q)
            | Q(clave_sat__descripcion__icontains=q)
            | Q(unidad_sat__clave__icontains=q)
            | Q(unidad_sat__descripcion__icontains=q)
            | Q(producto_almacen_relacionado__codigo__icontains=q)
            | Q(producto_almacen_relacionado__sku__icontains=q)
            | Q(producto_almacen_relacionado__codigo_barras__icontains=q)
            | Q(producto_almacen_relacionado__nombre__icontains=q)
            | Q(producto_almacen_relacionado__marca__icontains=q)
            | Q(producto_almacen_relacionado__modelo__icontains=q)
            | Q(producto_almacen_relacionado__numero_parte__icontains=q)
            | Q(
                producto_almacen_relacionado__ubicacion_predeterminada__nombre__icontains=q
            )
            | Q(
                producto_almacen_relacionado__ubicacion_predeterminada__codigo__icontains=q
            )
        )

    if tipo:
        productos = productos.filter(tipo=tipo)

    if estado == "activos":
        productos = productos.filter(activo=True)

    elif estado == "inactivos":
        productos = productos.filter(activo=False)

    elif estado == "precio_pendiente":
        productos = productos.filter(requiere_actualizacion_precio=True)

    if relacion_almacen == "relacionados":
        productos = productos.filter(producto_almacen_relacionado__isnull=False)

    elif relacion_almacen == "sin_relacion":
        productos = productos.filter(producto_almacen_relacionado__isnull=True)

    context = {
        "productos": productos,
        "q": q,
        "tipo": tipo,
        "estado": estado,
        "relacion_almacen": relacion_almacen,
        "tipos_producto": ProductoCotizable.TipoConcepto.choices,
    }

    return render(request, "ventas/catalogo/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "crear")
def producto_create(request):
    if request.method == "POST":
        form = ProductoCotizableForm(request.POST, request.FILES)

        if form.is_valid():
            producto = form.save()
            messages.success(
                request,
                f'Producto/servicio "{producto.nombre}" registrado correctamente.',
            )
            return redirect("ventas:producto_detail", pk=producto.pk)
    else:
        form = ProductoCotizableForm(
            initial={
                "activo": True,
                "mostrar_imagen_cotizacion": True,
                "margen_predeterminado": 35,
            }
        )

    context = {
        "form": form,
        "titulo": "Nuevo producto o servicio",
        "modo": "crear",
    }

    return render(request, "ventas/catalogo/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def producto_detail(request, pk):
    producto = get_object_or_404(
        ProductoCotizable.objects.select_related(
            "clave_sat",
            "unidad_sat",
        ).prefetch_related("precios"),
        pk=pk,
    )

    precios = producto.precios.all().order_by("-fecha_vigencia", "-creado_en")

    context = {
        "producto": producto,
        "precios": precios,
        "precio_vigente": producto.precio_vigente,
    }

    return render(request, "ventas/catalogo/detail.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def producto_update(request, pk):
    producto = get_object_or_404(ProductoCotizable, pk=pk)

    if request.method == "POST":
        form = ProductoCotizableForm(request.POST, request.FILES, instance=producto)

        if form.is_valid():
            producto = form.save()
            messages.success(
                request,
                f'Producto/servicio "{producto.nombre}" actualizado correctamente.',
            )
            return redirect("ventas:producto_detail", pk=producto.pk)
    else:
        form = ProductoCotizableForm(instance=producto)

    context = {
        "form": form,
        "producto": producto,
        "titulo": "Editar producto o servicio",
        "modo": "editar",
    }

    return render(request, "ventas/catalogo/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def precio_producto_create(request, producto_pk):
    producto = get_object_or_404(ProductoCotizable, pk=producto_pk)

    if request.method == "POST":
        form = PrecioProductoCotizableForm(request.POST)

        if form.is_valid():
            precio = form.save(commit=False)
            precio.producto = producto
            precio.actualizado_por = request.user
            precio.save()

            messages.success(request, "Precio registrado correctamente.")
            return redirect("ventas:producto_detail", pk=producto.pk)
    else:
        form = PrecioProductoCotizableForm(
            initial={
                "vigente": True,
                "activo": True,
            }
        )

    context = {
        "form": form,
        "producto": producto,
        "titulo": "Nuevo precio",
        "modo": "crear",
    }

    return render(request, "ventas/catalogo/precio_form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def precio_producto_update(request, pk):
    precio = get_object_or_404(
        PrecioProductoCotizable.objects.select_related("producto"), pk=pk
    )

    producto = precio.producto

    if request.method == "POST":
        form = PrecioProductoCotizableForm(request.POST, instance=precio)

        if form.is_valid():
            precio = form.save(commit=False)
            precio.actualizado_por = request.user
            precio.save()

            messages.success(request, "Precio actualizado correctamente.")
            return redirect("ventas:producto_detail", pk=producto.pk)
    else:
        form = PrecioProductoCotizableForm(instance=precio)

    context = {
        "form": form,
        "producto": producto,
        "precio": precio,
        "titulo": "Editar precio",
        "modo": "editar",
    }

    return render(request, "ventas/catalogo/precio_form.html", context)


def obtener_servicios_sugeridos(cotizacion):
    detalles = cotizacion.detalles.select_related("producto_cotizable").filter(
        activo=True, producto_cotizable__isnull=False
    )

    productos_en_cotizacion_ids = set(
        detalles.values_list("producto_cotizable_id", flat=True)
    )

    servicios_ya_agregados_ids = set(
        detalles.filter(
            tipo__in=[
                CotizacionDetalle.TipoConcepto.SERVICIO,
                CotizacionDetalle.TipoConcepto.MANO_OBRA,
            ]
        ).values_list("producto_cotizable_id", flat=True)
    )
    reglas_ignoradas_ids = set(
        cotizacion.sugerencias_ignoradas.values_list("regla_id", flat=True)
    )

    reglas = (
        ReglaSugerenciaServicio.objects.select_related("servicio_sugerido")
        .prefetch_related("productos_detonadores")
        .filter(
            activo=True,
            servicio_sugerido__activo=True,
            servicio_sugerido__tipo__in=[
                ProductoCotizable.TipoConcepto.SERVICIO,
                ProductoCotizable.TipoConcepto.MANO_OBRA,
            ],
        )
        .order_by("-prioridad", "nombre")
    )

    sugerencias = []

    for regla in reglas:
        if regla.id in reglas_ignoradas_ids:
            continue

        servicio = regla.servicio_sugerido

        if servicio.id in servicios_ya_agregados_ids:
            continue

        detonadores = list(regla.productos_detonadores.filter(activo=True))

        if not detonadores:
            continue

        detonadores_ids = {producto.id for producto in detonadores}

        coincidencias_ids = productos_en_cotizacion_ids.intersection(detonadores_ids)

        minimo = regla.cantidad_minima_coincidencias or 1

        if len(coincidencias_ids) >= minimo:
            productos_detectados = [
                producto for producto in detonadores if producto.id in coincidencias_ids
            ]

            sugerencias.append(
                {
                    "regla": regla,
                    "servicio": servicio,
                    "productos_detectados": productos_detectados,
                    "coincidencias": len(coincidencias_ids),
                    "total_detonadores": len(detonadores),
                }
            )

    return sugerencias


@login_required
@permiso_cualquier_modulo_required(
    [("VENTAS", "ver"), ("PROYECTOS", "ver"), ("DIRECCION", "autorizar")],
    denegar_con_403=True,
)
def cotizacion_pdf(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
        ),
        pk=pk,
        activo=True,
    )

    detalles = (
        cotizacion.detalles.select_related(
            "producto_cotizable__producto_almacen_relacionado"
        )
        .filter(activo=True)
        .order_by("partida", "id")
    )
    contacto_principal = obtener_contacto_principal_cliente(cotizacion.cliente)

    direccion_principal = None

    if cotizacion.cliente and hasattr(cotizacion.cliente, "direcciones"):
        direccion_principal = (
            cotizacion.cliente.direcciones.filter(activo=True)
            .order_by("-principal", "id")
            .first()
        )

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
        "request": request,
        "contacto_principal": contacto_principal,
        "direccion_principal": direccion_principal,
    }

    html_string = render_to_string(
        "ventas/cotizaciones/pdf/cotizacion_pdf.html", context
    )

    base_url = request.build_absolute_uri("/")
    pdf_file = HTML(
        string=html_string,
        base_url=base_url,
        url_fetcher=crear_url_fetcher_estaticos(base_url=base_url),
    ).write_pdf()

    response = HttpResponse(pdf_file, content_type="application/pdf")

    modo = request.GET.get("modo", "").strip()

    if modo == "inline":
        response["Content-Disposition"] = (
            f'inline; filename="cotizacion_{cotizacion.folio_presentacion}.pdf"'
        )
    else:
        response["Content-Disposition"] = (
            f'attachment; filename="cotizacion_{cotizacion.folio_presentacion}.pdf"'
        )

    return response


def cotizacion_puede_editar(cotizacion):
    return cotizacion.estado in [
        Cotizacion.EstadoCotizacion.BORRADOR,
        Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
    ]


@login_required
@permiso_modulo_required("VENTAS", "ver")
def adicionales_por_cotizar(request):
    conceptos = list(
        ConceptoAdicionalServicio.objects.filter(
            estado_proyectos=ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS
        ).select_related("expediente", "cotizacion_original", "preparacion")
    )
    for concepto in conceptos:
        concepto.saldo_pendiente = saldo_concepto(concepto)
    conceptos = [item for item in conceptos if item.saldo_pendiente > 0]
    return render(request, "ventas/adicionales_index.html", {"conceptos": conceptos})


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@proteger_creacion_cotizacion
@transaction.atomic
def cotizacion_adicional_crear(request, original_pk):
    original = get_object_or_404(Cotizacion.objects.select_for_update(), pk=original_pk, activo=True)
    raiz = original.cotizacion_original or original
    nueva = Cotizacion(
        tipo_cotizacion=Cotizacion.TipoCotizacion.ADICIONAL,
        cotizacion_original=raiz,
        expediente=raiz.expediente, cliente=raiz.cliente,
        tipo_formato=raiz.tipo_formato, membrete=raiz.membrete,
        condicion_pago=raiz.condicion_pago, asunto=f"Adicional a {raiz.folio}",
        porcentaje_ganancia=raiz.porcentaje_ganancia,
        iva_porcentaje=raiz.iva_porcentaje,
        vigencia_dias_habiles=raiz.vigencia_dias_habiles,
        tiempo_entrega=raiz.tiempo_entrega,
        condiciones_comerciales=raiz.condiciones_comerciales,
        estado=Cotizacion.EstadoCotizacion.BORRADOR,
        creada_por=request.user,
    )
    asignar_folio_cotizacion(
        nueva,
        usuario=request.user,
        accion_permiso="editar",
    )
    registrar_evento_ventas(
        accion="COTIZACION_ADICIONAL_CREADA",
        descripcion=f"Se creó la cotización adicional {nueva.folio}.",
        actor=request.user, cotizacion=nueva,
        entidad_tipo="ventas.Cotizacion", entidad_id=nueva.pk,
        entidad_etiqueta=nueva.folio,
        despues={"estado": estado_cotizacion(nueva), "totales": totales_cotizacion(nueva)},
        referencias={"cotizacion_origen_id": raiz.pk},
        metadatos={"tipo_cotizacion": nueva.tipo_cotizacion, "numero_version": nueva.version},
        clave_deduplicacion=f"ventas:cotizacion-adicional:creada:{nueva.pk}",
    )
    messages.success(request, "Cotización adicional creada sin generar logística.")
    return redirect("ventas:cotizacion_detail", pk=nueva.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_adicional_importar(request, pk, concepto_pk):
    try:
        importar_concepto_adicional(
            cotizacion_id=pk, concepto_id=concepto_pk,
            cantidad=request.POST.get("cantidad"), usuario=request.user,
            producto_cotizable_id=request.POST.get("producto_cotizable") or None,
            sin_costo=request.POST.get("sin_costo") == "1",
        )
        messages.success(request, "Concepto adicional incorporado.")
    except (ValidationError, ValueError) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    return redirect("ventas:cotizacion_detail", pk=pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_adicional_importar_varios(request, pk):
    ids = request.POST.getlist("conceptos")
    if request.POST.get("accion") == "todos":
        cotizacion = get_object_or_404(Cotizacion, pk=pk)
        ids = list(ConceptoAdicionalServicio.objects.filter(
            cotizacion_original=cotizacion.cotizacion_original,
            estado_proyectos=ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS,
        ).values_list("pk", flat=True))
    agregados = 0
    for concepto_id in ids:
        concepto = ConceptoAdicionalServicio.objects.select_for_update().get(pk=concepto_id)
        saldo = saldo_concepto(concepto)
        if saldo <= 0:
            continue
        importar_concepto_adicional(
            cotizacion_id=pk, concepto_id=concepto.pk, cantidad=saldo,
            usuario=request.user, sin_costo=False,
        )
        agregados += 1
    messages.success(request, f"Se incorporaron {agregados} concepto(s) adicionales.")
    return redirect("ventas:cotizacion_detail", pk=pk)


def obtener_destino_imagen_desde_detalle(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related(
            "cotizacion",
            "producto_cotizable",
        ),
        pk=pk,
        activo=True,
    )

    cotizacion = detalle.cotizacion

    if not cotizacion_puede_editar(cotizacion):
        return (
            None,
            None,
            JsonResponse(
                {
                    "ok": False,
                    "codigo": "COTIZACION_BLOQUEADA",
                    "error": ("La cotización ya no se puede editar."),
                },
                status=403,
            ),
        )

    if detalle.es_servicio:
        return (
            None,
            None,
            JsonResponse(
                {
                    "ok": False,
                    "codigo": "IMAGEN_NO_PERMITIDA",
                    "error": ("Los servicios y la mano de obra " "no utilizan imagen."),
                },
                status=400,
            ),
        )

    if detalle.producto_cotizable:
        return (
            detalle,
            "producto",
            None,
        )

    return (
        detalle,
        "manual",
        None,
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_producto_imagen_guardar_ajax(request, pk):
    detalle, destino, error_response = obtener_destino_imagen_desde_detalle(
        request,
        pk,
    )

    if error_response:
        return error_response

    archivo = request.FILES.get("imagen")

    if not archivo:
        return JsonResponse(
            {
                "ok": False,
                "codigo": "ARCHIVO_AUSENTE",
                "error": "No se recibió ninguna imagen.",
            },
            status=400,
        )

    if archivo.size > 12 * 1024 * 1024:
        return JsonResponse(
            {
                "ok": False,
                "codigo": "ARCHIVO_DEMASIADO_GRANDE",
                "error": ("La imagen no puede superar los 12 MB."),
            },
            status=400,
        )

    try:
        imagen = Image.open(archivo)
        validar_dimensiones_imagen(imagen)

        imagen = ImageOps.exif_transpose(imagen)

        imagen.load()

    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        ValidationError,
        OSError,
        ValueError,
    ):
        return JsonResponse(
            {
                "ok": False,
                "codigo": "IMAGEN_INVALIDA",
                "error": ("El archivo recibido no es " "una imagen válida."),
            },
            status=400,
        )

    if imagen.mode not in ["RGB", "RGBA"]:
        imagen = imagen.convert("RGBA")

    imagen.thumbnail(
        (1400, 1400),
        Image.Resampling.LANCZOS,
    )

    buffer = BytesIO()

    imagen.save(
        buffer,
        format="PNG",
        optimize=True,
    )

    buffer.seek(0)

    # =====================================================
    # PRODUCTO DEL CATÁLOGO
    # =====================================================

    try:
        if destino == "producto":
            producto = detalle.producto_cotizable

            nombre_archivo = f"producto-{producto.pk}-" f"{uuid.uuid4().hex[:12]}.png"

            imagen_anterior = producto.imagen.name if producto.imagen else None

            storage = producto.imagen.storage

            producto.imagen.save(
                nombre_archivo,
                ContentFile(buffer.getvalue()),
                save=False,
            )

            producto.mostrar_imagen_cotizacion = True

            producto.save(
                update_fields=[
                    "imagen",
                    "mostrar_imagen_cotizacion",
                    "actualizado_en",
                ]
            )

            CotizacionDetalle.objects.filter(pk=detalle.pk).update(mostrar_imagen=True)

            if imagen_anterior and imagen_anterior != producto.imagen.name:
                try:
                    storage.delete(imagen_anterior)
                except Exception:
                    pass

            imagen_url = producto.imagen_url_protegida

    # =====================================================
    # CONCEPTO MANUAL
    # =====================================================

        else:
            nombre_archivo = f"concepto-{detalle.pk}-" f"{uuid.uuid4().hex[:12]}.png"

            imagen_anterior = detalle.imagen_manual.name if detalle.imagen_manual else None

            storage = detalle.imagen_manual.storage

            detalle.imagen_manual.save(
                nombre_archivo,
                ContentFile(buffer.getvalue()),
                save=False,
            )

            nueva_imagen = detalle.imagen_manual.name

        # IMPORTANTE:
        # usamos update() para que cambiar una fotografía
        # no invalide la validación de la cotización.
            CotizacionDetalle.objects.filter(pk=detalle.pk).update(
                imagen_manual=nueva_imagen,
                mostrar_imagen=True,
            )

            if imagen_anterior and imagen_anterior != nueva_imagen:
                try:
                    storage.delete(imagen_anterior)
                except Exception:
                    pass

            detalle.imagen_manual.name = nueva_imagen
            imagen_url = detalle.imagen_manual_url_protegida
    except (OSError, PermissionError):
        return JsonResponse(
            {
                "ok": False,
                "codigo": "ALMACENAMIENTO_NO_DISPONIBLE",
                "error": (
                    "No fue posible guardar la imagen en el almacenamiento privado. "
                    "Solicita revisar el volumen multimedia del laboratorio."
                ),
            },
            status=503,
        )

    return JsonResponse(
        {
            "ok": True,
            "message": ("Imagen guardada correctamente."),
            "detalle_id": detalle.pk,
            "destino": destino,
            "imagen_url": imagen_url,
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_producto_imagen_eliminar_ajax(request, pk):
    detalle, destino, error_response = obtener_destino_imagen_desde_detalle(
        request,
        pk,
    )

    if error_response:
        return error_response

    # =====================================================
    # PRODUCTO DEL CATÁLOGO
    # =====================================================

    if destino == "producto":
        producto = detalle.producto_cotizable

        if not producto.imagen:
            return JsonResponse(
                {
                    "ok": True,
                    "message": ("El producto ya no tiene imagen."),
                }
            )

        nombre_archivo = producto.imagen.name
        storage = producto.imagen.storage

        producto.imagen = None

        producto.save(
            update_fields=[
                "imagen",
                "actualizado_en",
            ]
        )

    # =====================================================
    # CONCEPTO MANUAL
    # =====================================================

    else:
        if not detalle.imagen_manual:
            return JsonResponse(
                {
                    "ok": True,
                    "message": ("El concepto ya no tiene imagen."),
                }
            )

        nombre_archivo = detalle.imagen_manual.name

        storage = detalle.imagen_manual.storage

        # Otra vez update() para no invalidar
        # la cotización solamente por una imagen.
        CotizacionDetalle.objects.filter(pk=detalle.pk).update(imagen_manual=None)

    try:
        storage.delete(nombre_archivo)
    except Exception:
        pass

    return JsonResponse(
        {
            "ok": True,
            "message": ("Imagen eliminada correctamente."),
            "detalle_id": detalle.pk,
            "destino": destino,
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_configuracion_ajax(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion,
        pk=pk,
        activo=True,
    )

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "codigo": "COTIZACION_BLOQUEADA",
                "error": (
                    "La cotización ya no se puede modificar "
                    "porque está bloqueada para edición."
                ),
            },
            status=403,
        )

    # =========================================================
    # DATOS RECIBIDOS
    # =========================================================

    asunto = request.POST.get(
        "asunto",
        "",
    ).strip()

    condicion_pago = request.POST.get(
        "condicion_pago",
        "",
    ).strip()

    membrete = request.POST.get("membrete", cotizacion.membrete).strip()

    tiempo_entrega = request.POST.get(
        "tiempo_entrega",
        "",
    ).strip()

    condiciones_comerciales = request.POST.get(
        "condiciones_comerciales",
        "",
    ).strip()

    aplicar_ganancia_partidas = (
        request.POST.get(
            "aplicar_ganancia_partidas",
            "",
        )
        == "1"
    )

    # =========================================================
    # VALIDACIONES
    # =========================================================

    if not asunto:
        return JsonResponse(
            {
                "ok": False,
                "error": "El asunto de la cotización es obligatorio.",
            },
            status=400,
        )

    if len(asunto) > 250:
        return JsonResponse(
            {
                "ok": False,
                "error": ("El asunto no puede exceder " "los 250 caracteres."),
            },
            status=400,
        )

    condiciones_pago_validas = {valor for valor, _ in Cotizacion.CondicionPago.choices}

    if membrete not in {valor for valor, _ in Cotizacion.Membrete.choices}:
        return JsonResponse(
            {"ok": False, "error": "El membrete seleccionado no es válido."},
            status=400,
        )

    if condicion_pago not in condiciones_pago_validas:
        return JsonResponse(
            {
                "ok": False,
                "error": "La condición de pago seleccionada no es válida.",
            },
            status=400,
        )

    porcentaje_ganancia = limpiar_decimal_post(
        request.POST.get("porcentaje_ganancia"),
        None,
    )

    iva_porcentaje = limpiar_decimal_post(
        request.POST.get("iva_porcentaje"),
        None,
    )

    if (
        porcentaje_ganancia is None
        or porcentaje_ganancia < Decimal("0.00")
        or porcentaje_ganancia > Decimal("999.99")
    ):
        return JsonResponse(
            {
                "ok": False,
                "error": ("El porcentaje de ganancia debe estar " "entre 0 y 999.99."),
            },
            status=400,
        )

    if (
        iva_porcentaje is None
        or iva_porcentaje < Decimal("0.00")
        or iva_porcentaje > Decimal("999.99")
    ):
        return JsonResponse(
            {
                "ok": False,
                "error": ("El porcentaje de IVA debe estar " "entre 0 y 999.99."),
            },
            status=400,
        )

    try:
        vigencia_dias_habiles = int(
            request.POST.get(
                "vigencia_dias_habiles",
                "",
            )
        )
    except (TypeError, ValueError):
        return JsonResponse(
            {
                "ok": False,
                "error": "La vigencia debe ser un número entero.",
            },
            status=400,
        )

    if vigencia_dias_habiles <= 0:
        return JsonResponse(
            {
                "ok": False,
                "error": ("La vigencia debe ser mayor a cero."),
            },
            status=400,
        )

    if len(tiempo_entrega) > 150:
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "El tiempo de entrega no puede exceder " "los 150 caracteres."
                ),
            },
            status=400,
        )

    # =========================================================
    # ACTUALIZAR COTIZACIÓN
    # =========================================================

    cotizacion.asunto = asunto
    cotizacion.condicion_pago = condicion_pago
    cotizacion.porcentaje_ganancia = porcentaje_ganancia
    cotizacion.iva_porcentaje = iva_porcentaje
    cotizacion.vigencia_dias_habiles = vigencia_dias_habiles
    cotizacion.tiempo_entrega = tiempo_entrega
    cotizacion.condiciones_comerciales = condiciones_comerciales
    cotizacion.membrete = membrete

    cotizacion.save(
        update_fields=[
            "asunto",
            "condicion_pago",
            "porcentaje_ganancia",
            "iva_porcentaje",
            "vigencia_dias_habiles",
            "tiempo_entrega",
            "condiciones_comerciales",
            "membrete",
            "actualizado_en",
        ]
    )

    # =========================================================
    # APLICAR GANANCIA A PARTIDAS EXISTENTES
    # =========================================================

    partidas_actualizadas = 0

    if aplicar_ganancia_partidas:
        detalles = list(cotizacion.detalles.filter(activo=True))

        detalles_modificados = []

        for detalle in detalles:
            if detalle.es_servicio:
                # Los servicios tienen precio de venta directo; el margen
                # general solo se aplica a materiales/equipos.
                continue
            detalle.porcentaje_ganancia = porcentaje_ganancia
            detalle.precio_unitario = detalle.calcular_precio_unitario()
            detalle.importe = detalle.cantidad * detalle.precio_unitario

            detalles_modificados.append(detalle)

        if detalles_modificados:
            CotizacionDetalle.objects.bulk_update(
                detalles_modificados,
                [
                    "porcentaje_ganancia",
                    "precio_unitario",
                    "importe",
                ],
            )

            partidas_actualizadas = len(detalles_modificados)

    # =========================================================
    # RECALCULAR E INVALIDAR
    # =========================================================

    cotizacion.recalcular_totales()

    # Cualquier cambio comercial obliga a validar nuevamente.
    cotizacion.invalidar_validacion()

    return JsonResponse(
        {
            "ok": True,
            "mensaje": ("Configuración de la cotización " "actualizada correctamente."),
            "partidas_actualizadas": partidas_actualizadas,
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_validar_ajax(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
        ).prefetch_related(
            "detalles",
            "detalles__producto_cotizable",
            "detalles__producto_cotizable__producto_almacen_relacionado",
        ),
        pk=pk,
        activo=True,
    )

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "La cotización ya no se puede validar "
                    "porque está bloqueada para edición."
                ),
            },
            status=403,
        )

    resultado = validar_cotizacion(cotizacion)

    cotizacion.resultado_validacion = resultado

    if resultado["puede_validar"]:
        cotizacion.validada = True
        cotizacion.validada_en = timezone.now()
        cotizacion.validada_por = request.user
    else:
        cotizacion.validada = False
        cotizacion.validada_en = None
        cotizacion.validada_por = None

    cotizacion.save(
        update_fields=[
            "validada",
            "validada_en",
            "validada_por",
            "resultado_validacion",
            "actualizado_en",
        ]
    )

    return JsonResponse(
        {
            "ok": True,
            "validada": cotizacion.validada,
            "resultado": resultado,
            "mensaje": (
                "La cotización fue validada correctamente."
                if cotizacion.validada
                else "La cotización todavía tiene elementos pendientes."
            ),
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_duplicado_aceptar_ajax(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
        ).prefetch_related(
            "detalles",
            "detalles__producto_cotizable",
            "detalles__producto_cotizable__producto_almacen_relacionado",
        ),
        pk=pk,
        activo=True,
    )

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "La cotización ya no se puede modificar "
                    "porque está bloqueada para edición."
                ),
            },
            status=403,
        )

    firma = str(request.POST.get("firma", "")).strip()

    if not firma:
        return JsonResponse(
            {
                "ok": False,
                "error": "No se recibió la firma del duplicado.",
            },
            status=400,
        )

    # Validamos primero el estado REAL de la cotización.
    resultado_actual = validar_cotizacion(cotizacion)

    duplicado_actual = next(
        (
            duplicado
            for duplicado in resultado_actual.get(
                "duplicados",
                [],
            )
            if duplicado.get("firma") == firma
        ),
        None,
    )

    if not duplicado_actual:
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "El grupo duplicado ya no existe o cambió. "
                    "Vuelve a validar la cotización."
                ),
            },
            status=409,
        )

    aceptados = [
        str(valor) for valor in (cotizacion.duplicados_aceptados or []) if valor
    ]

    if firma not in aceptados:
        aceptados.append(firma)

    cotizacion.duplicados_aceptados = aceptados

    # Volvemos a validar con la decisión ya aplicada.
    resultado = validar_cotizacion(cotizacion)

    cotizacion.resultado_validacion = resultado

    if resultado["puede_validar"]:
        cotizacion.validada = True
        cotizacion.validada_en = timezone.now()
        cotizacion.validada_por = request.user
    else:
        cotizacion.validada = False
        cotizacion.validada_en = None
        cotizacion.validada_por = None

    cotizacion.save(
        update_fields=[
            "duplicados_aceptados",
            "validada",
            "validada_en",
            "validada_por",
            "resultado_validacion",
            "actualizado_en",
        ]
    )

    return JsonResponse(
        {
            "ok": True,
            "validada": cotizacion.validada,
            "resultado": resultado,
            "mensaje": (
                "Las partidas duplicadas fueron revisadas " "y se conservarán."
            ),
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_duplicado_eliminar_ajax(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related(
            "cliente",
            "expediente",
        ).prefetch_related(
            "detalles",
            "detalles__producto_cotizable",
            "detalles__producto_cotizable__producto_almacen_relacionado",
        ),
        pk=pk,
        activo=True,
    )

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "La cotización ya no se puede modificar "
                    "porque está bloqueada para edición."
                ),
            },
            status=403,
        )

    firma = str(request.POST.get("firma", "")).strip()

    detalle_id_raw = str(request.POST.get("detalle_id", "")).strip()

    if not firma or not detalle_id_raw:
        return JsonResponse(
            {
                "ok": False,
                "error": ("Faltan datos para resolver el duplicado."),
            },
            status=400,
        )

    try:
        detalle_id = int(detalle_id_raw)
    except (TypeError, ValueError):
        return JsonResponse(
            {
                "ok": False,
                "error": "La partida seleccionada no es válida.",
            },
            status=400,
        )

    # Comprobamos el grupo duplicado actual.
    resultado_actual = validar_cotizacion(cotizacion)

    duplicado_actual = next(
        (
            duplicado
            for duplicado in resultado_actual.get(
                "duplicados",
                [],
            )
            if duplicado.get("firma") == firma
        ),
        None,
    )

    if not duplicado_actual:
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "El grupo duplicado ya no existe o cambió. "
                    "Vuelve a validar la cotización."
                ),
            },
            status=409,
        )

    detalle_ids_validos = {
        int(valor)
        for valor in duplicado_actual.get(
            "detalle_ids",
            [],
        )
    }

    if detalle_id not in detalle_ids_validos:
        return JsonResponse(
            {
                "ok": False,
                "error": (
                    "La partida seleccionada no pertenece " "al grupo duplicado."
                ),
            },
            status=400,
        )

    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_for_update(),
        pk=detalle_id,
        cotizacion=cotizacion,
        activo=True,
    )

    partida_eliminada = detalle.partida
    nombre_eliminado = obtener_nombre_detalle(detalle) or "Partida"

    # Si este duplicado había sido aceptado anteriormente,
    # la decisión deja de tener sentido al eliminar una partida.
    aceptados = [
        str(valor)
        for valor in (cotizacion.duplicados_aceptados or [])
        if valor and str(valor) != firma
    ]

    cotizacion.duplicados_aceptados = aceptados

    cotizacion.save(
        update_fields=[
            "duplicados_aceptados",
            "actualizado_en",
        ]
    )

    # El delete() del modelo ya renumera las partidas y recalcula los
    # totales. También liberamos cualquier propuesta de Site Survey ligada.
    _eliminar_detalle_y_liberar_propuestas(detalle=detalle, usuario=request.user)

    # Refrescamos la cotización porque la instancia anterior
    # tenía detalles prefetched.
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
        ).prefetch_related(
            "detalles",
            "detalles__producto_cotizable",
            "detalles__producto_cotizable__producto_almacen_relacionado",
        ),
        pk=pk,
        activo=True,
    )

    resultado = validar_cotizacion(cotizacion)

    cotizacion.resultado_validacion = resultado

    if resultado["puede_validar"]:
        cotizacion.validada = True
        cotizacion.validada_en = timezone.now()
        cotizacion.validada_por = request.user
    else:
        cotizacion.validada = False
        cotizacion.validada_en = None
        cotizacion.validada_por = None

    cotizacion.save(
        update_fields=[
            "validada",
            "validada_en",
            "validada_por",
            "resultado_validacion",
            "actualizado_en",
        ]
    )

    return JsonResponse(
        {
            "ok": True,
            "validada": cotizacion.validada,
            "resultado": resultado,
            "mensaje": (
                f"Partida {partida_eliminada} "
                f'"{nombre_eliminado}" eliminada correctamente.'
            ),
        }
    )


def limpiar_decimal_post(valor, default=None):
    if valor is None:
        return default

    valor = str(valor).strip()
    valor = valor.replace("$", "")
    valor = valor.replace(" ", "")

    if not valor:
        return default

    if "," in valor and "." in valor:
        valor = valor.replace(",", "")
    elif "," in valor:
        valor = valor.replace(",", ".")

    try:
        return Decimal(valor)
    except (InvalidOperation, ValueError):
        return default


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cotizaciones_index(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    es_jefatura = es_jefatura_ventas(request.user)
    alcance = request.GET.get("alcance", "todas" if es_jefatura else "mias").strip().lower()
    if not es_jefatura:
        alcance = "mias"  # GET ?alcance=todas nunca amplía privilegios.
    elif alcance not in {"todas", "mias"}:
        alcance = "todas"

    base_queryset = Cotizacion.objects.filter(activo=True)
    if alcance == "mias":
        base_queryset = cotizaciones_alcance(request.user, base_queryset) if not es_jefatura else base_queryset.filter(
            Q(expediente__cotizador_responsable=request.user) | Q(creada_por=request.user)
        )

    if q:
        base_queryset = base_queryset.filter(
            Q(folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(expediente__folio__icontains=q)
            | Q(asunto__icontains=q)
        )

    if estado:
        base_queryset = base_queryset.filter(estado=estado)

    if tipo:
        base_queryset = base_queryset.filter(tipo_formato=tipo)

    grupos = (
        base_queryset.exclude(consecutivo__isnull=True).values("consecutivo")
        .annotate(ultima_version=Max("version"))
        .order_by("-consecutivo")
    )

    cotizaciones = []

    for grupo in grupos:
        cotizacion = (
            base_queryset.select_related(
                "cliente",
                "expediente",
                "expediente__cotizador_responsable",
                "creada_por",
                "aprobada_por",
                "registro_folio__serie_folio",
            )
            .filter(
                activo=True,
                consecutivo=grupo["consecutivo"],
                version=grupo["ultima_version"],
            )
            .first()
        )

        if cotizacion:
            cotizacion.ultima_version = grupo["ultima_version"]
            cotizacion.total_versiones = Cotizacion.objects.filter(
                activo=True,
                consecutivo=grupo["consecutivo"],
            ).count()

            cotizaciones.append(cotizacion)

    # Las cotizaciones históricas sin consecutivo no se agrupan entre sí:
    # se muestran individualmente y siempre bajo el alcance autorizado.
    for cotizacion in base_queryset.filter(consecutivo__isnull=True).select_related(
        "cliente", "expediente", "expediente__cotizador_responsable", "creada_por"
    ).order_by("-creado_en", "-pk"):
        cotizacion.ultima_version = cotizacion.version
        cotizacion.total_versiones = 1
        cotizaciones.append(cotizacion)

    # No se crea una cotización vacía: el expediente asignado es el trabajo pendiente.
    pendientes = ExpedienteServicio.objects.select_related(
        "cliente", "cotizador_responsable"
    ).filter(activo=True, cotizador_responsable__isnull=False).exclude(
        pk__in=Cotizacion.objects.filter(activo=True).values("expediente_id")
    )
    if not es_jefatura or alcance == "mias":
        pendientes = pendientes.filter(cotizador_responsable=request.user)
    if q:
        pendientes = pendientes.filter(
            Q(folio__icontains=q) | Q(cliente__nombre_comercial__icontains=q)
            | Q(descripcion_solicitud__icontains=q)
        )
    if estado or tipo:
        pendientes = pendientes.none()

    context = {
        "pendientes_cotizacion": pendientes.order_by("-creado_en", "-pk")[:100],
        "es_jefatura_ventas": es_jefatura,
        "cotizaciones": cotizaciones,
        "q": q,
        "estado": estado,
        "tipo": tipo,
        "alcance": alcance,
        "estados_cotizacion": Cotizacion.EstadoCotizacion.choices,
        "tipos_formato": Cotizacion.TipoFormato.choices,
    }

    return render(request, "ventas/cotizaciones/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
def cotizaciones_revision_ventas(request):
    cotizaciones = Cotizacion.objects.select_related("cliente", "expediente").filter(
        activo=True, estado=Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
    ).order_by("-actualizado_en")
    return render(request, "ventas/cotizaciones/revision_index.html", {"cotizaciones": cotizaciones, "etapa": "Ventas"})


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
def cotizacion_revision_ventas_detail(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente", "expediente", "expediente__cotizador_responsable", "creada_por"
        ),
        pk=pk,
        activo=True,
    )
    return render(request, "ventas/cotizaciones/revision_detail.html", {
        "cotizacion": cotizacion,
        "detalles": cotizacion.detalles.select_related("producto_cotizable").filter(activo=True).order_by("partida", "pk"),
        "etapa": "VENTAS",
        "titulo_autorizacion": "Autorización de Ventas",
        "subtitulo_autorizacion": "Revisión comercial de la cotización",
        "titulo_comentarios": "Comentarios de Ventas",
        "texto_accion_principal": "Enviar a autorización/revisión",
        "estado_revision": Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        "url_volver": reverse("ventas:cotizaciones_revision_ventas"),
        "url_aprobar": reverse("ventas:cotizacion_revision_ventas_aprobar", args=[pk]),
        "url_corregir": reverse("ventas:cotizacion_revision_ventas_corregir", args=[pk]),
        "campo_observaciones": "observaciones",
    })


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
@require_POST
def cotizacion_revision_ventas_aprobar(request, pk):
    try:
        cotizacion = aprobar_revision(pk, RevisionCotizacion.Etapa.VENTAS, request.user, request.POST.get("observaciones", ""))
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        resolver_evento_flujo(evento="COTIZACION_REVISION_VENTAS", referencia_id=pk, modulo_destino=NotificacionSistema.ModuloDestino.VENTAS)
        notificar_revision_pendiente(cotizacion, RevisionCotizacion.Etapa.PROYECTOS)
        messages.success(request, "Ventas aprobó la cotización; ahora está pendiente de Proyectos.")
    return redirect("ventas:cotizacion_revision_ventas_detail", pk=pk)


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
@require_POST
def cotizacion_revision_ventas_corregir(request, pk):
    try:
        _, correccion = solicitar_correccion(pk, RevisionCotizacion.Etapa.VENTAS, request.user, request.POST.get("observaciones", ""))
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        resolver_evento_flujo(evento="COTIZACION_REVISION_VENTAS", referencia_id=pk, modulo_destino=NotificacionSistema.ModuloDestino.VENTAS)
        notificar_correccion(correccion)
        messages.warning(request, "Se solicitó la corrección al cotizador responsable.")
    return redirect("ventas:cotizacion_revision_ventas_detail", pk=pk)


def _site_survey_unico_de_expediente(expediente_id, *, bloquear=False):
    """Solo vincular automáticamente un levantamiento cuando no hay ambigüedad.

    La asociación no se decide por nombre, cliente ni folios de fuentes externas:
    debe existir exactamente un Site Survey activo vinculado al expediente.
    """
    if not expediente_id:
        return None
    qs = SiteSurveyEntrada.objects.filter(
        expediente_id=expediente_id, activo=True
    ).exclude(estado=SiteSurveyEntrada.Estado.DESCARTADO).order_by("pk")
    if bloquear:
        qs = qs.select_for_update()
    levantamientos = list(qs[:2])
    return levantamientos[0] if len(levantamientos) == 1 else None


def _site_survey_pendiente_de_vincular(cotizacion):
    """Soporte conservador para cotizaciones ya creadas desde un expediente.

    No muestra sugerencias si existen varias fuentes, un levantamiento asignado
    a otra cotización o distintas series comerciales para el expediente.
    """
    survey = _site_survey_unico_de_expediente(cotizacion.expediente_id)
    if not survey or survey.cotizacion_id:
        return None
    if survey.cliente_vinculado_id and survey.cliente_vinculado_id != cotizacion.cliente_id:
        return None
    cotizaciones_expediente = Cotizacion.objects.filter(
        expediente_id=cotizacion.expediente_id, activo=True
    )
    if cotizacion.consecutivo is None:
        # Sin serie no se puede deducir que dos cotizaciones son versiones.
        if cotizaciones_expediente.exclude(pk=cotizacion.pk).exists():
            return None
    elif cotizaciones_expediente.exclude(consecutivo=cotizacion.consecutivo).exists():
        return None
    return survey


def _vincular_site_survey_a_nueva_cotizacion(cotizacion):
    """Se llama dentro del POST atómico que crea la cotización.

    No reescribe levantamientos existentes, no une varias fuentes ni inventa
    una asociación para cotizaciones sin expediente.
    """
    survey = _site_survey_unico_de_expediente(
        cotizacion.expediente_id, bloquear=True
    )
    if not survey or survey.cotizacion_id:
        return None
    if survey.cliente_vinculado_id and survey.cliente_vinculado_id != cotizacion.cliente_id:
        return None
    survey.cotizacion = cotizacion
    survey.estado = SiteSurveyEntrada.Estado.COTIZACION_GENERADA
    survey.save(update_fields=["cotizacion", "estado", "actualizado_en"])
    return survey


@login_required
@permiso_modulo_required("VENTAS", "crear")
@proteger_creacion_cotizacion
@transaction.atomic
def cotizacion_create(request, expediente_pk):
    from .services.flujo_expediente import (
        validar_expediente_para_cotizar,
        marcar_expediente_cotizado,
    )

    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_for_update().select_related("cliente"),
        pk=expediente_pk,
    )
    if expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        messages.warning(
            request,
            "El servicio está finalizado. El expediente se conserva en modo consulta y no admite nuevas cotizaciones.",
        )
        return redirect(
            f"{reverse('ventas:expediente_detail', args=[expediente.pk])}?embed=1"
        )
    try:
        validar_expediente_para_cotizar(expediente)
    except ValidationError as error:
        messages.warning(
            request,
            "; ".join(error.messages),
        )
        return redirect(
            f"{reverse('ventas:expediente_update', args=[expediente.pk])}?embed=1"
        )

    fuera_asignacion = expediente.cotizador_responsable_id != request.user.pk
    if request.method == "POST" and fuera_asignacion and request.POST.get("confirmar_fuera_asignacion") != "1":
        raise PermissionDenied("Debes confirmar la creación fuera de tu asignación.")

    # =========================================================
    # SUGERENCIAS DE ASUNTO
    # Se generan tanto para GET como para POST.
    # =========================================================
    sugerencias_asunto = generar_sugerencias_asunto_desde_texto(
        expediente.descripcion_solicitud
    )

    asunto_inicial = (
        sugerencias_asunto[0]
        if sugerencias_asunto
        else expediente.descripcion_solicitud[:240]
    )

    if request.method == "POST":
        form = CotizacionForm(request.POST)

        if form.is_valid():
            estado_expediente_anterior = estado_expediente(expediente)
            cotizacion = form.save(commit=False)
            cotizacion.expediente = expediente
            cotizacion.cliente = expediente.cliente
            cotizacion.creada_por = request.user
            cotizacion.estado = Cotizacion.EstadoCotizacion.BORRADOR
            # Condición comercial de esta NUEVA cotización: snapshot estable.
            # Nunca se reescriben condiciones de versiones ya creadas.
            if (
                expediente.cliente.es_frecuente
                and cotizacion.condicion_pago == Cotizacion.CondicionPago.CONTADO
            ):
                cotizacion.condiciones_comerciales = (
                    "Los precios anteriores son expresados en M.N.\n"
                    "Los precios anteriores pueden variar sin previo aviso.\n"
                    "Pago del 100% al finalizar la instalación y concluir el servicio.\n"
                    "No se requiere anticipo para iniciar la operación.\n"
                    "Vigencia de cotización {vigencia} días hábiles\n"
                    "Cotizó: I.S.C. Jaime Antonio Sánchez Andrade\n"
                    "Tiempo de entrega de equipo / material: {tiempo_entrega}"
                )
            asignar_folio_cotizacion(cotizacion, usuario=request.user)
            _vincular_site_survey_a_nueva_cotizacion(cotizacion)

            marcar_expediente_cotizado(expediente)
            expediente.refresh_from_db(fields=["estado"])
            registrar_evento_ventas(
                accion="COTIZACION_CREADA",
                descripcion=f"Se creó la cotización {cotizacion.folio_presentacion}.",
                actor=request.user, cotizacion=cotizacion,
                entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
                entidad_etiqueta=cotizacion.folio_presentacion,
                despues={"estado": estado_cotizacion(cotizacion), "totales": totales_cotizacion(cotizacion)},
                metadatos={
                    "tipo_cotizacion": cotizacion.tipo_cotizacion,
                    "numero_version": cotizacion.version,
                    "creacion_fuera_asignacion": fuera_asignacion,
                    "cotizador_responsable_id": expediente.cotizador_responsable_id,
                },
                clave_deduplicacion=f"ventas:cotizacion:creada:{cotizacion.pk}",
            )
            estado_expediente_nuevo = estado_expediente(expediente)
            if estado_expediente_anterior != estado_expediente_nuevo:
                registrar_evento_ventas(
                    accion="EXPEDIENTE_ESTADO_CAMBIADO",
                    descripcion="El expediente cambió de estado al crear una cotización.",
                    actor=request.user, expediente=expediente,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                    entidad_etiqueta=expediente.folio,
                    antes={"estado": estado_expediente_anterior},
                    despues={"estado": estado_expediente_nuevo},
                    referencias={"cotizacion_id": cotizacion.pk},
                    metadatos={"causa": "COTIZACION_CREADA"},
                )

            messages.success(
                request,
                f'Cotización "{cotizacion.folio_presentacion}" creada correctamente.',
            )

            return redirect(
                "ventas:cotizacion_detail",
                pk=cotizacion.pk,
            )

    else:
        condicion_pago = Cotizacion.CondicionPago.ANTICIPO_70
        tipo_formato = Cotizacion.TipoFormato.PUBLICO_GENERAL

        if expediente.cliente.es_gobierno:
            condicion_pago = Cotizacion.CondicionPago.CREDITO_30_DIAS
            tipo_formato = Cotizacion.TipoFormato.GOBIERNO

        elif expediente.cliente.es_frecuente:
            condicion_pago = Cotizacion.CondicionPago.CONTADO

        form = CotizacionForm(
            initial={
                "tipo_formato": tipo_formato,
                "condicion_pago": condicion_pago,
                "fecha": timezone.localdate(),
                "porcentaje_ganancia": Decimal("35.00"),
                "vigencia_dias_habiles": 10,
                "tiempo_entrega": "Programado",
                "asunto": asunto_inicial,
            }
        )

    context = {
        "form": form,
        "expediente": expediente,
        "titulo": "Nueva cotización",
        "sugerencias_asunto": sugerencias_asunto,
        "fuera_asignacion": fuera_asignacion,
    }

    return render(
        request,
        "ventas/cotizaciones/form.html",
        context,
    )


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cotizacion_detail(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
        ),
        pk=pk,
    )

    q = request.GET.get("q", "").strip()
    site_survey_origen = (
        SiteSurveyEntrada.objects.filter(
            cotizacion=cotizacion,
            activo=True,
        )
        .select_related("expediente", "cliente_vinculado")
        .first()
    )
    if not site_survey_origen and cotizacion.expediente_id:
        site_survey_origen = (
            SiteSurveyEntrada.objects.filter(
                expediente_id=cotizacion.expediente_id,
                cotizacion__consecutivo=cotizacion.consecutivo,
                activo=True,
            )
            .select_related("expediente", "cliente_vinculado")
            .order_by("pk")
            .first()
        )

    # Cotizaciones antiguas creadas desde la bandeja de asignaciones:
    # visibilizar el único levantamiento compatible sin escribir durante GET.
    if not site_survey_origen:
        site_survey_origen = _site_survey_pendiente_de_vincular(cotizacion)

    sugerencias_site_survey = []
    total_sugerencias_site_survey = 0
    total_agregadas_site_survey = 0
    total_con_coincidencias_site_survey = 0
    total_sin_coincidencias_site_survey = 0

    if site_survey_origen:
        sugerencias_site_survey = construir_sugerencias_desde_site_survey(
            site_survey_origen
        )
        sugerencias_site_survey = presentar_propuestas(
            site_survey=site_survey_origen,
            cotizacion=cotizacion,
            sugerencias=sugerencias_site_survey,
        )
        for sugerencia in sugerencias_site_survey:
            if sugerencia["agregada"]:
                total_agregadas_site_survey += 1

            if sugerencia["coincidencias"]:
                total_con_coincidencias_site_survey += 1
            else:
                total_sin_coincidencias_site_survey += 1

        total_sugerencias_site_survey = len(sugerencias_site_survey)

    tipo = request.GET.get("tipo", "").strip()

    productos = (
        ProductoCotizable.objects.select_related(
            "clave_sat",
            "unidad_sat",
        )
        .filter(activo=True)
        .order_by("nombre")
    )

    if q:
        productos = productos.filter(
            Q(codigo_interno__icontains=q)
            | Q(nombre__icontains=q)
            | Q(descripcion_cotizacion__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(clave_sat__clave__icontains=q)
            | Q(clave_sat__descripcion__icontains=q)
        )

    if tipo:
        productos = productos.filter(tipo=tipo)

    detalles = (
        cotizacion.detalles.select_related("producto_cotizable")
        .filter(activo=True)
        .order_by("partida", "id")
    )
    productos_agregados_ids = list(
        detalles.filter(activo=True, producto_cotizable__isnull=False)
        .exclude(
            tipo__in=[
                CotizacionDetalle.TipoConcepto.SERVICIO,
                CotizacionDetalle.TipoConcepto.MANO_OBRA,
            ]
        )
        .values_list("producto_cotizable_id", flat=True)
    )

    manual_form = CotizacionDetalleManualForm(
        initial={
            "cantidad": Decimal("1.00"),
            "unidad": "PZA",
            "porcentaje_ganancia": cotizacion.porcentaje_ganancia,
            "mostrar_imagen": True,
        }
    )

    puede_editar = (
        cotizacion_puede_editar(cotizacion)
        and usuario_tiene_permiso(request.user, "VENTAS", "editar")
    )
    puede_enviar_cotizacion = usuario_tiene_permiso(
        request.user,
        "VENTAS",
        "enviar",
    )
    envio_autorizado_pendiente = (
        cotizacion.estado == Cotizacion.EstadoCotizacion.APROBADA
        and cotizacion.estado_envio == Cotizacion.EstadoEnvio.PENDIENTE
    )
    abrir_envio_desde_notificacion = (
        request.GET.get("abrir_envio") == "1"
        and puede_enviar_cotizacion
        and envio_autorizado_pendiente
    )
    mostrar_asistente_flujo = (
        request.GET.get("actualizar") == "1"
        or abrir_envio_desde_notificacion
    )
    servicios_sugeridos = (
        obtener_servicios_sugeridos(cotizacion) if puede_editar else []
    )
    origen = request.GET.get("origen", "").strip()

    # =========================================================
    # CONTROL DE ANTICIPO / CONDICIÓN DE PAGO
    # =========================================================

    try:
        control_anticipo_obj = cotizacion.control_anticipo
    except ControlAnticipoCotizacion.DoesNotExist:
        control_anticipo_obj = None

    # =========================================================
    # REQUISICIÓN DE MATERIAL / ALMACÉN
    # =========================================================

    try:
        requisicion_material_obj = cotizacion.requisicion_material
    except RequisicionMaterialVenta.DoesNotExist:
        requisicion_material_obj = None

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
        "productos": productos[:80],
        "q": q,
        "tipo": tipo,
        "tipos_producto": ProductoCotizable.TipoConcepto.choices,
        "manual_form": manual_form,
        "puede_editar_cotizacion": puede_editar,
        "puede_editar": puede_editar,
        "puede_enviar_cotizacion": puede_enviar_cotizacion,
        "envio_autorizado_pendiente": envio_autorizado_pendiente,
        "mostrar_asistente_flujo": mostrar_asistente_flujo,
        "mostrar_aviso_autorizacion_cotizador": (
            request.GET.get("aviso_autorizacion_cotizador") == "1"
            and cotizacion.aprobada_por_id is not None
            and cotizacion.expediente_id is not None
            and cotizacion.expediente.cotizador_responsable_id == request.user.pk
        ),
        "acciones_ajuste": acciones_ajuste_cliente(request.user, cotizacion),
        "servicios_sugeridos": servicios_sugeridos,
        "productos_agregados_ids": productos_agregados_ids,
        "origen": origen,
        "control_anticipo_obj": control_anticipo_obj,
        "requisicion_material_obj": requisicion_material_obj,
        "correcciones_presentadas": [
            presentar_correccion(correccion)
            for correccion in cotizacion.correcciones.select_related(
                "solicitada_por", "atendida_por"
            ).order_by("-numero")
        ],
        "site_survey_origen": site_survey_origen,
        "sugerencias_site_survey": sugerencias_site_survey,
        "total_sugerencias_site_survey": total_sugerencias_site_survey,
        "total_agregadas_site_survey": total_agregadas_site_survey,
        "total_con_coincidencias_site_survey": total_con_coincidencias_site_survey,
        "total_sin_coincidencias_site_survey": total_sin_coincidencias_site_survey,
        "total_pendientes_site_survey": sum(
            1 for item in sugerencias_site_survey if item["pendiente"]
        ),
        "total_descartadas_site_survey": sum(
            1 for item in sugerencias_site_survey if item["descartada"]
        ),
        "abrir_modal_sugerencias": (
            request.GET.get("abrir_sugerencias") == "1"
            and any(item["pendiente"] for item in sugerencias_site_survey)
        ),
        "condiciones_pago_cotizacion": Cotizacion.CondicionPago.choices,
        "membretes_cotizacion": Cotizacion.Membrete.choices,
        "condiciones_comerciales_plantilla": (
            Cotizacion.CONDICIONES_COMERCIALES_PREDETERMINADAS
        ),
    }
    if cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
        conceptos = list(
            ConceptoAdicionalServicio.objects.filter(
                cotizacion_original=cotizacion.cotizacion_original,
                estado_proyectos=ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS,
            ).select_related("producto_almacen", "preparacion")
        )
        for concepto in conceptos:
            concepto.saldo_pendiente = saldo_concepto(concepto)
        context["conceptos_adicionales_pendientes"] = [c for c in conceptos if c.saldo_pendiente > 0]
        context["importaciones_adicionales"] = cotizacion.importaciones_adicionales.select_related("concepto", "detalle")

    return render(request, "ventas/cotizaciones/detail.html", context)


def _respuesta_importacion_site_survey_error(message, *, status=400, errors=None):
    respuesta = {"ok": False, "message": message}
    if errors:
        respuesta["errors"] = errors
    return JsonResponse(respuesta, status=status)


@login_required
@require_POST
def site_survey_importar_archivo(request):
    if not usuario_tiene_permiso(request.user, "VENTAS", "crear"):
        return _respuesta_importacion_site_survey_error(
            "No tienes autorización para importar Site Surveys.", status=403
        )
    form = SiteSurveyJSONImportForm(request.POST, request.FILES, usuario_actual=request.user)
    if not form.is_valid():
        errores = {
            campo: [str(mensaje) for mensaje in mensajes]
            for campo, mensajes in form.errors.items()
        }
        return _respuesta_importacion_site_survey_error(
            "Selecciona un archivo JSON válido.", errors=errores
        )

    archivo = form.cleaned_data["archivo"]
    limite = limites_site_survey().max_bytes
    if archivo.size == 0:
        return _respuesta_importacion_site_survey_error("El archivo está vacío.")
    if archivo.size > limite:
        return _respuesta_importacion_site_survey_error(
            f"El archivo excede el límite permitido de {limite // 1024} KB.", status=413
        )
    contenido = archivo.read(limite + 1)
    if len(contenido) > limite:
        return _respuesta_importacion_site_survey_error(
            f"El archivo excede el límite permitido de {limite // 1024} KB.", status=413
        )
    try:
        texto = contenido.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return _respuesta_importacion_site_survey_error(
            "El archivo debe utilizar codificación UTF-8."
        )
    try:
        payload = cargar_json_site_survey(texto)
    except json.JSONDecodeError as exc:
        return _respuesta_importacion_site_survey_error(
            f"El JSON no es válido cerca de la línea {exc.lineno}."
        )
    except (ValueError, RecursionError):
        return _respuesta_importacion_site_survey_error("El JSON contiene valores o estructuras no válidos.")

    errores = validar_payload_site_survey(payload)
    if errores:
        return _respuesta_importacion_site_survey_error(
            "El archivo no cumple el contrato de Site Survey.", errors=errores
        )

    expediente_seleccionado = form.cleaned_data.get("expediente")
    expediente_folio = obtener_valor_site_survey(
        payload, "expediente_sipres_folio", "solicitud_sipres_folio"
    )
    expediente_json = None
    if expediente_folio:
        expediente_json = ExpedienteServicio.objects.select_related("cliente").filter(
            folio=expediente_folio,
            activo=True,
        ).first()
        if not expediente_json:
            return _respuesta_importacion_site_survey_error(
                "El expediente indicado en el archivo no existe en SiPREs.", status=409
            )
    if (
        expediente_json
        and expediente_seleccionado
        and expediente_json.pk != expediente_seleccionado.pk
    ):
        return _respuesta_importacion_site_survey_error(
            "El expediente seleccionado no coincide con la referencia incluida en el JSON. "
            "No se realizó ninguna vinculación.",
            status=409,
            errors={
                "expediente": [
                    f"El JSON indica {expediente_json.folio} y se seleccionó "
                    f"{expediente_seleccionado.folio}."
                ]
            },
        )

    expediente = expediente_json or expediente_seleccionado
    if not puede_gestionar_site_surveys(request.user):
        # Los cotizadores sin permiso puntual solo importan para su expediente.
        if not expediente or expediente.cotizador_responsable_id != request.user.pk:
            return _respuesta_importacion_site_survey_error(
                "No tienes autorización para importar Site Surveys sin expediente asignado.",
                status=403,
            )
    origen_referencia = (
        "JSON" if expediente_json else "SELECCION_MANUAL" if expediente else "SIN_REFERENCIA"
    )
    if expediente:
        from .services.flujo_expediente import ESTADOS_LEVANTAMIENTO

        if (
            not expediente.activo
            or not expediente.requiere_site_survey
            or expediente.estado not in ESTADOS_LEVANTAMIENTO
        ):
            return _respuesta_importacion_site_survey_error(
                "El expediente ya no se encuentra en una etapa que permita recibir un Site Survey.",
                status=409,
            )

    sistema_origen = obtener_valor_site_survey(payload, "sistema_origen")
    folio_externo = obtener_valor_site_survey(payload, "folio_externo")
    archivo_persistido = None
    try:
        with transaction.atomic():
            existente = (
                SiteSurveyEntrada.objects.select_for_update()
                .filter(sistema_origen=sistema_origen, folio_externo=folio_externo)
                .first()
            )
            creado = False
            if existente:
                if not payloads_identicos(existente.datos_originales_json, payload):
                    return _respuesta_importacion_site_survey_error(
                        "Ya existe ese sistema y folio con contenido diferente. No se reemplazó el registro.",
                        status=409,
                    )
                site_survey = existente
            else:
                nombre_privado = f"site-survey-{uuid.uuid4().hex}.json"
                site_survey = crear_site_survey_desde_payload(
                    payload=payload,
                    origen=SiteSurveyEntrada.Origen.MANUAL,
                    archivo_original=ContentFile(contenido, name=nombre_privado),
                )
                archivo_persistido = site_survey.archivo_original
                creado = True
            resultado_vinculacion = None
            if expediente:
                resultado_vinculacion = vincular_site_survey_a_expediente(
                    site_survey=site_survey,
                    expediente=expediente,
                    exigir_expediente_elegible=True,
                )
                site_survey = resultado_vinculacion["site_survey"]
                expediente = resultado_vinculacion["expediente"]
                if (
                    resultado_vinculacion["vinculo_cambiado"]
                    or resultado_vinculacion["expediente_actualizado"]
                ):
                    registrar_evento_ventas(
                        accion="SITE_SURVEY_VINCULADO_EXPEDIENTE",
                        descripcion=(
                            f"Se vinculó el Site Survey {site_survey.folio_externo} "
                            f"con el expediente {expediente.folio}."
                        ),
                        actor=request.user,
                        expediente=expediente,
                        entidad_tipo="ventas.SiteSurveyEntrada",
                        entidad_id=site_survey.pk,
                        entidad_etiqueta=site_survey.folio_externo,
                        documento_referencia=site_survey.folio_externo,
                        referencias={
                            "site_survey_id": site_survey.pk,
                            "expediente_anterior_id": (
                                resultado_vinculacion["expediente_anterior_id"]
                            ),
                            "expediente_nuevo_id": expediente.pk,
                        },
                        metadatos={"origen_referencia": origen_referencia},
                        clave_deduplicacion=(
                            f"ventas:site-survey:{site_survey.pk}:vinculo-expediente:"
                            f"{expediente.pk}"
                        ),
                    )
            if creado:
                registrar_evento_ventas(
                    accion="SITE_SURVEY_IMPORTADO_ARCHIVO",
                    descripcion=f"Se importó el Site Survey {site_survey.folio_externo} desde un archivo JSON.",
                    actor=request.user,
                    expediente=expediente,
                    entidad_tipo="ventas.SiteSurveyEntrada",
                    entidad_id=site_survey.pk,
                    entidad_etiqueta=site_survey.folio_externo,
                    documento_referencia=site_survey.folio_externo,
                    referencias={"site_survey_id": site_survey.pk},
                    metadatos={
                        "medio": "ARCHIVO_JSON",
                        "resultado_idempotente": not creado,
                    },
                    clave_deduplicacion=f"ventas:site-survey-archivo:{site_survey.pk}",
                )
    except ValidationError as exc:
        if archivo_persistido and archivo_persistido.name:
            archivo_persistido.storage.delete(archivo_persistido.name)
        return _respuesta_importacion_site_survey_error(
            "; ".join(exc.messages), status=409
        )
    except IntegrityError:
        if archivo_persistido and archivo_persistido.name:
            archivo_persistido.storage.delete(archivo_persistido.name)
        existente = SiteSurveyEntrada.objects.filter(
            sistema_origen=sistema_origen, folio_externo=folio_externo
        ).first()
        if not existente or not payloads_identicos(existente.datos_originales_json, payload):
            return _respuesta_importacion_site_survey_error(
                "El Site Survey fue importado simultáneamente con contenido diferente.",
                status=409,
            )
        site_survey = existente
        creado = False

    parametros = ""
    if request.POST.get("embed") == "1":
        parametros = "?embed=1"
    url = f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}{parametros}"
    return JsonResponse(
        {
            "ok": True,
            "created": creado,
            "message": (
                "Site Survey importado. Revisa el levantamiento para continuar el proceso comercial."
                if creado else "El archivo ya había sido importado; se abrió el levantamiento existente."
            ),
            "redirect_url": url,
        },
        status=201 if creado else 200,
    )


@login_required
@permiso_cualquier_modulo_required(
    [("VENTAS", "ver"), ("PROYECTOS", "ver"), ("DIRECCION", "ver")],
    denegar_con_403=True,
)
@require_GET
def cotizacion_consulta_transversal(request, pk):
    """Consulta histórica limitada, sin herramientas comerciales ni edición."""
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente", "creada_por"),
        pk=pk,
        activo=True,
    )
    expediente_id = request.GET.get("expediente_id", "").strip()
    if (
        not expediente_id.isdigit()
        or cotizacion.expediente_id is None
        or int(expediente_id) != cotizacion.expediente_id
    ):
        raise Http404("La cotización no corresponde al expediente consultado.")

    detalles = cotizacion.detalles.filter(activo=True).order_by("partida", "pk")
    return render(
        request,
        "ventas/cotizaciones/consulta_transversal.html",
        {"cotizacion": cotizacion, "detalles": detalles},
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_agregar_producto(request, pk):

    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request,
            "Esta cotización ya fue enviada a autorización y no puede modificarse.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if request.method != "POST":
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    producto_id = request.POST.get("producto_id")
    cantidad = request.POST.get("cantidad") or "1"

    producto = get_object_or_404(ProductoCotizable, pk=producto_id, activo=True)

    try:
        cantidad_decimal = Decimal(str(cantidad))
    except Exception:
        cantidad_decimal = Decimal("1.00")

    if cantidad_decimal <= Decimal("0.00"):
        cantidad_decimal = Decimal("1.00")

    ultima_partida = (
        cotizacion.detalles.filter(activo=True).order_by("-partida").first()
    )
    partida = 1

    if ultima_partida:
        partida = ultima_partida.partida + 1

    es_servicio_catalogo = producto.tipo in [
        ProductoCotizable.TipoConcepto.SERVICIO,
        ProductoCotizable.TipoConcepto.MANO_OBRA,
    ]

    if not es_servicio_catalogo:
        ya_existe = cotizacion.detalles.filter(
            activo=True,
            producto_cotizable=producto,
        ).exists()

        if ya_existe:
            messages.warning(
                request,
                f'El producto "{producto.nombre}" ya está agregado en esta cotización. '
                "Si necesitas cambiar la cantidad, edita la partida existente.",
            )
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    detalle = CotizacionDetalle.objects.create(
        cotizacion=cotizacion,
        producto_cotizable=producto,
        nombre_concepto=producto.nombre,
        partida=partida,
        tipo=(
            producto.tipo
            if producto.tipo in dict(CotizacionDetalle.TipoConcepto.choices)
            else CotizacionDetalle.TipoConcepto.MATERIAL
        ),
        cantidad=cantidad_decimal,
        descripcion=producto.descripcion_cotizacion,
        unidad=(
            "SERV" if es_servicio_catalogo and
            str(producto.unidad_cotizacion or "").strip().upper() in {"", "PZA"}
            else str(producto.unidad_cotizacion or "PZA").strip().upper()
        ),
        clave_sat=producto.clave_sat.clave if producto.clave_sat else "",
        unidad_sat=producto.unidad_sat.clave if producto.unidad_sat else "",
        costo_unitario=producto.costo_vigente,
        precio_unitario=producto.precio_unitario_vigente,
        porcentaje_ganancia=(
            Decimal("0.00")
            if es_servicio_catalogo
            else cotizacion.porcentaje_ganancia
        ),
        mostrar_imagen=producto.mostrar_imagen_cotizacion,
    )

    messages.success(request, f'Producto "{producto.nombre}" agregado a la cotización.')
    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def cotizacion_agregar_manual(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion,
        pk=pk,
    )

    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request,
            (
                "Esta cotización ya fue enviada a autorización "
                "y no puede modificarse."
            ),
        )
        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    if request.method != "POST":
        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    form = CotizacionDetalleManualForm(request.POST)

    if not form.is_valid():
        messages.error(
            request,
            ("No se pudo agregar el concepto manual. " "Revisa los datos capturados."),
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    detalle = form.save(commit=False)

    if detalle.es_servicio and form.precio_servicio is not None:
        detalle.precio_unitario = form.precio_servicio

    detalle.cotizacion = cotizacion

    descripcion = (detalle.descripcion or "").strip()

    # Usamos la primera línea como nombre corto.
    primera_linea = descripcion.splitlines()[0] if descripcion else "Concepto manual"

    nombre_producto = primera_linea[:180]

    detalle.nombre_concepto = nombre_producto

    ultima_partida = (
        cotizacion.detalles.filter(activo=True)
        .order_by(
            "-partida",
            "-id",
        )
        .first()
    )

    detalle.partida = ultima_partida.partida + 1 if ultima_partida else 1

    guardar_en_catalogo = form.cleaned_data.get(
        "guardar_en_catalogo",
        False,
    )

    # =====================================================
    # GUARDAR TAMBIÉN EN CATÁLOGO
    # =====================================================

    producto_catalogo = None
    producto_creado = False

    if guardar_en_catalogo:

        # ---------------------------------------------
        # CLAVE SAT
        # ---------------------------------------------

        clave_sat_obj = None

        clave_sat_texto = (detalle.clave_sat or "").strip()

        if clave_sat_texto:
            clave_sat_obj, _ = ClaveSAT.objects.update_or_create(
                clave=clave_sat_texto,
                defaults={
                    "descripcion": (f"Clave SAT {clave_sat_texto}"),
                    "activo": True,
                },
            )

        # ---------------------------------------------
        # UNIDAD SAT
        # ---------------------------------------------

        unidad_sat_obj = None

        unidad_sat_texto = (detalle.unidad_sat or "").strip()

        if unidad_sat_texto:
            unidad_sat_obj = UnidadSAT.objects.filter(
                clave__iexact=unidad_sat_texto,
                activo=True,
            ).first()

        # ---------------------------------------------
        # EVITAR DUPLICADOS EXACTOS
        # ---------------------------------------------

        producto_catalogo = ProductoCotizable.objects.filter(
            nombre__iexact=nombre_producto,
            activo=True,
        ).first()

        if not producto_catalogo:

            tipo_catalogo = detalle.tipo

            if tipo_catalogo not in dict(ProductoCotizable.TipoConcepto.choices):
                tipo_catalogo = ProductoCotizable.TipoConcepto.OTRO

            producto_catalogo = ProductoCotizable.objects.create(
                nombre=nombre_producto,
                descripcion_cotizacion=descripcion,
                tipo=tipo_catalogo,
                unidad_cotizacion=detalle.unidad,
                clave_sat=clave_sat_obj,
                unidad_sat=unidad_sat_obj,
                mostrar_imagen_cotizacion=(detalle.mostrar_imagen),
                margen_predeterminado=(
                    detalle.porcentaje_ganancia
                    or cotizacion.porcentaje_ganancia
                    or Decimal("0.00")
                ),
                activo=True,
            )

            producto_creado = True

            # -----------------------------------------
            # PRECIO INICIAL DEL PRODUCTO
            # -----------------------------------------

            costo = detalle.costo_unitario or Decimal("0.00")

            if detalle.es_servicio:
                precio_venta = detalle.precio_unitario or Decimal("0.00")
            else:
                porcentaje = detalle.porcentaje_ganancia or Decimal("0.00")
                precio_venta = costo + (costo * porcentaje / Decimal("100.00"))

            PrecioProductoCotizable.objects.create(
                producto=producto_catalogo,
                costo=costo,
                precio_unitario=precio_venta,
                moneda=(PrecioProductoCotizable.Moneda.MXN),
                fecha_vigencia=timezone.localdate(),
                vigente=True,
                actualizado_por=request.user,
                activo=True,
                observaciones=("Precio inicial creado desde " "una cotización manual."),
            )

        detalle.producto_cotizable = producto_catalogo

    # =====================================================
    # GUARDAR PARTIDA
    # =====================================================

    detalle.save()

    if producto_catalogo:

        if producto_creado:
            messages.success(
                request,
                (
                    f'Concepto "{nombre_producto}" agregado '
                    "a la cotización y guardado en el catálogo."
                ),
            )
        else:
            messages.success(
                request,
                (
                    f"Concepto agregado y relacionado con "
                    f'el producto existente "{producto_catalogo.nombre}".'
                ),
            )

    else:
        messages.success(
            request,
            "Concepto manual agregado correctamente.",
        )

    return redirect(
        "ventas:cotizacion_detail",
        pk=cotizacion.pk,
    )


def _eliminar_detalle_y_liberar_propuestas(*, detalle, usuario):
    """Elimina una partida y mantiene consistente su propuesta de origen."""
    detalle_id = detalle.pk
    partida = detalle.partida
    cotizacion = detalle.cotizacion
    revisiones = liberar_revisiones_de_detalle(detalle=detalle, usuario=usuario)
    detalle.delete()
    for revision in revisiones:
        registrar_evento_ventas(
            accion="SITE_SURVEY_PROPUESTA_LIBERADA",
            descripcion=(
                "La propuesta de Site Survey volvió a quedar pendiente "
                "al eliminar su partida de cotización."
            ),
            actor=usuario,
            cotizacion=cotizacion,
            entidad_tipo="ventas.RevisionPropuestaSiteSurvey",
            entidad_id=revision.pk,
            entidad_etiqueta=(
                f"{revision.site_survey.folio_externo} · partida {partida}"
            ),
            antes={"estado": {"codigo": RevisionPropuestaSiteSurvey.Estado.INCORPORADA}},
            despues={"estado": {"codigo": RevisionPropuestaSiteSurvey.Estado.PENDIENTE}},
            referencias={
                "site_survey_id": revision.site_survey_id,
                "detalle_id": detalle_id,
            },
            metadatos={"causa": "PARTIDA_ELIMINADA"},
            clave_deduplicacion=(
                f"ventas:site-survey-propuesta:{revision.pk}:"
                f"partida:{detalle_id}:liberada"
            ),
        )
    return revisiones


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_detalle_delete(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_for_update().select_related("cotizacion"),
        pk=pk,
    )

    cotizacion = Cotizacion.objects.select_for_update().get(pk=detalle.cotizacion_id)
    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request,
            "Esta cotización ya fue enviada a autorización y no puede modificarse.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    _eliminar_detalle_y_liberar_propuestas(detalle=detalle, usuario=request.user)
    messages.success(request, "Partida eliminada correctamente.")

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_detalle_update(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related("cotizacion"), pk=pk
    )

    cotizacion = detalle.cotizacion

    if request.method == "POST":
        form = CotizacionDetalleManualForm(request.POST, instance=detalle)

        if form.is_valid():
            detalle = form.save(commit=False)
            if detalle.es_servicio and form.precio_servicio is not None:
                detalle.precio_unitario = form.precio_servicio
            detalle.save()
            messages.success(request, "Partida actualizada correctamente.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)
    else:
        form = CotizacionDetalleManualForm(instance=detalle)

    context = {
        "form": form,
        "cotizacion": cotizacion,
        "detalle": detalle,
        "titulo": "Editar partida de cotización",
    }

    return render(request, "ventas/cotizaciones/detalle_form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_detalle_duplicar(request, pk):
    detalle_original = get_object_or_404(
        CotizacionDetalle.objects.select_related(
            "cotizacion",
            "producto_cotizable",
        ),
        pk=pk,
        activo=True,
    )

    cotizacion = detalle_original.cotizacion

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "error": "La cotización ya no se puede editar.",
            },
            status=403,
        )

    # =====================================================
    # HACER ESPACIO JUSTO DEBAJO DE LA PARTIDA ORIGINAL
    # =====================================================

    posteriores = list(
        cotizacion.detalles.filter(
            activo=True,
            partida__gt=detalle_original.partida,
        ).order_by(
            "-partida",
            "-id",
        )
    )

    for detalle in posteriores:
        detalle.partida += 1

    if posteriores:
        CotizacionDetalle.objects.bulk_update(
            posteriores,
            ["partida"],
        )

    nueva_partida = detalle_original.partida + 1

    # =====================================================
    # CREAR COPIA INDEPENDIENTE
    # =====================================================

    nuevo_detalle = CotizacionDetalle.objects.create(
        cotizacion=cotizacion,
        # Muy importante:
        # la copia deja de apuntar al producto maestro.
        producto_cotizable=None,
        partida=nueva_partida,
        nombre_concepto=(
            detalle_original.nombre_concepto or detalle_original.descripcion[:180]
        ),
        descripcion_original_site_survey=None,
        tipo=detalle_original.tipo,
        cantidad=detalle_original.cantidad,
        descripcion=detalle_original.descripcion,
        unidad=detalle_original.unidad,
        clave_sat=detalle_original.clave_sat,
        unidad_sat=detalle_original.unidad_sat,
        costo_unitario=detalle_original.costo_unitario,
        precio_unitario=detalle_original.precio_unitario,
        porcentaje_ganancia=(detalle_original.porcentaje_ganancia),
        sin_costo_adicional=detalle_original.sin_costo_adicional,
        observaciones=detalle_original.observaciones,
        mostrar_imagen=detalle_original.mostrar_imagen,
        activo=True,
    )

    # =====================================================
    # COPIAR IMAGEN COMO IMAGEN MANUAL
    # =====================================================

    imagen_origen = None

    if detalle_original.imagen_manual:
        imagen_origen = detalle_original.imagen_manual

    elif (
        not detalle_original.es_servicio
        and detalle_original.producto_cotizable
        and detalle_original.producto_cotizable.imagen
    ):
        imagen_origen = detalle_original.producto_cotizable.imagen

    if imagen_origen:
        try:
            imagen_origen.open("rb")

            contenido = imagen_origen.read()

            imagen_origen.close()

            nombre_imagen = (
                f"concepto-{nuevo_detalle.pk}-" f"{uuid.uuid4().hex[:12]}.png"
            )

            nuevo_detalle.imagen_manual.save(
                nombre_imagen,
                ContentFile(contenido),
                save=False,
            )

            CotizacionDetalle.objects.filter(pk=nuevo_detalle.pk).update(
                imagen_manual=nuevo_detalle.imagen_manual.name
            )

        except Exception:
            pass

    # La sesión es la prueba backend de que esta partida nació en el flujo de
    # duplicación de este usuario. El parámetro ?duplicado= solo controla la UI.
    autorizaciones = request.session.get("ventas_titulos_duplicados", {})
    ahora_ts = int(timezone.now().timestamp())
    autorizaciones = {
        clave: valor
        for clave, valor in autorizaciones.items()
        if ahora_ts - int(valor.get("creado", 0)) <= 1800
    }
    autorizaciones[str(nuevo_detalle.pk)] = {
        "cotizacion": cotizacion.pk,
        "detalle_origen": detalle_original.pk,
        "creado": ahora_ts,
    }
    request.session["ventas_titulos_duplicados"] = autorizaciones

    return JsonResponse(
        {
            "ok": True,
            "message": "Partida duplicada correctamente.",
            "detalle_id": nuevo_detalle.pk,
            "partida": nuevo_detalle.partida,
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_detalle_mejorar_titulo(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related("cotizacion"),
        pk=pk,
        activo=True,
    )
    if not cotizacion_puede_editar(detalle.cotizacion):
        return JsonResponse(
            {"ok": False, "error": "La cotización ya no se puede editar."},
            status=403,
        )
    if detalle.producto_cotizable_id is not None:
        return JsonResponse(
            {"ok": False, "error": "Solo puede mejorarse una partida duplicada."},
            status=400,
        )

    autorizacion = request.session.get("ventas_titulos_duplicados", {}).get(str(pk))
    ahora_ts = int(timezone.now().timestamp())
    if (
        not autorizacion
        or autorizacion.get("cotizacion") != detalle.cotizacion_id
        or ahora_ts - int(autorizacion.get("creado", 0)) > 1800
    ):
        return JsonResponse(
            {
                "ok": False,
                "error": "La autorización para mejorar esta copia expiró o no existe.",
            },
            status=403,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "La solicitud no es válida."}, status=400)
    titulo = re.sub(r"\s+", " ", str(payload.get("titulo") or "")).strip()
    descripcion = str(payload.get("descripcion") or "").strip()
    if not titulo:
        return JsonResponse({"ok": False, "error": "Escribe un título para mejorarlo."}, status=400)
    if len(titulo) > 180:
        return JsonResponse(
            {"ok": False, "error": "El título no puede exceder 180 caracteres."},
            status=400,
        )
    if len(descripcion) > 10000:
        return JsonResponse(
            {"ok": False, "error": "La descripción es demasiado extensa para procesarla."},
            status=400,
        )

    producto_origen = None
    detalle_origen_id = autorizacion.get("detalle_origen")
    if detalle_origen_id:
        detalle_origen = (
            CotizacionDetalle.objects.select_related("producto_cotizable")
            .filter(
                pk=detalle_origen_id,
                cotizacion_id=detalle.cotizacion_id,
                activo=True,
            )
            .first()
        )
        producto_origen = detalle_origen.producto_cotizable if detalle_origen else None

    datos_producto = {}
    identificacion = {}
    if producto_origen:
        datos_producto = {
            "tipo": producto_origen.get_tipo_display(),
            "nombre": producto_origen.nombre,
            "marca": producto_origen.marca,
            "modelo": producto_origen.modelo,
            "medida": producto_origen.medida,
            "peso": producto_origen.peso,
            "especificaciones": producto_origen.especificaciones,
            "descripcion_catalogo": producto_origen.descripcion_cotizacion,
        }
        identificacion = {
            "marca": producto_origen.marca,
            "modelo": producto_origen.modelo,
        }

    minuto = ahora_ts // 60
    clave_limite = f"ventas:gemini-titulos:limite:{request.user.pk}:{minuto}"
    if cache.add(clave_limite, 1, timeout=70):
        solicitudes = 1
    else:
        try:
            solicitudes = cache.incr(clave_limite)
        except ValueError:
            cache.set(clave_limite, 1, timeout=70)
            solicitudes = 1
    limite = int(getattr(settings, "GEMINI_TITULOS_LIMITE_MINUTO", 10))
    if solicitudes > limite:
        return JsonResponse(
            {"ok": False, "error": "Se alcanzó el límite temporal de solicitudes."},
            status=429,
        )

    clave_bloqueo = f"ventas:gemini-titulos:procesando:{request.user.pk}:{pk}"
    if not cache.add(clave_bloqueo, True, timeout=20):
        return JsonResponse(
            {"ok": False, "error": "Ya se está procesando una mejora para esta partida."},
            status=409,
        )
    try:
        resultado = sugerir_textos(
            titulo,
            descripcion,
            datos_producto=datos_producto,
            identificacion=identificacion,
        )
    except CuotaGeminiTitulos as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=429)
    except ErrorGeminiTitulos as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=503)
    finally:
        cache.delete(clave_bloqueo)

    return JsonResponse(
        {
            "ok": True,
            "original": resultado["original"],
            "propuesta": resultado["propuesta"],
            "descripcion_original": resultado["descripcion_original"],
            "descripcion_propuesta": resultado["descripcion_propuesta"],
            "omisiones": resultado["omisiones"],
            "advertencias": resultado["advertencias"],
            "fuentes": resultado["fuentes"],
            "requiere_revision": bool(
                resultado["omisiones"] or resultado["advertencias"]
            ),
            "aviso": (
                "Revisa la propuesta antes de usarla. La IA puede omitir o alterar datos."
            ),
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_detalle_inline_update(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related("cotizacion"), pk=pk
    )

    cotizacion = detalle.cotizacion
    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request,
            "Esta cotización ya fue enviada a autorización y no puede modificarse.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if request.method == "POST":
        cantidad = limpiar_decimal_post(request.POST.get("cantidad"), detalle.cantidad)

        costo_unitario = limpiar_decimal_post(
            request.POST.get("costo_unitario"), detalle.costo_unitario
        )

        precio_unitario = limpiar_decimal_post(
            request.POST.get("precio_unitario"), detalle.precio_unitario
        )

        porcentaje_ganancia = limpiar_decimal_post(
            request.POST.get("porcentaje_ganancia"), detalle.porcentaje_ganancia
        )

        sin_costo_adicional = request.POST.get("sin_costo_adicional") in {
            "1", "true", "on", "yes",
        }

        if cantidad is None or cantidad <= Decimal("0.00"):
            messages.error(request, "La cantidad debe ser mayor a cero.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        if costo_unitario is None or costo_unitario < Decimal("0.00"):
            messages.error(request, "El costo unitario no puede ser negativo.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        if porcentaje_ganancia is None or porcentaje_ganancia < Decimal("0.00"):
            messages.error(request, "El porcentaje no puede ser negativo.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        if precio_unitario is None or precio_unitario < Decimal("0.00"):
            messages.error(request, "El precio unitario no puede ser negativo.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        if sin_costo_adicional and not detalle.es_servicio:
            messages.error(request, "Solo los servicios pueden marcarse sin costo adicional.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        detalle.cantidad = cantidad
        detalle.costo_unitario = costo_unitario
        detalle.precio_unitario = precio_unitario
        detalle.porcentaje_ganancia = (
            Decimal("0.00") if detalle.es_servicio else porcentaje_ganancia
        )
        detalle.sin_costo_adicional = sin_costo_adicional
        unidad = str(request.POST.get("unidad", detalle.unidad) or "").strip().upper()
        if not unidad or len(unidad) > 30:
            messages.error(request, "La unidad comercial debe tener de 1 a 30 caracteres.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)
        detalle.unidad = unidad
        detalle.clave_sat = request.POST.get("clave_sat", "").strip()
        if detalle.es_servicio or not detalle.producto_cotizable_id:
            nombre_concepto = request.POST.get(
                "nombre_concepto",
                "",
            ).strip()

            descripcion = request.POST.get(
                "descripcion",
                "",
            ).strip()

            if nombre_concepto:
                detalle.nombre_concepto = nombre_concepto

            if descripcion:
                detalle.descripcion = descripcion

        detalle.importe = Decimal("0.00")

        detalle.save()

        messages.success(request, "Partida actualizada correctamente.")

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_detalles_guardar_cambios_ajax(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion,
        pk=pk,
        activo=True,
    )

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "error": "La cotización ya no se puede editar.",
            },
            status=403,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {
                "ok": False,
                "error": "La información enviada no es válida.",
            },
            status=400,
        )

    datos_detalles = payload.get("detalles") or []

    if not isinstance(datos_detalles, list):
        return JsonResponse(
            {
                "ok": False,
                "error": "El formato de las partidas no es válido.",
            },
            status=400,
        )

    if not datos_detalles:
        return JsonResponse(
            {
                "ok": True,
                "message": "No hay cambios pendientes.",
                "actualizados": 0,
            }
        )

    ids = []

    for item in datos_detalles:
        try:
            detalle_id = int(item.get("id"))
        except (TypeError, ValueError):
            return JsonResponse(
                {
                    "ok": False,
                    "error": "Se recibió una partida inválida.",
                },
                status=400,
            )

        ids.append(detalle_id)

    detalles = {
        detalle.pk: detalle
        for detalle in (
            cotizacion.detalles.select_related("producto_cotizable").filter(
                pk__in=ids,
                activo=True,
            )
        )
    }

    if len(detalles) != len(set(ids)):
        return JsonResponse(
            {
                "ok": False,
                "error": ("Una o más partidas no pertenecen " "a esta cotización."),
            },
            status=400,
        )

    errores = []
    detalles_actualizar = []

    ahora = timezone.now()

    for item in datos_detalles:
        detalle_id = int(item["id"])

        detalle = detalles[detalle_id]

        cantidad = limpiar_decimal_post(
            item.get("cantidad"),
            detalle.cantidad,
        )

        costo_unitario = limpiar_decimal_post(
            item.get("costo_unitario"),
            detalle.costo_unitario,
        )

        precio_unitario = limpiar_decimal_post(
            item.get("precio_unitario"),
            detalle.precio_unitario,
        )

        porcentaje_ganancia = limpiar_decimal_post(
            item.get("porcentaje_ganancia"),
            detalle.porcentaje_ganancia,
        )

        sin_costo_adicional = item.get(
            "sin_costo_adicional", detalle.sin_costo_adicional
        )
        if isinstance(sin_costo_adicional, str):
            sin_costo_adicional = sin_costo_adicional.lower() in {
                "1", "true", "on", "yes",
            }
        sin_costo_adicional = bool(sin_costo_adicional)

        if cantidad is None or cantidad <= Decimal("0.00"):
            errores.append(
                {
                    "detalle_id": detalle.pk,
                    "partida": detalle.partida,
                    "campo": "cantidad",
                    "error": ("La cantidad debe ser mayor a cero."),
                }
            )
            continue

        if sin_costo_adicional and not detalle.es_servicio:
            errores.append(
                {
                    "detalle_id": detalle.pk,
                    "partida": detalle.partida,
                    "campo": "sin_costo_adicional",
                    "error": "Solo los servicios pueden marcarse sin costo adicional.",
                }
            )
            continue

        if costo_unitario is None or costo_unitario < Decimal("0.00"):
            errores.append(
                {
                    "detalle_id": detalle.pk,
                    "partida": detalle.partida,
                    "campo": "costo_unitario",
                    "error": ("El costo unitario no puede ser negativo."),
                }
            )
            continue

        if porcentaje_ganancia is None or porcentaje_ganancia < Decimal("0.00"):
            errores.append(
                {
                    "detalle_id": detalle.pk,
                    "partida": detalle.partida,
                    "campo": "porcentaje_ganancia",
                    "error": ("El porcentaje de ganancia " "no puede ser negativo."),
                }
            )
            continue

        if precio_unitario is None or precio_unitario < Decimal("0.00"):
            errores.append(
                {
                    "detalle_id": detalle.pk,
                    "partida": detalle.partida,
                    "campo": "precio_unitario",
                    "error": "El precio unitario no puede ser negativo.",
                }
            )
            continue

        unidad = str(item.get("unidad", detalle.unidad) or "").strip().upper()
        if not unidad or len(unidad) > 30:
            errores.append({
                "detalle_id": detalle.pk,
                "partida": detalle.partida,
                "campo": "unidad",
                "error": "La unidad comercial debe tener de 1 a 30 caracteres.",
            })
            continue

        detalle.cantidad = cantidad
        detalle.costo_unitario = costo_unitario
        detalle.precio_unitario = precio_unitario
        detalle.porcentaje_ganancia = (
            Decimal("0.00") if detalle.es_servicio else porcentaje_ganancia
        )
        detalle.sin_costo_adicional = sin_costo_adicional
        detalle.unidad = unidad

        detalle.clave_sat = str(
            item.get(
                "clave_sat",
                detalle.clave_sat or "",
            )
        ).strip()

        # Servicios y conceptos independientes
        # permiten modificar nombre y descripción.
        if detalle.es_servicio or not detalle.producto_cotizable_id:
            nombre_concepto = str(
                item.get(
                    "nombre_concepto",
                    "",
                )
            ).strip()

            descripcion = str(
                item.get(
                    "descripcion",
                    "",
                )
            ).strip()

            if nombre_concepto:
                detalle.nombre_concepto = nombre_concepto[:180]

            if descripcion:
                detalle.descripcion = descripcion

        # Mismo cálculo que CotizacionDetalle.save(),
        # pero sin recalcular toda la cotización
        # después de cada partida.
        detalle.precio_unitario = detalle.calcular_precio_unitario()

        detalle.importe = (detalle.cantidad * detalle.precio_unitario).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        detalle.actualizado_en = ahora

        detalles_actualizar.append(detalle)

    if errores:
        return JsonResponse(
            {
                "ok": False,
                "error": ("Hay partidas con datos inválidos."),
                "errores": errores,
            },
            status=400,
        )

    CotizacionDetalle.objects.bulk_update(
        detalles_actualizar,
        [
            "cantidad",
            "nombre_concepto",
            "descripcion",
            "clave_sat",
            "unidad",
            "costo_unitario",
            "porcentaje_ganancia",
            "sin_costo_adicional",
            "precio_unitario",
            "importe",
            "actualizado_en",
        ],
    )

    # Una sola invalidación.
    cotizacion.invalidar_validacion()

    # Un solo recálculo para toda la cotización.
    cotizacion.recalcular_totales()

    registrar_evento_ventas(
        accion="COTIZACION_PARTIDAS_MODIFICADAS",
        descripcion=f"Se actualizaron {len(detalles_actualizar)} partidas de {cotizacion.folio_presentacion}.",
        actor=request.user, cotizacion=cotizacion,
        entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
        entidad_etiqueta=cotizacion.folio_presentacion,
        despues={"totales": totales_cotizacion(cotizacion)},
        metadatos={
            "detalles_ids": [detalle.pk for detalle in detalles_actualizar],
            "campos_modificados": [
                "cantidad", "nombre_concepto", "descripcion", "clave_sat",
                "unidad", "costo_unitario", "porcentaje_ganancia", "sin_costo_adicional",
            ],
        },
    )

    return JsonResponse(
        {
            "ok": True,
            "message": "Cambios guardados correctamente.",
            "actualizados": len(detalles_actualizar),
        }
    )


@login_required
@permiso_cualquier_modulo_required(
    [("VENTAS", "ver"), ("PROYECTOS", "ver"), ("DIRECCION", "autorizar")],
    denegar_con_403=True,
)
def cotizacion_revision_pdf(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
        ),
        pk=pk,
        activo=True,
    )

    if cotizacion.estado not in [
        Cotizacion.EstadoCotizacion.BORRADOR,
        Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
        Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
        Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
        Cotizacion.EstadoCotizacion.APROBADA,
    ]:
        messages.error(
            request,
            "Esta cotización no está disponible para generar PDF de revisión interna.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    # La consulta/PDF no debe reescribir totales de cotizaciones históricas.
    cotizacion.recalcular_totales(guardar=False)

    detalles = (
        cotizacion.detalles.select_related("producto_cotizable")
        .filter(activo=True)
        .order_by("partida", "id")
    )

    contacto_principal = obtener_contacto_principal_cliente(cotizacion.cliente)

    direccion_principal = None

    if cotizacion.cliente and hasattr(cotizacion.cliente, "direcciones"):
        direccion_principal = (
            cotizacion.cliente.direcciones.filter(activo=True)
            .order_by("-principal", "id")
            .first()
        )

    costo_subtotal = cotizacion.costo_total or Decimal("0.00")
    costo_iva = redondear_moneda_pdf(
        costo_subtotal * (cotizacion.iva_porcentaje / Decimal("100.00"))
    )
    costo_total_con_iva = redondear_moneda_pdf(costo_subtotal + costo_iva)
    ganancia_estimada = redondear_moneda_pdf(
        cotizacion.subtotal - costo_subtotal
    )

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
        "contacto_principal": contacto_principal,
        "direccion_principal": direccion_principal,
        "costo_subtotal": costo_subtotal,
        "costo_iva": costo_iva,
        "costo_total_con_iva": costo_total_con_iva,
        "ganancia_estimada": ganancia_estimada,
        "request": request,
    }

    html_string = render_to_string(
        "ventas/cotizaciones/pdf/cotizacion_revision_pdf.html", context
    )

    base_url = request.build_absolute_uri("/")
    pdf_file = HTML(
        string=html_string,
        base_url=base_url,
        url_fetcher=crear_url_fetcher_estaticos(base_url=base_url),
    ).write_pdf()

    response = HttpResponse(pdf_file, content_type="application/pdf")

    modo = request.GET.get("modo", "").strip()

    if modo == "inline":
        response["Content-Disposition"] = (
            f'inline; filename="revision_{cotizacion.folio_presentacion}.pdf"'
        )
    else:
        response["Content-Disposition"] = (
            f'attachment; filename="revision_{cotizacion.folio_presentacion}.pdf"'
        )

    return response


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cotizacion_preview(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
        ),
        pk=pk,
    )

    detalles = (
        cotizacion.detalles.select_related("producto_cotizable")
        .filter(activo=True)
        .order_by("partida", "id")
    )

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
        "origen": request.GET.get("origen", ""),
    }

    return render(request, "ventas/cotizaciones/preview.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def cotizacion_enviar_revision(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().prefetch_related("detalles"), pk=pk
    )

    if request.method != "POST":
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    es_reenvio_correccion = (
        cotizacion.estado == Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA
    )
    if not es_reenvio_correccion and cotizacion.estado != Cotizacion.EstadoCotizacion.BORRADOR:
        messages.error(
            request,
            "Esta cotización ya no puede enviarse a autorización desde este estado.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    detalles_activos = cotizacion.detalles.filter(activo=True)

    if not detalles_activos.exists():
        messages.error(
            request, "No puedes enviar a autorización una cotización sin partidas."
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    # Revalidar el estado real justo antes del envío. Esto evita que una
    # validación anterior permita enviar una partida cuya imagen fue retirada
    # o cuyos datos cambiaron después.
    resultado_actual = validar_cotizacion(cotizacion)
    cotizacion.resultado_validacion = resultado_actual
    cotizacion.validada = resultado_actual["puede_validar"]
    cotizacion.validada_en = timezone.now() if cotizacion.validada else None
    cotizacion.validada_por = request.user if cotizacion.validada else None
    cotizacion.save(
        update_fields=[
            "validada",
            "validada_en",
            "validada_por",
            "resultado_validacion",
            "actualizado_en",
        ]
    )

    if not cotizacion.validada:
        messages.error(
            request,
            (
                "No puedes enviar a autorización una cotización con "
                "elementos pendientes. Revisa nuevamente la validación."
            ),
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    cotizacion.recalcular_totales()

    if cotizacion.total <= Decimal("0.00") and not cotizacion_admite_total_cero(cotizacion):
        messages.error(
            request, "No puedes enviar a autorización una cotización con total en cero."
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if es_reenvio_correccion:
        try:
            cotizacion, correccion = reenviar_cotizacion_corregida(
                cotizacion.pk, request.user
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)
        notificar_revision_pendiente(cotizacion, correccion.etapa_origen)
        messages.success(
            request,
            f"La corrección #{correccion.numero} fue atendida y reenviada a {correccion.get_etapa_origen_display()}.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    estado_anterior = estado_cotizacion(cotizacion)
    cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
    cotizacion.save()
    registrar_evento_ventas(
        accion="COTIZACION_ENVIADA_REVISION",
        descripcion=f"Se envió {cotizacion.folio_presentacion} a revisión de Ventas.",
        actor=request.user, cotizacion=cotizacion,
        entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
        entidad_etiqueta=cotizacion.folio_presentacion,
        antes={"estado": estado_anterior},
        despues={"estado": estado_cotizacion(cotizacion)},
        metadatos={"etapa": RevisionCotizacion.Etapa.VENTAS},
        clave_deduplicacion=f"ventas:cotizacion:{cotizacion.pk}:revision:{cotizacion.actualizado_en.isoformat()}",
    )
    notificar_revision_pendiente(cotizacion, RevisionCotizacion.Etapa.VENTAS)

    messages.success(
        request,
        f"La cotización {cotizacion.folio_presentacion} fue enviada a revisión de Ventas.",
    )

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
def cotizaciones_autorizacion_index(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()

    cotizaciones = (
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
            "registro_folio__serie_folio",
        )
        .filter(
            estado__in=[
                Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
                Cotizacion.EstadoCotizacion.APROBADA,
                Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
            ],
            activo=True,
        )
        .order_by("-actualizado_en", "-creado_en")
    )

    if q:
        cotizaciones = cotizaciones.filter(
            Q(folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(asunto__icontains=q)
            | Q(creada_por__first_name__icontains=q)
            | Q(creada_por__last_name__icontains=q)
        )

    if estado:
        cotizaciones = cotizaciones.filter(estado=estado)

    context = {
        "cotizaciones": cotizaciones,
        "q": q,
        "estado": estado,
        "estados_autorizacion": [
            (
                Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
                "En revisión Dirección",
            ),
            (Cotizacion.EstadoCotizacion.APROBADA, "Aprobada"),
            (
                Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
                "Corrección solicitada",
            ),
        ],
    }

    return render(request, "ventas/cotizaciones/autorizacion/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
def cotizacion_autorizacion_detail(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
        ),
        pk=pk,
    )

    detalles = (
        cotizacion.detalles.select_related("producto_cotizable")
        .filter(activo=True)
        .order_by("partida", "id")
    )

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
    }

    return render(request, "ventas/cotizaciones/autorizacion/detail.html", context)


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
def cotizacion_autorizacion_aprobar(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != "POST":
        return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)

    if cotizacion.estado != Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION:
        messages.error(
            request,
            "Solo se pueden aprobar cotizaciones que estén en revisión de Dirección.",
        )
        return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)

    if not cotizacion.validada:
        messages.error(
            request,
            "No puedes aprobar una cotización que no ha sido validada.",
        )
        return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)

    cotizacion.recalcular_totales()
    cotizacion.estado = Cotizacion.EstadoCotizacion.APROBADA
    cotizacion.aprobada_por = request.user
    cotizacion.fecha_aprobacion = timezone.now()
    cotizacion.observaciones_direccion = request.POST.get(
        "observaciones_direccion", ""
    ).strip()
    cotizacion.save()

    messages.success(
        request, f"La cotización {cotizacion.folio_presentacion} fue aprobada correctamente."
    )

    return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "autorizar")
def cotizacion_autorizacion_solicitar_correccion(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != "POST":
        return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)

    if cotizacion.estado != Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION:
        messages.error(
            request, "Solo se puede solicitar corrección de cotizaciones en revisión."
        )
        return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)

    observaciones = request.POST.get("observaciones_direccion", "").strip()

    if not observaciones:
        messages.error(
            request, "Debes escribir el motivo o las observaciones de corrección."
        )
        return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)

    cotizacion.estado = Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA
    cotizacion.observaciones_direccion = observaciones
    cotizacion.aprobada_por = None
    cotizacion.fecha_aprobacion = None
    cotizacion.save()

    messages.warning(
        request, f"Se solicitó corrección para la cotización {cotizacion.folio_presentacion}."
    )

    return redirect("ventas:cotizacion_autorizacion_detail", pk=cotizacion.pk)


def catalogo_index_filtrado(request, tipos_permitidos, titulo, subtitulo, template):
    q = request.GET.get("q", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    estado = request.GET.get("estado", "").strip()

    productos = (
        ProductoCotizable.objects.select_related(
            "clave_sat",
            "unidad_sat",
        )
        .filter(tipo__in=tipos_permitidos)
        .order_by("nombre")
    )

    if q:
        productos = productos.filter(
            Q(codigo_interno__icontains=q)
            | Q(nombre__icontains=q)
            | Q(descripcion_cotizacion__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(clave_sat__clave__icontains=q)
            | Q(clave_sat__descripcion__icontains=q)
            | Q(unidad_sat__clave__icontains=q)
            | Q(unidad_sat__descripcion__icontains=q)
        )

    if tipo and tipo in tipos_permitidos:
        productos = productos.filter(tipo=tipo)

    if estado == "activos":
        productos = productos.filter(activo=True)
    elif estado == "inactivos":
        productos = productos.filter(activo=False)
    elif estado == "precio_pendiente":
        productos = productos.filter(requiere_actualizacion_precio=True)

    tipos_producto = [
        item
        for item in ProductoCotizable.TipoConcepto.choices
        if item[0] in tipos_permitidos
    ]

    context = {
        "productos": productos,
        "q": q,
        "tipo": tipo,
        "estado": estado,
        "tipos_producto": tipos_producto,
        "titulo_catalogo": titulo,
        "subtitulo_catalogo": subtitulo,
    }

    return render(request, template, context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def catalogo_productos_index(request):
    request.GET = request.GET.copy()
    return catalogo_index_filtrado(
        request,
        tipos_permitidos=[
            ProductoCotizable.TipoConcepto.PRODUCTO,
            ProductoCotizable.TipoConcepto.MATERIAL,
            ProductoCotizable.TipoConcepto.EQUIPO,
            ProductoCotizable.TipoConcepto.PAQUETE,
            ProductoCotizable.TipoConcepto.MISCELANEO,
            ProductoCotizable.TipoConcepto.OTRO,
        ],
        titulo="Catálogo de productos",
        subtitulo="Productos, materiales y equipos disponibles para cotización.",
        template="ventas/catalogo/index.html",
    )


@login_required
@permiso_modulo_required("VENTAS", "ver")
def catalogo_servicios_index(request):
    request.GET = request.GET.copy()
    return catalogo_index_filtrado(
        request,
        tipos_permitidos=[
            ProductoCotizable.TipoConcepto.SERVICIO,
            ProductoCotizable.TipoConcepto.MANO_OBRA,
        ],
        titulo="Catálogo de servicios",
        subtitulo="Servicios y mano de obra disponibles para cotización.",
        template="ventas/catalogo/index.html",
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_ignorar_servicio_sugerido(request, pk, regla_pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != "POST":
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if not cotizacion_puede_editar(cotizacion):
        messages.error(request, "Esta cotización ya no permite ignorar sugerencias.")
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    regla = get_object_or_404(
        ReglaSugerenciaServicio,
        pk=regla_pk,
        activo=True,
    )

    SugerenciaServicioIgnorada.objects.get_or_create(
        cotizacion=cotizacion,
        regla=regla,
        defaults={
            "ignorada_por": request.user,
        },
    )

    messages.info(
        request, f"Se ignoró la sugerencia: {regla.servicio_sugerido.nombre}."
    )

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_agregar_servicio_sugerido(request, pk, regla_pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != "POST":
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request, "Esta cotización ya no permite agregar servicios sugeridos."
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    regla = get_object_or_404(
        ReglaSugerenciaServicio.objects.select_related("servicio_sugerido"),
        pk=regla_pk,
        activo=True,
    )

    servicio = regla.servicio_sugerido

    if not servicio.activo:
        messages.error(
            request, "El servicio sugerido ya no está activo en el catálogo."
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if servicio.tipo not in [
        ProductoCotizable.TipoConcepto.SERVICIO,
        ProductoCotizable.TipoConcepto.MANO_OBRA,
    ]:
        messages.error(request, "La regla seleccionada no apunta a un servicio válido.")
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    ya_existe = cotizacion.detalles.filter(
        activo=True,
        producto_cotizable=servicio,
    ).exists()

    if ya_existe:
        messages.info(request, "Este servicio ya está agregado en la cotización.")
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    ultima_partida = (
        cotizacion.detalles.filter(activo=True).order_by("-partida").first()
    )

    partida = 1

    if ultima_partida:
        partida = ultima_partida.partida + 1

    CotizacionDetalle.objects.create(
        cotizacion=cotizacion,
        producto_cotizable=servicio,
        nombre_concepto=servicio.nombre,
        partida=partida,
        tipo=servicio.tipo,
        cantidad=Decimal("1.00"),
        descripcion=servicio.descripcion_cotizacion,
        unidad=(
            "SERV" if str(servicio.unidad_cotizacion or "").strip().upper() in {"", "PZA"}
            else str(servicio.unidad_cotizacion).strip().upper()
        ),
        clave_sat=servicio.clave_sat.clave if servicio.clave_sat else "",
        unidad_sat=servicio.unidad_sat.clave if servicio.unidad_sat else "",
        costo_unitario=servicio.costo_vigente,
        precio_unitario=servicio.precio_unitario_vigente,
        porcentaje_ganancia=Decimal("0.00"),
        mostrar_imagen=servicio.mostrar_imagen_cotizacion,
    )

    messages.success(request, f"Se agregó el servicio sugerido: {servicio.nombre}.")

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


def obtener_contacto_principal_cliente(cliente):
    if not cliente:
        return None

    if hasattr(cliente, "contactos"):
        contacto = (
            cliente.contactos.filter(activo=True)
            .order_by("-principal", "nombre")
            .first()
        )
        if contacto:
            return contacto

    return None


def obtener_configuracion_envio_cotizaciones():
    configuracion = ConfiguracionEnvioCotizaciones.objects.filter(activo=True).first()

    if configuracion:
        return configuracion

    return ConfiguracionEnvioCotizaciones.objects.create(
        nombre="Configuración principal de Ventas",
        activo=True,
        correo_remitente="ventas@gdsmx.com",
    )


def formatear_total_envio(valor):
    if valor is None:
        return "0.00"

    return f"{valor:,.2f}"


def obtener_contexto_envio_cotizacion(cotizacion):
    cliente = "cliente"

    if cotizacion.cliente:
        cliente = cotizacion.cliente.nombre_comercial

    asunto = cotizacion.asunto or "su solicitud de servicio"

    return {
        "folio": cotizacion.folio_presentacion,
        "cliente": cliente,
        "asunto": asunto,
        "total": formatear_total_envio(cotizacion.total),
        "subtotal": formatear_total_envio(cotizacion.subtotal),
        "iva": formatear_total_envio(cotizacion.iva),
        "fecha": cotizacion.fecha.strftime("%d/%m/%Y") if cotizacion.fecha else "",
    }


def aplicar_plantilla_envio(plantilla, cotizacion):
    contexto = obtener_contexto_envio_cotizacion(cotizacion)

    try:
        return plantilla.format(**contexto)
    except KeyError:
        return plantilla


def construir_asunto_envio_cotizacion(cotizacion, configuracion=None):
    if configuracion is None:
        configuracion = obtener_configuracion_envio_cotizaciones()

    return aplicar_plantilla_envio(
        configuracion.asunto_correo or "Cotización {folio}",
        cotizacion,
    )


def construir_mensaje_envio_cotizacion(
    cotizacion, medio="WHATSAPP", configuracion=None
):
    if configuracion is None:
        configuracion = obtener_configuracion_envio_cotizaciones()

    if medio == "CORREO":
        plantilla = configuracion.mensaje_correo
    else:
        plantilla = configuracion.mensaje_whatsapp

    return aplicar_plantilla_envio(plantilla, cotizacion)


def limpiar_telefono_whatsapp(telefono, codigo_pais="52"):
    if not telefono:
        return ""

    telefono_limpio = "".join([c for c in str(telefono) if c.isdigit()])

    if len(telefono_limpio) == 10:
        telefono_limpio = f"{codigo_pais}{telefono_limpio}"

    return telefono_limpio


@login_required
@permiso_modulo_required("VENTAS", "enviar")
def cotizaciones_envio_index(request):
    q = request.GET.get("q", "").strip()
    estado_envio = request.GET.get("estado_envio", "").strip()

    cotizaciones = (
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "aprobada_por",
            "enviada_por",
        )
        .filter(
            estado__in=[
                Cotizacion.EstadoCotizacion.APROBADA,
                Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
            ],
            activo=True,
        )
        .order_by("-fecha_aprobacion", "-actualizado_en")
    )

    if q:
        cotizaciones = cotizaciones.filter(
            Q(folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(asunto__icontains=q)
            | Q(aprobada_por__first_name__icontains=q)
            | Q(aprobada_por__last_name__icontains=q)
        )

    if estado_envio:
        cotizaciones = cotizaciones.filter(estado_envio=estado_envio)

    for cotizacion in cotizaciones:
        contacto_envio = obtener_contacto_principal_cliente(cotizacion.cliente)

        cotizacion.contacto_envio = contacto_envio
        cotizacion.telefono_envio = (
            contacto_envio.telefono
            if contacto_envio and contacto_envio.telefono
            else ""
        )
        cotizacion.correo_envio = (
            contacto_envio.correo if contacto_envio and contacto_envio.correo else ""
        )

    context = {
        "cotizaciones": cotizaciones,
        "q": q,
        "estado_envio": estado_envio,
        "estados_envio": Cotizacion.EstadoEnvio.choices,
    }

    return render(request, "ventas/cotizaciones/envio/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "enviar")
@require_POST
@csrf_protect
def cotizacion_envio_whatsapp(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.APROBADA,
        activo=True,
    )

    configuracion = obtener_configuracion_envio_cotizaciones()

    contacto = obtener_contacto_principal_cliente(cotizacion.cliente)

    telefono = contacto.telefono if contacto and hasattr(contacto, "telefono") else ""

    telefono_limpio = limpiar_telefono_whatsapp(
        telefono, configuracion.codigo_pais_whatsapp or "52"
    )

    mensaje = construir_mensaje_envio_cotizacion(
        cotizacion,
        medio="WHATSAPP",
        configuracion=configuracion,
    )

    cotizacion.estado_envio = Cotizacion.EstadoEnvio.PREPARADO_WHATSAPP
    cotizacion.medio_envio = Cotizacion.MedioEnvio.WHATSAPP
    cotizacion.enviada_por = request.user
    cotizacion.fecha_envio = timezone.now()
    cotizacion.save(
        update_fields=[
            "estado_envio",
            "medio_envio",
            "enviada_por",
            "fecha_envio",
            "actualizado_en",
        ]
    )

    mensaje_url = quote(mensaje)

    if telefono_limpio:
        url = (
            f"https://web.whatsapp.com/send?phone={telefono_limpio}&text={mensaje_url}"
        )
    else:
        url = f"https://web.whatsapp.com/"

    return HttpResponseRedirect(url)


@login_required
@permiso_modulo_required("VENTAS", "enviar")
@require_POST
@csrf_protect
def cotizacion_envio_correo(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.APROBADA,
        activo=True,
    )

    configuracion = obtener_configuracion_envio_cotizaciones()

    contacto = obtener_contacto_principal_cliente(cotizacion.cliente)

    correo = contacto.correo or "" if contacto and hasattr(contacto, "correo") else ""

    asunto = construir_asunto_envio_cotizacion(
        cotizacion,
        configuracion=configuracion,
    )

    cuerpo = construir_mensaje_envio_cotizacion(
        cotizacion,
        medio="CORREO",
        configuracion=configuracion,
    )

    cotizacion.estado_envio = Cotizacion.EstadoEnvio.PREPARADO_CORREO
    cotizacion.medio_envio = Cotizacion.MedioEnvio.CORREO
    cotizacion.enviada_por = request.user
    cotizacion.fecha_envio = timezone.now()
    cotizacion.save(
        update_fields=[
            "estado_envio",
            "medio_envio",
            "enviada_por",
            "fecha_envio",
            "actualizado_en",
        ]
    )

    mailto_url = f"mailto:{correo}" f"?subject={quote(asunto)}" f"&body={quote(cuerpo)}"

    context = {
        "cotizacion": cotizacion,
        "mailto_url": mailto_url,
    }

    return render(
        request,
        "ventas/cotizaciones/envio/abrir_correo.html",
        {
            "cotizacion": cotizacion,
            "mailto_url": mailto_url,
            "configuracion_envio": configuracion,
        },
    )


@login_required
@permiso_modulo_required("VENTAS", "enviar")
def cotizacion_envio_marcar_impresa(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion,
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.APROBADA,
        activo=True,
    )

    if request.method != "POST":
        return redirect("ventas:cotizaciones_envio")

    cotizacion.estado_envio = Cotizacion.EstadoEnvio.IMPRESA
    cotizacion.medio_envio = Cotizacion.MedioEnvio.IMPRESO
    cotizacion.enviada_por = request.user
    cotizacion.fecha_envio = timezone.now()
    cotizacion.save(
        update_fields=[
            "estado_envio",
            "medio_envio",
            "enviada_por",
            "fecha_envio",
            "actualizado_en",
        ]
    )

    messages.success(
        request, f"La cotización {cotizacion.folio_presentacion} fue marcada como impresa."
    )

    return redirect("ventas:cotizaciones_envio")


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def cotizacion_reordenar_detalles(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion,
        pk=pk,
        activo=True,
    )

    if not cotizacion_puede_editar(cotizacion):
        return JsonResponse(
            {
                "ok": False,
                "message": "La cotización está bloqueada y no se puede reordenar.",
            },
            status=403,
        )

    try:
        data = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"ok": False, "message": "Datos inválidos."}, status=400)

    orden = data.get("orden", [])

    if data.get("modo") == "agrupar_unidades":
        from apps.ventas.services.orden_partidas import reordenar_cotizacion_por_unidad

        resultado = reordenar_cotizacion_por_unidad(cotizacion.pk)
        return JsonResponse(
            {
                "ok": True,
                "modificado": resultado.modificado,
                "orden": [str(detalle_id) for detalle_id in resultado.orden_ids],
                "message": (
                    "Partidas agrupadas y guardadas correctamente."
                    if resultado.modificado
                    else "Las partidas ya estaban agrupadas correctamente."
                ),
            }
        )

    if not isinstance(orden, list) or not orden:
        return JsonResponse(
            {"ok": False, "message": "No se recibió el orden de partidas."}, status=400
        )

    detalles_validos = cotizacion.detalles.filter(
        activo=True,
        pk__in=orden,
    )

    detalles_map = {str(detalle.pk): detalle for detalle in detalles_validos}

    if len(detalles_map) != len(orden):
        return JsonResponse(
            {"ok": False, "message": "El orden contiene partidas inválidas."},
            status=400,
        )
    detalles_modificados = []

    for index, detalle_id in enumerate(orden, start=1):
        detalle = detalles_map.get(str(detalle_id))

        if detalle and detalle.partida != index:
            detalle.partida = index
            detalles_modificados.append(detalle)

    if detalles_modificados:
        CotizacionDetalle.objects.bulk_update(
            detalles_modificados,
            ["partida"],
        )

        cotizacion.invalidar_validacion()

    return JsonResponse(
        {
            "ok": True,
            "message": "Partidas reordenadas correctamente.",
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "enviar")
@transaction.atomic
def cotizacion_envio_confirmar(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.APROBADA,
        activo=True,
    )

    if request.method == "POST":
        estado_anterior = estado_cotizacion(cotizacion)
        expediente_anterior = estado_expediente(cotizacion.expediente) if cotizacion.expediente else None
        medio_envio = request.POST.get("medio_envio", "").strip()

        if not medio_envio or medio_envio == Cotizacion.MedioEnvio.SIN_MEDIO:
            medio_envio = cotizacion.medio_envio

        if medio_envio == Cotizacion.MedioEnvio.WHATSAPP:
            cotizacion.estado_envio = Cotizacion.EstadoEnvio.ENVIADA_WHATSAPP
            cotizacion.medio_envio = Cotizacion.MedioEnvio.WHATSAPP

        elif medio_envio == Cotizacion.MedioEnvio.CORREO:
            cotizacion.estado_envio = Cotizacion.EstadoEnvio.ENVIADA_CORREO
            cotizacion.medio_envio = Cotizacion.MedioEnvio.CORREO

        else:
            messages.error(
                request, "No se pudo confirmar el envío porque no hay un medio válido."
            )
            return redirect(
                f"/ventas/cotizaciones/{cotizacion.pk}/"
                f"?embed=1&origen=envio&actualizar=1"
            )

        cotizacion.estado = Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE

        if cotizacion.expediente:
            cotizacion.expediente.estado = ExpedienteServicio.EstadoExpediente.COTIZADO
            cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])

        cotizacion.enviada_por = request.user
        cotizacion.fecha_envio = timezone.now()

        cotizacion.save(
            update_fields=[
                "estado",
                "estado_envio",
                "medio_envio",
                "enviada_por",
                "fecha_envio",
                "actualizado_en",
            ]
        )
        registrar_evento_ventas(
            accion="COTIZACION_ENVIADA_CLIENTE",
            descripcion=f"Se confirmó el envío comercial de {cotizacion.folio_presentacion}.",
            actor=request.user, cotizacion=cotizacion,
            entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
            entidad_etiqueta=cotizacion.folio_presentacion,
            antes={"estado": estado_anterior},
            despues={"estado": estado_cotizacion(cotizacion)},
            metadatos={"medio": cotizacion.medio_envio},
            clave_deduplicacion=f"ventas:cotizacion:{cotizacion.pk}:envio-cliente",
        )
        if cotizacion.expediente and expediente_anterior != estado_expediente(cotizacion.expediente):
            registrar_evento_ventas(
                accion="EXPEDIENTE_ESTADO_CAMBIADO",
                descripcion="El expediente cambió de estado por el envío de la cotización.",
                actor=request.user, expediente=cotizacion.expediente,
                entidad_tipo="ventas.ExpedienteServicio", entidad_id=cotizacion.expediente_id,
                entidad_etiqueta=cotizacion.expediente.folio,
                antes={"estado": expediente_anterior},
                despues={"estado": estado_expediente(cotizacion.expediente)},
                referencias={"cotizacion_id": cotizacion.pk},
                metadatos={"causa": "COTIZACION_ENVIADA_CLIENTE"},
            )

        resolver_evento_flujo(
            evento="COTIZACION_APROBADA",
            referencia_id=cotizacion.pk,
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        )

        messages.success(
            request,
            f"La cotización {cotizacion.folio_presentacion} fue marcada como enviada correctamente.",
        )

    return redirect("ventas:cotizaciones_envio")


@login_required
@permiso_modulo_required("VENTAS", "enviar")
@transaction.atomic
def cotizacion_cliente_acepta(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
        activo=True,
    )

    if request.method == "POST":
        estado_anterior = estado_cotizacion(cotizacion)
        expediente_anterior = estado_expediente(cotizacion.expediente) if cotizacion.expediente else None
        cotizacion.estado = Cotizacion.EstadoCotizacion.ACEPTADA

        control_anticipo = obtener_o_crear_control_anticipo(
            cotizacion, usuario=request.user
        )

        if cotizacion.expediente:
            cotizacion.expediente.estado = (
                ExpedienteServicio.EstadoExpediente.PENDIENTE_ANTICIPO
            )
            cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])

        cotizacion.save(
            update_fields=[
                "estado",
                "actualizado_en",
            ]
        )
        registrar_evento_ventas(
            accion="COTIZACION_RESPUESTA_CLIENTE",
            descripcion=f"Se registró la aceptación del cliente para {cotizacion.folio_presentacion}.",
            actor=request.user, cotizacion=cotizacion,
            entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
            entidad_etiqueta=cotizacion.folio_presentacion,
            antes={"estado": estado_anterior},
            despues={"estado": estado_cotizacion(cotizacion)},
            referencias={"control_anticipo_id": control_anticipo.pk},
            metadatos={"decision": "ACEPTADA", "tipo_cotizacion": cotizacion.tipo_cotizacion},
            clave_deduplicacion=f"ventas:cotizacion:{cotizacion.pk}:respuesta:aceptada",
        )
        if cotizacion.expediente and expediente_anterior != estado_expediente(cotizacion.expediente):
            registrar_evento_ventas(
                accion="EXPEDIENTE_ESTADO_CAMBIADO",
                descripcion="El expediente cambió de estado por la aceptación del cliente.",
                actor=request.user, expediente=cotizacion.expediente,
                entidad_tipo="ventas.ExpedienteServicio", entidad_id=cotizacion.expediente_id,
                entidad_etiqueta=cotizacion.expediente.folio,
                antes={"estado": expediente_anterior},
                despues={"estado": estado_expediente(cotizacion.expediente)},
                referencias={"cotizacion_id": cotizacion.pk},
                metadatos={"causa": "COTIZACION_CLIENTE_ACEPTADA", "tipo_cotizacion": cotizacion.tipo_cotizacion},
            )

        messages.success(
            request,
            f"La cotización {cotizacion.folio_presentacion} fue marcada como aceptada por el cliente.",
        )

    return redirect(
        f"/ventas/cotizaciones/{cotizacion.pk}/" f"?embed=1&origen=envio&actualizar=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "enviar")
@transaction.atomic
def cotizacion_cliente_rechaza(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
        activo=True,
    )

    if request.method == "POST":
        estado_anterior = estado_cotizacion(cotizacion)
        expediente_anterior = estado_expediente(cotizacion.expediente) if cotizacion.expediente else None
        motivo = request.POST.get("motivo_rechazo", "").strip()

        cotizacion.estado = Cotizacion.EstadoCotizacion.RECHAZADA

        if motivo:
            cotizacion.observaciones_internas = (
                f'{cotizacion.observaciones_internas or ""}\n\n'
                f"Rechazo del cliente: {motivo}"
            ).strip()

        if cotizacion.expediente:
            cotizacion.expediente.estado = (
                ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
            )
            cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])

        cotizacion.save(
            update_fields=[
                "estado",
                "observaciones_internas",
                "actualizado_en",
            ]
        )
        registrar_evento_ventas(
            accion="COTIZACION_RESPUESTA_CLIENTE",
            descripcion=f"Se registró el rechazo del cliente para {cotizacion.folio_presentacion}.",
            actor=request.user, cotizacion=cotizacion,
            entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
            entidad_etiqueta=cotizacion.folio_presentacion,
            antes={"estado": estado_anterior},
            despues={"estado": estado_cotizacion(cotizacion)},
            metadatos={"decision": "RECHAZADA", "tipo_cotizacion": cotizacion.tipo_cotizacion},
            clave_deduplicacion=f"ventas:cotizacion:{cotizacion.pk}:respuesta:rechazada",
        )
        if cotizacion.expediente and expediente_anterior != estado_expediente(cotizacion.expediente):
            registrar_evento_ventas(
                accion="EXPEDIENTE_ESTADO_CAMBIADO",
                descripcion="El expediente cambió de estado por el rechazo del cliente.",
                actor=request.user, expediente=cotizacion.expediente,
                entidad_tipo="ventas.ExpedienteServicio", entidad_id=cotizacion.expediente_id,
                entidad_etiqueta=cotizacion.expediente.folio,
                antes={"estado": expediente_anterior},
                despues={"estado": estado_expediente(cotizacion.expediente)},
                referencias={"cotizacion_id": cotizacion.pk},
                metadatos={"causa": "COTIZACION_CLIENTE_RECHAZADA"},
            )

        messages.warning(
            request,
            f"La cotización {cotizacion.folio_presentacion} fue marcada como rechazada por el cliente.",
        )

    return redirect(
        f"/ventas/cotizaciones/{cotizacion.pk}/" f"?embed=1&origen=envio&actualizar=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cotizaciones_aceptadas_index(request):
    q = request.GET.get("q", "").strip()
    estado_anticipo = request.GET.get("estado_anticipo", "").strip()

    cotizaciones = (
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "enviada_por",
            "control_anticipo",
            "requisicion_material",
        )
        .prefetch_related(
            "pagos__registrado_por",
            "requisicion_material__preparaciones_almacen__vales_salida__conclusion_visita",
        )
        .filter(
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            activo=True,
        )
        .order_by("-actualizado_en")
    )

    if q:
        cotizaciones = cotizaciones.filter(
            Q(folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(asunto__icontains=q)
            | Q(expediente__folio__icontains=q)
        )

    if estado_anticipo:
        cotizaciones = cotizaciones.filter(control_anticipo__estado=estado_anticipo)

    pago_nota_reciente = None
    pago_nota_id = request.GET.get("nota_remision_pago", "").strip()
    if pago_nota_id.isdigit():
        pago_nota_reciente = PagoCotizacion.objects.select_related("cotizacion").filter(
            pk=int(pago_nota_id),
            forma_pago="Efectivo",
            cotizacion__estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            cotizacion__activo=True,
        ).first()

    cotizaciones = list(cotizaciones)

    for cotizacion in cotizaciones:
        saldo_total_pendiente = cotizacion.total or Decimal("0.00")
        try:
            cotizacion.control_anticipo_obj = cotizacion.control_anticipo
            total_movimientos = sum(
                (pago.monto for pago in cotizacion.pagos.all()), Decimal("0.00")
            )
            cotizacion.control_anticipo_obj.monto_historico = max(
                cotizacion.control_anticipo_obj.monto_recibido - total_movimientos,
                Decimal("0.00"),
            )
            cotizacion.control_anticipo_obj.anticipo_recibido = min(
                cotizacion.control_anticipo_obj.monto_recibido,
                cotizacion.control_anticipo_obj.monto_requerido,
            )
            cotizacion.control_anticipo_obj.liquidada = (
                cotizacion.control_anticipo_obj.saldo_total_pendiente
                <= Decimal("0.00")
            )
            saldo_total_pendiente = (
                cotizacion.control_anticipo_obj.saldo_total_pendiente
            )
        except ControlAnticipoCotizacion.DoesNotExist:
            cotizacion.control_anticipo_obj = None
        try:
            cotizacion.requisicion_material_obj = cotizacion.requisicion_material
        except RequisicionMaterialVenta.DoesNotExist:
            cotizacion.requisicion_material_obj = None
        expediente_cerrado = bool(
            cotizacion.expediente
            and cotizacion.expediente.estado
            == ExpedienteServicio.EstadoExpediente.CERRADO
        )
        cotizacion.modo_consulta_pagos = (
            expediente_cerrado
            or saldo_total_pendiente <= Decimal("0.00")
        )
        cotizacion.permite_registrar_pago = not cotizacion.modo_consulta_pagos
        cotizacion.clave_idempotencia_pago = (
            uuid.uuid4() if cotizacion.permite_registrar_pago else None
        )

        control = cotizacion.control_anticipo_obj
        if control is None:
            cotizacion.estado_financiero_texto = "Sin pagos registrados"
            cotizacion.estado_financiero_clase = "sipres-badge--pending"
        elif control.saldo_total_pendiente <= Decimal("0.00"):
            cotizacion.estado_financiero_texto = "Liquidada"
            cotizacion.estado_financiero_clase = "sipres-badge--success"
        elif control.estado == ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO:
            cotizacion.estado_financiero_texto = "Anticipo cubierto · saldo pendiente"
            cotizacion.estado_financiero_clase = "sipres-badge--warning"
        else:
            cotizacion.estado_financiero_texto = control.get_estado_display()
            cotizacion.estado_financiero_clase = (
                "sipres-badge--warning"
                if control.estado == ControlAnticipoCotizacion.EstadoAnticipo.PARCIAL
                else "sipres-badge--pending"
            )

        requisicion = cotizacion.requisicion_material_obj
        if expediente_cerrado:
            cotizacion.estado_operativo_texto = "Servicio cerrado"
            cotizacion.estado_operativo_clase = "sipres-badge--success"
        elif cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
            cotizacion.estado_operativo_texto = "Adicional comercial · sin nueva logística"
            cotizacion.estado_operativo_clase = "sipres-badge--muted"
        elif not requisicion:
            cotizacion.estado_operativo_texto = (
                "Activación incompleta"
                if cotizacion.fecha_envio_proyectos
                else "Pendiente de activación operativa"
            )
            cotizacion.estado_operativo_clase = "sipres-badge--attention"
        else:
            preparaciones = sorted(
                requisicion.preparaciones_almacen.all(),
                key=lambda item: (item.numero_visita, item.pk),
            )
            ultima = preparaciones[-1] if preparaciones else None
            conclusion = None
            if ultima:
                conclusiones = [
                    getattr(vale, "conclusion_visita", None)
                    for vale in ultima.vales_salida.all()
                ]
                conclusion = next((item for item in conclusiones if item), None)
            if conclusion and conclusion.resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
                cotizacion.estado_operativo_texto = "Requiere otra visita"
                cotizacion.estado_operativo_clase = "sipres-badge--attention"
            elif conclusion and conclusion.resultado == ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
                cotizacion.estado_operativo_texto = "Trabajo concluido · cierre pendiente"
                cotizacion.estado_operativo_clase = "sipres-badge--warning"
            elif ultima and ultima.numero_visita > 1:
                cotizacion.estado_operativo_texto = "Visita sucesiva pendiente"
                cotizacion.estado_operativo_clase = "sipres-badge--info"
            elif requisicion.proyectos_reviso_resultado_almacen:
                cotizacion.estado_operativo_texto = "Revisión de Proyectos completada"
                cotizacion.estado_operativo_clase = "sipres-badge--success"
            elif requisicion.resultado_almacen_enviado:
                cotizacion.estado_operativo_texto = "En revisión de Proyectos"
                cotizacion.estado_operativo_clase = "sipres-badge--info"
            else:
                cotizacion.estado_operativo_texto = "En proceso de Almacén"
                cotizacion.estado_operativo_clase = "sipres-badge--pending"

    context = {
        "cotizaciones": cotizaciones,
        "pago_nota_reciente": pago_nota_reciente,
        "q": q,
        "estado_anticipo": estado_anticipo,
        "estados_anticipo": ControlAnticipoCotizacion.EstadoAnticipo.choices,
    }

    return render(request, "ventas/cotizaciones/aceptadas/index.html", context)


def _pdf_nota_remision_efectivo(request, cotizacion, pago_id):
    """PDF comercial, vinculado a un pago en efectivo real; sin timbrado."""
    from django.contrib.staticfiles import finders
    from django.templatetags.static import static

    if not str(pago_id).isdigit():
        raise Http404("La nota solicitada no existe.")
    pago = get_object_or_404(
        PagoCotizacion.objects.select_related("registrado_por"),
        pk=int(pago_id),
        cotizacion=cotizacion,
        forma_pago="Efectivo",
    )
    anteriores = PagoCotizacion.objects.filter(
        cotizacion=cotizacion, pk__lt=pago.pk
    ).aggregate(total=Sum("monto"))["total"] or Decimal("0.00")
    todos = PagoCotizacion.objects.filter(cotizacion=cotizacion).aggregate(
        total=Sum("monto")
    )["total"] or Decimal("0.00")
    control = ControlAnticipoCotizacion.objects.filter(cotizacion=cotizacion).first()
    historico = max(
        (control.monto_recibido or Decimal("0.00")) - todos,
        Decimal("0.00"),
    ) if control else Decimal("0.00")
    saldo_anterior = max((cotizacion.total or Decimal("0.00")) - historico - anteriores, Decimal("0.00"))
    saldo_posterior = max(saldo_anterior - pago.monto, Decimal("0.00"))
    folio_nota = f"REM-{pago.creado_en.year}-{pago.pk:06d}"

    def logo_existente(candidatos):
        for ruta in candidatos:
            if finders.find(ruta):
                return request.build_absolute_uri(static(ruta))
        return None

    # SiPREs tiene logo en el sidebar. Para GDS se buscan nombres comunes,
    # y se ofrece una marca tipográfica si aún no se localiza el archivo real.
    logo_sipres = logo_existente(("img/logo/sipres_icon.png",))
    logo_gds = logo_existente((
        "img/logo/gds.png", "img/logo/GDS.png", "img/logo/logo_gds.png",
        "img/logo/gds_logo.png", "img/logo/logo-gds.png",
        "img/gds.png", "img/gds_logo.png", "img/logos/gds.png",
    ))
    context = {
        "cotizacion": cotizacion,
        "pago": pago,
        "folio_nota": folio_nota,
        "saldo_anterior": saldo_anterior,
        "saldo_posterior": saldo_posterior,
        "total_abonado_hasta_pago": historico + anteriores + pago.monto,
        "logo_sipres": logo_sipres,
        "logo_gds": logo_gds,
    }
    html = render_to_string("ventas/cotizaciones/aceptadas/nota_remision_pdf.html", context)
    base_url = request.build_absolute_uri("/")
    pdf = HTML(
        string=html,
        base_url=base_url,
        url_fetcher=crear_url_fetcher_estaticos(base_url=base_url),
    ).write_pdf()
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{folio_nota}.pdf"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@permiso_modulo_required("VENTAS", "ver")
@require_GET
def cotizacion_nota_remision_pdf(request, pk, pago_id):
    """Descarga segura de la nota comercial vinculada a un pago real en efectivo."""
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        activo=True,
    )
    return _pdf_nota_remision_efectivo(request, cotizacion, pago_id)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def cotizacion_registrar_anticipo(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        activo=True,
    )

    if (
        cotizacion.expediente
        and cotizacion.expediente.estado
        == ExpedienteServicio.EstadoExpediente.CERRADO
    ):
        messages.error(
            request,
            "No se pueden registrar pagos en un expediente cerrado.",
        )
        return redirect("ventas:cotizaciones_aceptadas")

    control = obtener_o_crear_control_anticipo(cotizacion, usuario=request.user)

    pago_registrado = None

    if request.method == "POST":
        expediente_anterior = estado_expediente(cotizacion.expediente) if cotizacion.expediente else None
        control_anterior = {
            "estado": control.estado,
            "monto_recibido": str(control.monto_recibido),
            "porcentaje_requerido": str(control.porcentaje_requerido),
        }
        porcentaje_requerido = limpiar_decimal_post(
            request.POST.get("porcentaje_requerido"), control.porcentaje_requerido
        )

        monto_pago = limpiar_decimal_post(
            request.POST.get("monto_pago"), Decimal("0.00")
        )

        forma_pago = request.POST.get("forma_pago", "").strip()
        referencia_pago = request.POST.get("referencia_pago", "").strip()
        observaciones = request.POST.get("observaciones", "").strip()
        fecha_pago_texto = request.POST.get("fecha_pago", "").strip()

        fecha_pago = parse_date(fecha_pago_texto) if fecha_pago_texto else None
        no_requiere_anticipo = request.POST.get("no_requiere_anticipo") == "on"

        if porcentaje_requerido is None or porcentaje_requerido < Decimal("0.00"):
            messages.error(request, "El porcentaje requerido no es válido.")
            return redirect("ventas:cotizaciones_aceptadas")

        if no_requiere_anticipo:
            if control.monto_recibido > Decimal("0.00"):
                messages.error(
                    request,
                    "Una cotización con pagos registrados no puede marcarse como sin anticipo.",
                )
                return redirect("ventas:cotizaciones_aceptadas")
            control.estado = ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE
            control.porcentaje_requerido = Decimal("0.00")
            control.monto_requerido = Decimal("0.00")
            control.fecha_pago = timezone.localdate()
            control.registrado_por = request.user
            control.save()
            evaluar_activacion_por_pago(cotizacion.pk, request.user)
            registrar_evento_ventas(
                accion="CONTROL_ANTICIPO_ACTUALIZADO",
                descripcion=f"Se marcó {cotizacion.folio_presentacion} como operación sin anticipo requerido.",
                actor=request.user, cotizacion=cotizacion,
                entidad_tipo="ventas.ControlAnticipoCotizacion", entidad_id=control.pk,
                entidad_etiqueta=f"Control de anticipo · {cotizacion.folio_presentacion}",
                antes={"atributos": control_anterior},
                despues={"atributos": {
                    "estado": control.estado,
                    "monto_recibido": str(control.monto_recibido),
                    "porcentaje_requerido": str(control.porcentaje_requerido),
                }},
                referencias={"control_anticipo_id": control.pk},
                metadatos={"causa": "NO_REQUIERE_ANTICIPO"},
            )
        else:
            try:
                pago_registrado, control = registrar_pago_cotizacion(
                    cotizacion.pk,
                    request.user,
                    monto_pago,
                    fecha_pago,
                    forma_pago,
                    referencia_pago,
                    observaciones,
                    porcentaje_requerido,
                    request.POST.get("clave_idempotencia"),
                )
            except ErrorPagoCotizacion as error:
                messages.error(request, str(error))
                return redirect("ventas:cotizaciones_aceptadas")

        if cotizacion.expediente:
            if control.estado in [
                ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
                ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
            ]:
                cotizacion.expediente.estado = (
                    ExpedienteServicio.EstadoExpediente.LISTO_PARA_OPERACION
                )
            else:
                cotizacion.expediente.estado = (
                    ExpedienteServicio.EstadoExpediente.PENDIENTE_ANTICIPO
                )

            cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])
            expediente_nuevo = estado_expediente(cotizacion.expediente)
            if expediente_anterior != expediente_nuevo:
                registrar_evento_ventas(
                    accion="EXPEDIENTE_ESTADO_CAMBIADO",
                    descripcion="El expediente cambió de estado al actualizar el anticipo.",
                    actor=request.user, expediente=cotizacion.expediente,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=cotizacion.expediente_id,
                    entidad_etiqueta=cotizacion.expediente.folio,
                    antes={"estado": expediente_anterior}, despues={"estado": expediente_nuevo},
                    referencias={"cotizacion_id": cotizacion.pk, "control_anticipo_id": control.pk},
                    metadatos={"causa": "CONTROL_ANTICIPO_ACTUALIZADO", "tipo_cotizacion": cotizacion.tipo_cotizacion},
                )

        messages.success(
            request,
            f"Se actualizó el control de anticipo de la cotización {cotizacion.folio_presentacion}.",
        )

    if (
        pago_registrado is not None
        and pago_registrado.forma_pago == "Efectivo"
        and request.POST.get("generar_nota_remision") == "1"
    ):
        return redirect(
            reverse("ventas:cotizaciones_aceptadas")
            + f"?embed=1&nota_remision_pago={pago_registrado.pk}"
        )
    return redirect("ventas:cotizaciones_aceptadas")


@login_required
@permiso_modulo_required("VENTAS", "enviar")
@transaction.atomic
def cotizacion_enviar_proyectos(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update(),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        activo=True,
    )
    if request.method != "POST":
        return redirect("ventas:cotizaciones_aceptadas")
    if hasattr(cotizacion, "requisicion_material"):
        messages.info(
            request, "Esta cotización ya cuenta con una requisición operativa."
        )
        return redirect("ventas:cotizaciones_aceptadas")
    try:
        control = cotizacion.control_anticipo
    except ControlAnticipoCotizacion.DoesNotExist:
        control = None
    estados_habilitados = {
        ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
        ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
    }
    if not control or control.estado not in estados_habilitados:
        messages.error(
            request, "Primero registra el anticipo o la condición de pago autorizada."
        )
        return redirect("ventas:cotizaciones_aceptadas")
    activada, _ = evaluar_activacion_por_pago(cotizacion.pk, request.user)
    cotizacion.refresh_from_db(fields=["fecha_envio_proyectos"])
    if activada:
        messages.success(
            request,
            "La operación fue activada y la requisición inicial se envió a Almacén.",
        )
    elif cotizacion.fecha_envio_proyectos:
        messages.info(
            request,
            "La operación ya estaba activa; no se duplicó la requisición ni su envío.",
        )
    else:
        messages.error(request, "La condición de anticipo todavía no habilita la operación.")
    return redirect("ventas:cotizaciones_aceptadas")




@login_required
@permiso_modulo_required("VENTAS", "enviar")
@require_POST
@transaction.atomic
def cotizacion_solicitar_ajuste_cliente(request, pk):
    """Jefatura solicita al cotizador asignado una versión por ajustes del cliente."""
    if not es_jefatura_ventas(request.user):
        raise PermissionDenied("Solo Jefatura de Ventas solicita ajustes posteriores al rechazo.")

    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related(
            "expediente", "expediente__cotizador_responsable", "cliente"
        ), pk=pk, activo=True,
    )
    ultima = Cotizacion.objects.filter(consecutivo=cotizacion.consecutivo, activo=True).order_by("-version", "-pk").first()
    if ultima is None or ultima.pk != cotizacion.pk or cotizacion.estado != Cotizacion.EstadoCotizacion.RECHAZADA:
        messages.error(request, "Solo puede solicitarse ajuste de la última versión rechazada.")
        return redirect("ventas:cotizacion_detail", pk=pk)

    responsable = cotizacion.expediente.cotizador_responsable if cotizacion.expediente else None
    if not responsable or not responsable.is_active or not usuario_tiene_permiso(responsable, "VENTAS", "editar"):
        messages.error(request, "Asigna un cotizador activo con permiso de editar en Ventas antes de enviar el aviso.")
        return redirect("ventas:cotizacion_detail", pk=pk)

    indicaciones = (request.POST.get("indicaciones_ajuste") or "").strip()
    if not indicaciones or len(indicaciones) > 2000:
        messages.error(request, "Indica el ajuste solicitado (entre 1 y 2000 caracteres).")
        return redirect("ventas:cotizacion_detail", pk=pk)

    notificacion, _ = notificar_evento_flujo(
        evento=EVENTO_AJUSTE_CLIENTE,
        referencia_id=cotizacion.pk,
        titulo=f"Cliente solicita ajustar cotización · {cotizacion.folio_presentacion}",
        mensaje=indicaciones,
        modulo_origen="VENTAS",
        modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        usuario_destino=responsable,
        url_destino=reverse("ventas:cotizacion_detail", args=[pk]) + "?embed=1&origen=ajuste-cliente",
        tab_id=f"ajuste-cliente-cotizacion-{pk}",
        tab_title="Ventas - Ajuste solicitado por cliente",
        tab_icon="bi-pencil-square",
        reactivar_si_resuelta=True,
    )
    # El reenvío es explícito: la lectura previa no debe ocultar el nuevo aviso.
    NotificacionSistema.objects.filter(pk=notificacion.pk).update(
        leida=False, fecha_leida=None, activo=True
    )
    registrar_evento_ventas(
        accion="COTIZACION_AJUSTE_CLIENTE_SOLICITADO",
        descripcion=f"Jefatura solicitó al cotizador asignado revisar la versión rechazada {cotizacion.folio_presentacion}.",
        actor=request.user, cotizacion=cotizacion,
        entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
        entidad_etiqueta=cotizacion.folio_presentacion,
        referencias={"cotizacion_id": cotizacion.pk},
        metadatos={"causa": "AJUSTE_SOLICITADO_CLIENTE"},
        clave_deduplicacion=f"ventas:cotizacion:{pk}:solicitar-ajuste:{uuid.uuid4().hex}",
    )
    messages.success(request, f"Solicitud enviada a {responsable.get_full_name() or responsable.username}.")
    return redirect("ventas:cotizacion_detail", pk=pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_copiar_nueva_version(request, pk):
    cotizacion_original = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        # Jefatura ya no genera versiones del cliente; las solicita al cotizador.
        # El superusuario conserva una vía de recuperación administrativa histórica.
        if not request.user.is_superuser:
            acciones = acciones_ajuste_cliente(request.user, cotizacion_original)
            if not acciones["puede_crear"]:
                raise PermissionDenied("Solo el cotizador asignado, una vez avisado, puede crear la siguiente versión.")

        # El expediente es una fila estable compartida por todas las versiones.
        # Bloquearlo serializa la lectura del MAX y la creación de la siguiente
        # versión, incluso cuando esa nueva fila todavía no existe.
        expediente_bloqueado = ExpedienteServicio.objects.select_for_update().get(
            pk=cotizacion_original.expediente_id
        )
        if not request.user.is_superuser and expediente_bloqueado.cotizador_responsable_id != request.user.pk:
            raise PermissionDenied("La asignación cambió; Jefatura debe notificar al responsable vigente.")

        ultima_cotizacion = (
            Cotizacion.objects.select_for_update()
            .filter(consecutivo=cotizacion_original.consecutivo)
            .order_by("-version", "-pk")
            .first()
        )

        if not ultima_cotizacion or ultima_cotizacion.pk != cotizacion_original.pk:
            messages.error(
                request,
                "Solo la versión más reciente de la cotización puede generar una nueva versión.",
            )
            return redirect("ventas:cotizacion_detail", pk=cotizacion_original.pk)

        if ultima_cotizacion.estado != Cotizacion.EstadoCotizacion.RECHAZADA:
            messages.error(
                request,
                "La versión más reciente debe estar rechazada por el cliente para generar una nueva versión.",
            )
            return redirect("ventas:cotizacion_detail", pk=cotizacion_original.pk)

        nueva_version = ultima_cotizacion.version + 1

        folio_base = cotizacion_original.folio_base
        folio_nuevo = f"{folio_base}-V{nueva_version}"

        solicitud_ajuste = solicitud_ajuste_cliente(cotizacion_original)
        if not request.user.is_superuser and (
            not solicitud_ajuste or solicitud_ajuste.usuario_destino_id != request.user.pk
        ):
            raise PermissionDenied("No existe una solicitud de ajuste vigente para este cotizador.")

        nueva_cotizacion = Cotizacion.objects.create(
            folio=folio_nuevo,
            consecutivo=cotizacion_original.consecutivo,
            version=nueva_version,
            tipo_cotizacion=cotizacion_original.tipo_cotizacion,
            cotizacion_original=cotizacion_original.cotizacion_original,
            expediente=cotizacion_original.expediente,
            cliente=cotizacion_original.cliente,
            tipo_formato=cotizacion_original.tipo_formato,
            membrete=cotizacion_original.membrete,
            condicion_pago=cotizacion_original.condicion_pago,
            asunto=cotizacion_original.asunto,
            porcentaje_ganancia=cotizacion_original.porcentaje_ganancia,
            iva_porcentaje=cotizacion_original.iva_porcentaje,
            vigencia_dias_habiles=cotizacion_original.vigencia_dias_habiles,
            tiempo_entrega=cotizacion_original.tiempo_entrega,
            condiciones_comerciales=cotizacion_original.condiciones_comerciales,
            observaciones_internas=(
                f"Nueva versión creada a partir de la cotización rechazada "
                f"{cotizacion_original.folio_presentacion}.\n\n"
                f'{cotizacion_original.observaciones_internas or ""}\n\n'
                + (f'Indicaciones de Jefatura: {solicitud_ajuste.mensaje}' if solicitud_ajuste else '')
            ).strip(),
            estado=Cotizacion.EstadoCotizacion.BORRADOR,
            estado_envio=Cotizacion.EstadoEnvio.PENDIENTE,
            medio_envio=Cotizacion.MedioEnvio.SIN_MEDIO,
            creada_por=request.user,
            activo=True,
        )

        detalles_originales = cotizacion_original.detalles.filter(activo=True).order_by(
            "partida", "id"
        )

        for detalle in detalles_originales:

            nuevo_detalle = CotizacionDetalle.objects.create(
                cotizacion=nueva_cotizacion,
                partida=detalle.partida,
                producto_cotizable=detalle.producto_cotizable,
                nombre_concepto=detalle.nombre_concepto,
                descripcion_original_site_survey=detalle.descripcion_original_site_survey,
                tipo=detalle.tipo,
                cantidad=detalle.cantidad,
                descripcion=detalle.descripcion,
                unidad=detalle.unidad,
                clave_sat=detalle.clave_sat,
                unidad_sat=detalle.unidad_sat,
                costo_unitario=detalle.costo_unitario,
                porcentaje_ganancia=detalle.porcentaje_ganancia,
                sin_costo_adicional=detalle.sin_costo_adicional,
                precio_unitario=detalle.precio_unitario,
                importe=detalle.importe,
                observaciones=detalle.observaciones,
                mostrar_imagen=detalle.mostrar_imagen,
                activo=True,
            )

            # =====================================================
            # COPIAR IMAGEN PROPIA DEL CONCEPTO MANUAL
            # =====================================================

            if not detalle.producto_cotizable_id and detalle.imagen_manual:
                try:
                    detalle.imagen_manual.open("rb")

                    contenido_imagen = detalle.imagen_manual.read()

                    detalle.imagen_manual.close()

                    nombre_imagen = (
                        f"concepto-{nuevo_detalle.pk}-" f"{uuid.uuid4().hex[:12]}.png"
                    )

                    nuevo_detalle.imagen_manual.save(
                        nombre_imagen,
                        ContentFile(contenido_imagen),
                        save=False,
                    )

                    CotizacionDetalle.objects.filter(pk=nuevo_detalle.pk).update(
                        imagen_manual=(nuevo_detalle.imagen_manual.name)
                    )

                except Exception:
                    # La creación de una nueva versión
                    # no debe fallar completamente si existe
                    # un problema aislado con un archivo.
                    pass

        nueva_cotizacion.recalcular_totales()

        if nueva_cotizacion.expediente:
            nueva_cotizacion.expediente.estado = (
                ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
            )
            nueva_cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])

        registrar_evento_ventas(
            accion="COTIZACION_NUEVA_VERSION",
            descripcion=f"Se creó {nueva_cotizacion.folio_presentacion} desde {cotizacion_original.folio_presentacion}.",
            actor=request.user, cotizacion=nueva_cotizacion,
            entidad_tipo="ventas.Cotizacion", entidad_id=nueva_cotizacion.pk,
            entidad_etiqueta=nueva_cotizacion.folio_presentacion,
            despues={"estado": estado_cotizacion(nueva_cotizacion), "totales": totales_cotizacion(nueva_cotizacion)},
            referencias={"cotizacion_anterior_id": cotizacion_original.pk},
            metadatos={"tipo_cotizacion": nueva_cotizacion.tipo_cotizacion, "numero_version": nueva_cotizacion.version},
            clave_deduplicacion=f"ventas:cotizacion-version:{nueva_cotizacion.pk}",
        )

        resolver_evento_flujo(
            evento=EVENTO_AJUSTE_CLIENTE,
            referencia_id=cotizacion_original.pk,
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        )
        messages.success(request, f"Se creó la nueva versión {nueva_cotizacion.folio_presentacion}.")

        return redirect("ventas:cotizacion_detail", pk=nueva_cotizacion.pk)

    return redirect("ventas:cotizacion_detail", pk=cotizacion_original.pk)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cotizacion_versiones_index(request, consecutivo):
    cotizaciones = (
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "creada_por",
            "aprobada_por",
        )
        .filter(
            consecutivo=consecutivo,
            activo=True,
        )
        .order_by("-version", "-creado_en")
    )

    cotizacion_base = cotizaciones.order_by("version").first()

    if not cotizacion_base:
        messages.error(request, "No se encontraron versiones para esta cotización.")
        return redirect("ventas:cotizaciones")

    registro_base = getattr(cotizacion_base, "registro_folio", None)
    cotizaciones = list(cotizaciones)
    for cotizacion in cotizaciones:
        cotizacion.acciones_ajuste = acciones_ajuste_cliente(request.user, cotizacion)
        if registro_base:
            cotizacion._registro_folio_base_presentacion = registro_base

    context = {
        "cotizacion_base": cotizacion_base,
        "cotizaciones": cotizaciones,
        "consecutivo": consecutivo,
    }

    return render(request, "ventas/cotizaciones/versiones.html", context)






@login_required
@permiso_modulo_required("VENTAS", "ver")
def requisicion_material_detail(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        ),
        pk=pk,
        activo=True,
    )

    detalles = (
        requisicion.detalles.select_related(
            "producto_cotizable",
            "cotizacion_detalle",
        )
        .filter(activo=True)
        .order_by("partida", "id")
    )
    origen = request.GET.get("origen", "").strip()
    preparacion_inicial = (
        requisicion.preparaciones_almacen.prefetch_related(
            "instaladores_programados",
            "instaladores_operativos__trabajador",
            "instaladores_operativos__personal_externo",
        )
        .filter(numero_visita=1)
        .first()
    )
    preparaciones = list(
        requisicion.preparaciones_almacen.order_by("numero_visita", "pk")
    )

    context = {
        "requisicion": requisicion,
        "detalles": detalles,
        "origen": origen,
        "preparacion_inicial": preparacion_inicial,
        "preparaciones": preparaciones,
    }

    return render(request, "ventas/requisiciones/material_detail.html", context)


@login_required
@permiso_cualquier_modulo_required(
    [("VENTAS", "ver"), ("PROYECTOS", "ver"), ("ALMACEN", "ver")],
    denegar_con_403=True,
)
@require_GET
def requisicion_material_pdf(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        ),
        pk=pk,
        activo=True,
    )

    detalles = (
        requisicion.detalles.select_related(
            "producto_cotizable",
            "cotizacion_detalle",
        )
        .filter(activo=True)
        .order_by("partida", "id")
    )

    context = {
        "requisicion": requisicion,
        "detalles": detalles,
    }

    html_string = render_to_string("ventas/requisiciones/material_pdf.html", context)

    base_url = request.build_absolute_uri("/")
    pdf_file = HTML(
        string=html_string,
        base_url=base_url,
        url_fetcher=crear_url_fetcher_estaticos(base_url=base_url),
    ).write_pdf()

    response = HttpResponse(pdf_file, content_type="application/pdf")

    modo = request.GET.get("modo", "").strip()

    if modo == "inline":
        response["Content-Disposition"] = (
            f'inline; filename="requisicion_{requisicion.folio}.pdf"'
        )
    else:
        response["Content-Disposition"] = (
            f'attachment; filename="requisicion_{requisicion.folio}.pdf"'
        )

    return response




















@login_required
@permiso_modulo_required("VENTAS", "ver")
def ventas_conciliacion_visita(request, pk):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cliente", "requisicion__cotizacion", "requisicion__expediente"
        ),
        pk=pk,
    )
    return render(
        request,
        "ventas/requisiciones/conciliacion_materiales.html",
        {
            "conciliacion": obtener_conciliacion_visita(preparacion),
            "preparacion": preparacion,
            "modo": "VENTAS",
        },
    )






@login_required
@permiso_modulo_required("VENTAS", "ver")
def ventas_conciliacion_servicio(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cliente", "cotizacion", "expediente"
        ),
        pk=pk,
        activo=True,
    )
    return render(
        request,
        "ventas/requisiciones/conciliacion_servicio.html",
        {
            "acumulado": obtener_conciliacion_servicio(requisicion),
            "requisicion": requisicion,
            "modo": "VENTAS",
        },
    )




def construir_descripcion_expediente_desde_site_survey(site_survey):
    partes = []

    if site_survey.descripcion:
        partes.append("DESCRIPCIÓN TÉCNICA DEL LEVANTAMIENTO:")
        partes.append(site_survey.descripcion.strip())

    if site_survey.lluvia_ideas:
        partes.append("")
        partes.append("OBSERVACIONES DE CAMPO:")
        partes.append(site_survey.lluvia_ideas.strip())

    if site_survey.materiales_sugeridos:
        partes.append("")
        partes.append("MATERIALES SUGERIDOS:")
        partes.append(site_survey.materiales_sugeridos.strip())

    if site_survey.servicios_propuestos:
        partes.append("")
        partes.append("SERVICIOS PROPUESTOS:")
        partes.append(site_survey.servicios_propuestos.strip())

    if not partes:
        partes.append(site_survey.titulo_proyecto)

    return "\n".join(partes)


def obtener_siguiente_accion_site_survey(site_survey):
    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        return {
            "tipo": "secondary",
            "icono": "bi-x-circle",
            "titulo": "Site Survey descartado",
            "descripcion": "Este levantamiento fue descartado y ya no continúa en el flujo.",
            "boton_texto": "",
            "boton_url": "",
        }

    if not site_survey.fecha_revision:
        return {
            "tipo": "warning",
            "icono": "bi-search",
            "titulo": "Revisar datos detectados",
            "descripcion": (
                "El Site Survey fue recibido. Revisa cliente, dirección, descripción, "
                "materiales, servicios y propuestas antes de continuar."
            ),
            "boton_texto": "Revisar Site Survey",
            "boton_url": "",
        }

    if not site_survey.cliente_vinculado_id:
        return {
            "tipo": "primary",
            "icono": "bi-person-plus",
            "titulo": "Registrar o vincular cliente",
            "descripcion": (
                "El Site Survey ya fue revisado, pero todavía no está relacionado "
                "con un cliente registrado en SiPREs."
            ),
            "boton_texto": "Registrar / vincular cliente",
            "boton_url": "",
        }

    if not site_survey.expediente_id:
        return {
            "tipo": "primary",
            "icono": "bi-folder-plus",
            "titulo": "Crear expediente",
            "descripcion": (
                "Ya hay cliente vinculado. El siguiente paso es crear el expediente "
                "del servicio usando la información del Site Survey."
            ),
            "boton_texto": "Crear expediente",
            "boton_url": "",
        }

    if not site_survey.cotizacion_id:
        return {
            "tipo": "info",
            "icono": "bi-file-earmark-text",
            "titulo": "Crear cotización sugerida",
            "descripcion": (
                "Ya existe expediente. Puedes generar una cotización sugerida con "
                "materiales y servicios detectados."
            ),
            "boton_texto": "Crear cotización",
            "boton_url": "",
        }

    return {
        "tipo": "success",
        "icono": "bi-check-circle",
        "titulo": "Flujo iniciado correctamente",
        "descripcion": (
            "El Site Survey ya está vinculado con cliente, expediente y cotización."
        ),
        "boton_texto": "Ver cotización",
        "boton_url": "",
    }


def construir_asunto_cotizacion_desde_site_survey(site_survey):
    sugerencias = generar_sugerencias_asunto_site_survey(site_survey)

    if sugerencias:
        return sugerencias[0][:240]

    asunto = (site_survey.titulo_proyecto or "").strip()

    if not asunto:
        asunto = f"Proyecto derivado del Site Survey " f"{site_survey.folio_externo}"

    return asunto[:240]


def construir_observaciones_cotizacion_desde_site_survey(site_survey):
    partes = [
        f"Cotización generada desde Site Survey {site_survey.folio_externo}.",
    ]

    if site_survey.descripcion:
        partes.append("")
        partes.append("DESCRIPCIÓN DEL LEVANTAMIENTO:")
        partes.append(site_survey.descripcion.strip())

    if site_survey.materiales_sugeridos:
        partes.append("")
        partes.append("MATERIALES SUGERIDOS:")
        partes.append(site_survey.materiales_sugeridos.strip())

    if site_survey.servicios_propuestos:
        partes.append("")
        partes.append("SERVICIOS PROPUESTOS:")
        partes.append(site_survey.servicios_propuestos.strip())

    if site_survey.propuestas_json:
        partes.append("")
        partes.append("PROPUESTAS DETECTADAS:")
        partes.append(
            "El Site Survey contiene propuestas u opciones. Revisar antes de agregar partidas definitivas."
        )

    return "\n".join(partes)


def normalizar_texto_sugerencia(texto):
    texto = str(texto or "").strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9ñ\s/.-]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto


def obtener_tokens_sugerencia(texto):
    texto = normalizar_texto_sugerencia(texto)

    palabras_ignoradas = {
        "de",
        "del",
        "la",
        "las",
        "el",
        "los",
        "para",
        "por",
        "con",
        "sin",
        "en",
        "y",
        "o",
        "a",
        "un",
        "una",
        "tipo",
        "sistema",
        "equipo",
        "material",
        "servicio",
        "instalacion",
        "configuracion",
    }

    return {
        token
        for token in texto.split()
        if len(token) >= 3 and token not in palabras_ignoradas
    }


def limpiar_linea_site_survey(linea):
    linea = str(linea or "").strip()
    linea = re.sub(r"^[\-\*\•\u2022]+", "", linea).strip()
    # Distinguir numeración de listas ("1. Cámara") de decimales ("2.5 metros").
    linea = re.sub(r"^\d+(?:\)|\.(?=\s))\s*", "", linea).strip()
    linea = re.sub(r"\s+", " ", linea).strip()
    return linea


def es_linea_ignorable_site_survey(linea):
    texto = normalizar_texto_sugerencia(linea)

    if len(texto) < 4:
        return True

    encabezados = {
        "materiales",
        "materiales sugeridos",
        "servicios",
        "servicios propuestos",
        "propuesta",
        "propuestas",
        "descripcion",
        "observaciones",
        "total",
        "subtotal",
        "iva",
        "cantidad",
        "unidad",
        "concepto",
        "partida",
    }

    return texto in encabezados


MAPA_UNIDADES_SITE_SURVEY = {
    "pza": "PZA", "pzas": "PZA", "pieza": "PZA", "piezas": "PZA",
    "unidad": "PZA", "unidades": "PZA",
    "m": "MTS", "ml": "MTS", "mt": "MTS", "mts": "MTS",
    "metro": "MTS", "metros": "MTS",
    "bobina": "BOBINA", "bobinas": "BOBINA",
    "caja": "CAJA", "cajas": "CAJA", "kit": "KIT", "kits": "KIT",
    "lote": "LOTE", "lotes": "LOTE",
    "serv": "SERV", "servicio": "SERV", "servicios": "SERV",
}


def normalizar_unidad_site_survey(unidad, tipo_detectado="MATERIAL"):
    predeterminada = "SERV" if tipo_detectado in ["SERVICIO", "MANO_OBRA"] else "PZA"
    normalizada = normalizar_texto_sugerencia(unidad)
    return MAPA_UNIDADES_SITE_SURVEY.get(
        normalizada, str(unidad or predeterminada).strip().upper()
    )


def detectar_cantidad_unidad_texto(linea, tipo_detectado="MATERIAL"):
    """Identifica cantidades explícitas sin interpretar números de modelos como stock.

    El texto original permanece disponible en ``texto_original`` para auditar
    propuestas y no alterar retrospectivamente las partidas incorporadas.
    """
    linea_limpia = limpiar_linea_site_survey(linea)
    cantidad = Decimal("1.00")
    unidad = normalizar_unidad_site_survey("", tipo_detectado)
    texto = linea_limpia
    requiere_confirmacion = False

    unidades = (
        r"piezas|pieza|pzas|pza|unidades|unidad|metros|metro|mts|ml|mt|m|"
        r"bobinas|bobina|cajas|caja|kits|kit|lotes|lote|servicios|servicio|serv"
    )
    numero = r"\d+(?:[\.,]\d+)?"

    # Solo se omiten introducciones operativas reconocibles. No se buscan
    # números arbitrarios a mitad del texto (CAT6, 4K, 48V, DS-2CD, etc.).
    linea_para_extraer = re.sub(
        r"^(?:(?:se\s+)?(?:requieren?|necesitan?|solicitan?)|"
        r"(?:se\s+deben\s+)?(?:instalar|colocar|comprar|adquirir|suministrar))\s+"
        r"(?=\d+)",
        "",
        linea_limpia,
        count=1,
        flags=re.IGNORECASE,
    )

    prefijo = re.match(
        rf"^(?P<cantidad>{numero})\s*(?P<unidad>{unidades})\b"
        r"[\s\-:)]*(?:de\s+)?(?P<texto>.+)$",
        linea_para_extraer,
        flags=re.IGNORECASE,
    )
    sufijo = re.match(
        rf"^(?P<texto>.+?)\s*(?::|\s[-–—]\s)\s*"
        rf"(?P<cantidad>{numero})\s*(?P<unidad>{unidades})\b\s*$",
        linea_limpia,
        flags=re.IGNORECASE,
    )

    # Expresiones del tipo "Instalar 3 cámaras IP" indican piezas por el
    # sustantivo contable, aunque no se escriba explícitamente "piezas".
    contables = (
        r"c[aá]maras?|conectores?|sensores?|routers?|switches?|antenas?|"
        r"gabinetes?|monitores?|grabadores?|bater[ií]as?|licencias?|"
        r"discos?|impresoras?|servidores?|computadoras?|equipos?"
    )
    contable = None
    if not prefijo and not sufijo:
        contable = re.match(
            rf"^(?P<cantidad>{numero})\s+(?P<texto>(?:{contables})\b.*)$",
            linea_para_extraer,
            flags=re.IGNORECASE,
        )

    match = prefijo or sufijo or contable
    if match:
        try:
            cantidad_detectada = Decimal(match.group("cantidad").replace(",", "."))
        except (InvalidOperation, ValueError):
            cantidad_detectada = Decimal("0")
        if cantidad_detectada.is_finite() and cantidad_detectada > 0:
            cantidad = cantidad_detectada
            texto = match.group("texto").strip()
            if not contable:
                unidad = normalizar_unidad_site_survey(match.group("unidad"), tipo_detectado)
        else:
            requiere_confirmacion = True
    elif (
        re.match(rf"^{numero}\s+\S+", linea_para_extraer)
        or re.search(rf"(?:\:|\s[-–—]\s)\s*{numero}\s*$", linea_limpia)
    ):
        # Sin unidad ni sustantivo contable fiable: confirmar, no inventar.
        requiere_confirmacion = True

    return {
        "cantidad": cantidad,
        "unidad": unidad,
        "texto": texto,
        "requiere_confirmacion": requiere_confirmacion,
        "origen_cantidad": "TEXTO",
    }


def extraer_lineas_de_texto_site_survey(texto, tipo_detectado):
    lineas_detectadas = []

    if not texto:
        return lineas_detectadas

    texto = str(texto)

    posibles_lineas = []

    for bloque in texto.splitlines():
        bloque = bloque.strip()

        if not bloque:
            continue

        if ";" in bloque:
            posibles_lineas.extend(bloque.split(";"))
        elif " | " in bloque:
            posibles_lineas.extend(bloque.split(" | "))
        else:
            posibles_lineas.append(bloque)

    for linea in posibles_lineas:
        linea = limpiar_linea_site_survey(linea)

        if es_linea_ignorable_site_survey(linea):
            continue

        datos = detectar_cantidad_unidad_texto(linea, tipo_detectado=tipo_detectado)

        if es_linea_ignorable_site_survey(datos["texto"]):
            continue

        lineas_detectadas.append(
            {
                "texto_original": linea,
                "texto": datos["texto"],
                "cantidad": datos["cantidad"],
                "unidad": datos["unidad"],
                "tipo_detectado": tipo_detectado,
                "origen": "Site Survey",
                "requiere_confirmacion": datos["requiere_confirmacion"],
                "origen_cantidad": datos["origen_cantidad"],
            }
        )

    return lineas_detectadas


def extraer_textos_desde_json_site_survey(valor):
    textos = []

    if not valor:
        return textos

    if isinstance(valor, str):
        if valor.strip():
            textos.append(valor.strip())
        return textos

    if isinstance(valor, list):
        for item in valor:
            textos.extend(extraer_textos_desde_json_site_survey(item))
        return textos

    if isinstance(valor, dict):
        campos_preferidos = [
            "nombre",
            "concepto",
            "descripcion",
            "detalle",
            "material",
            "servicio",
            "texto",
            "item",
        ]

        encontro_campo = False

        for campo in campos_preferidos:
            dato = valor.get(campo)

            if dato:
                textos.extend(extraer_textos_desde_json_site_survey(dato))
                encontro_campo = True

        if not encontro_campo:
            for dato in valor.values():
                textos.extend(extraer_textos_desde_json_site_survey(dato))

        return textos

    return textos


def extraer_propuestas_estructuradas_site_survey(valor, tipo_detectado="MATERIAL"):
    """Extrae partidas sin perder cantidad/unidad estructuradas del origen."""
    resultado = []
    if not valor:
        return resultado
    if isinstance(valor, list):
        for item in valor:
            resultado.extend(extraer_propuestas_estructuradas_site_survey(item, tipo_detectado))
        return resultado
    if isinstance(valor, str):
        return extraer_lineas_de_texto_site_survey(valor, tipo_detectado)
    if not isinstance(valor, dict):
        return resultado

    encontro_contenedor = False
    for campo, tipo in (("materiales", "MATERIAL"), ("servicios", "SERVICIO")):
        if valor.get(campo):
            encontro_contenedor = True
            resultado.extend(extraer_propuestas_estructuradas_site_survey(valor[campo], tipo))
    if encontro_contenedor:
        return resultado

    texto = next(
        (
            valor.get(campo)
            for campo in (
                "nombre", "concepto", "descripcion", "detalle",
                "material", "servicio", "texto", "item",
            )
            if valor.get(campo)
        ),
        None,
    )
    if texto:
        datos = detectar_cantidad_unidad_texto(texto, tipo_detectado)
        cantidad_raw = valor.get("cantidad", valor.get("qty"))
        unidad_raw = valor.get(
            "unidad", valor.get("unidad_medida", valor.get("presentacion"))
        )
        cantidad = datos["cantidad"]
        unidad = datos["unidad"]
        requiere_confirmacion = datos["requiere_confirmacion"]
        origen_cantidad = datos["origen_cantidad"]
        if cantidad_raw not in (None, ""):
            try:
                cantidad = Decimal(str(cantidad_raw).replace(",", "."))
                if cantidad <= 0:
                    raise InvalidOperation
                origen_cantidad = "ESTRUCTURADO"
            except (InvalidOperation, TypeError, ValueError):
                cantidad = Decimal("1.00")
                requiere_confirmacion = True
        if unidad_raw:
            unidad = normalizar_unidad_site_survey(unidad_raw, tipo_detectado)
            origen_cantidad = "ESTRUCTURADO"
        elif cantidad_raw not in (None, "") and cantidad != Decimal("1.00"):
            requiere_confirmacion = True
        resultado.append(
            {
                "texto_original": str(texto).strip(),
                "texto": datos["texto"],
                "cantidad": cantidad,
                "unidad": unidad,
                "tipo_detectado": tipo_detectado,
                "origen": "Site Survey (estructurado)",
                "requiere_confirmacion": requiere_confirmacion,
                "origen_cantidad": origen_cantidad,
            }
        )
        return resultado

    for item in valor.values():
        resultado.extend(extraer_propuestas_estructuradas_site_survey(item, tipo_detectado))
    return resultado


def calcular_score_producto_sugerencia(texto_sugerencia, producto):
    texto_normalizado = normalizar_texto_sugerencia(texto_sugerencia)

    texto_producto = " ".join(
        [
            str(producto.codigo_interno or ""),
            str(producto.nombre or ""),
            str(producto.descripcion_cotizacion or ""),
            str(producto.descripcion_interna or ""),
            str(producto.marca or ""),
            str(producto.modelo or ""),
        ]
    )

    texto_producto_normalizado = normalizar_texto_sugerencia(texto_producto)

    tokens_sugerencia = obtener_tokens_sugerencia(texto_normalizado)
    tokens_producto = obtener_tokens_sugerencia(texto_producto_normalizado)

    if not tokens_sugerencia or not tokens_producto:
        return 0

    tokens_comunes = tokens_sugerencia.intersection(tokens_producto)

    score_tokens_sugerencia = (len(tokens_comunes) / len(tokens_sugerencia)) * 60

    score_tokens_producto = (len(tokens_comunes) / len(tokens_producto)) * 20

    score_similitud = (
        SequenceMatcher(
            None,
            texto_normalizado,
            normalizar_texto_sugerencia(producto.nombre),
        ).ratio()
        * 20
    )

    bonus = 0

    nombre_producto = normalizar_texto_sugerencia(producto.nombre)

    if nombre_producto and nombre_producto in texto_normalizado:
        bonus += 15

    if (
        producto.marca
        and normalizar_texto_sugerencia(producto.marca) in texto_normalizado
    ):
        bonus += 8

    if (
        producto.modelo
        and normalizar_texto_sugerencia(producto.modelo) in texto_normalizado
    ):
        bonus += 8

    score = score_tokens_sugerencia + score_tokens_producto + score_similitud + bonus

    return round(min(score, 100), 2)


def buscar_coincidencias_producto_cotizable(texto, tipo_detectado):
    productos = ProductoCotizable.objects.filter(activo=True)

    if tipo_detectado in ["SERVICIO", "MANO_OBRA"]:
        productos = productos.filter(
            tipo__in=[
                ProductoCotizable.TipoConcepto.SERVICIO,
                ProductoCotizable.TipoConcepto.MANO_OBRA,
            ]
        )
    else:
        productos = productos.exclude(
            tipo__in=[
                ProductoCotizable.TipoConcepto.SERVICIO,
                ProductoCotizable.TipoConcepto.MANO_OBRA,
            ]
        )

    tokens = list(obtener_tokens_sugerencia(texto))[:6]

    if tokens:
        filtro = Q()

        for token in tokens:
            filtro |= (
                Q(codigo_interno__icontains=token)
                | Q(nombre__icontains=token)
                | Q(descripcion_cotizacion__icontains=token)
                | Q(descripcion_interna__icontains=token)
                | Q(marca__icontains=token)
                | Q(modelo__icontains=token)
            )

        productos = productos.filter(filtro)

    coincidencias = []

    for producto in productos[:200]:
        score = calcular_score_producto_sugerencia(texto, producto)

        if score >= 18:
            coincidencias.append(
                {
                    "producto": producto,
                    "score": score,
                    "score_entero": int(score),
                    "relacion_almacen": bool(
                        getattr(producto, "producto_almacen_relacionado_id", None)
                    ),
                }
            )

    coincidencias.sort(key=lambda item: item["score"], reverse=True)

    return coincidencias[:5]


def construir_sugerencias_desde_site_survey(site_survey):
    sugerencias = []

    sugerencias.extend(
        extraer_lineas_de_texto_site_survey(
            site_survey.materiales_sugeridos,
            "MATERIAL",
        )
    )

    sugerencias.extend(
        extraer_lineas_de_texto_site_survey(
            site_survey.servicios_propuestos,
            "SERVICIO",
        )
    )

    sugerencias.extend(
        extraer_propuestas_estructuradas_site_survey(site_survey.propuestas_json)
    )

    sugerencias_limpias = []
    vistos = set()

    for sugerencia in sugerencias:
        llave = normalizar_texto_sugerencia(
            " ".join(
                [
                    str(sugerencia["tipo_detectado"]),
                    str(sugerencia["texto"]),
                    str(sugerencia.get("cantidad") or ""),
                    str(sugerencia.get("unidad") or ""),
                ]
            )
        )

        if llave in vistos:
            continue

        vistos.add(llave)

        sugerencia["coincidencias"] = buscar_coincidencias_producto_cotizable(
            sugerencia["texto"],
            sugerencia["tipo_detectado"],
        )
        for coincidencia in sugerencia["coincidencias"]:
            unidad_producto = normalizar_unidad_site_survey(
                coincidencia["producto"].unidad_cotizacion,
                sugerencia["tipo_detectado"],
            )
            coincidencia["unidad_compatible"] = unidad_producto == normalizar_unidad_site_survey(
                sugerencia["unidad"], sugerencia["tipo_detectado"]
            )

        sugerencias_limpias.append(sugerencia)

    return sugerencias_limpias


def mapear_tipo_detalle_desde_sugerencia(tipo_detectado, producto=None):
    valores_validos = {
        valor for valor, etiqueta in CotizacionDetalle.TipoConcepto.choices
    }

    if producto and producto.tipo in valores_validos:
        return producto.tipo

    if tipo_detectado in valores_validos:
        return tipo_detectado

    if tipo_detectado == "SERVICIO":
        return CotizacionDetalle.TipoConcepto.SERVICIO

    return CotizacionDetalle.TipoConcepto.MATERIAL


def obtener_siguiente_partida_cotizacion(cotizacion):
    ultima_partida = (
        cotizacion.detalles.filter(activo=True).aggregate(Max("partida"))[
            "partida__max"
        ]
        or 0
    )

    return ultima_partida + 1


@login_required
@permiso_modulo_required("VENTAS", "ver")
@require_GET
def site_surveys_asignacion_index(request):
    """Bandeja privada de preparación: se asigna al crear el expediente.

    No es una bandeja de edición de cotizaciones ni otorga jefatura.
    """
    if not puede_gestionar_site_surveys(request.user):
        raise PermissionDenied("Se requiere el permiso específico de gestión de Site Surveys.")

    q = request.GET.get("q", "").strip()[:150]
    etapa = request.GET.get("etapa", "").strip()
    queryset = (
        SiteSurveyEntrada.objects.filter(activo=True)
        .exclude(estado=SiteSurveyEntrada.Estado.DESCARTADO)
        .select_related("expediente__cotizador_responsable", "cotizador_asignado")
        .order_by("-recibido_en", "-pk")
    )
    resumen = {
        "recibidos": queryset.count(),
        "pendientes_revision": queryset.filter(fecha_revision__isnull=True, expediente__isnull=True).count(),
        "por_preparar": queryset.filter(fecha_revision__isnull=False, expediente__isnull=True).count(),
        "con_expediente": queryset.filter(expediente__isnull=False).count(),
    }
    if q:
        queryset = queryset.filter(
            Q(folio_externo__icontains=q)
            | Q(cliente_nombre__icontains=q)
            | Q(titulo_proyecto__icontains=q)
            | Q(cliente_direccion__icontains=q)
            | Q(expediente__folio__icontains=q)
        )
    if etapa == "PENDIENTE_REVISION":
        queryset = queryset.filter(fecha_revision__isnull=True, expediente__isnull=True)
    elif etapa == "PREPARACION":
        queryset = queryset.filter(fecha_revision__isnull=False, expediente__isnull=True)
    elif etapa == "ASIGNADO":
        queryset = queryset.filter(expediente__isnull=False)
    pagina = Paginator(queryset, 25).get_page(request.GET.get("page"))
    return render(request, "ventas/site_surveys/asignacion.html", {
        "site_surveys": pagina,
        "resumen": resumen,
        "q": q,
        "etapa": etapa,
        "cotizadores": obtener_cotizadores_ventas(),
    })


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def site_survey_reasignar_expediente(request, pk):
    """Reasignación acotada de un expediente originado por Site Survey."""
    if not puede_gestionar_site_surveys(request.user):
        raise PermissionDenied("Se requiere autorización específica de asignación comercial.")

    survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_for_update().filter(activo=True), pk=pk
    )
    if survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        messages.error(request, "Un Site Survey descartado no admite reasignación.")
        return redirect("ventas:site_surveys_asignacion_index")
    if not survey.expediente_id:
        messages.error(request, "Primero debes crear el expediente del Site Survey.")
        return redirect("ventas:site_surveys_asignacion_index")
    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_for_update(), pk=survey.expediente_id, activo=True
    )
    if expediente.estado in {
        ExpedienteServicio.EstadoExpediente.CERRADO,
        ExpedienteServicio.EstadoExpediente.CANCELADO,
    }:
        messages.error(request, "El expediente está cerrado o cancelado; no admite reasignación ordinaria.")
        return redirect("ventas:site_surveys_asignacion_index")
    cotizador_id = str(request.POST.get("cotizador", "")).strip()
    cotizador = (
        obtener_cotizadores_ventas().filter(pk=int(cotizador_id)).first()
        if len(cotizador_id) <= 18 and cotizador_id.isascii() and cotizador_id.isdigit()
        else None
    )
    if not cotizador:
        messages.error(request, "Selecciona un cotizador activo de Ventas.")
        return redirect("ventas:site_surveys_asignacion_index")
    anterior = expediente.cotizador_responsable_id
    if anterior == cotizador.pk:
        messages.info(request, "El expediente ya está asignado a este cotizador.")
        return redirect("ventas:site_surveys_asignacion_index")

    comentario = str(request.POST.get("comentario", "")).strip()
    if len(comentario) > 500:
        messages.error(request, "El comentario supera los 500 caracteres.")
        return redirect("ventas:site_surveys_asignacion_index")
    expediente.cotizador_responsable = cotizador
    expediente.save(update_fields=["cotizador_responsable", "actualizado_en"])
    survey.cotizador_asignado = cotizador
    survey.asignado_por = request.user
    survey.asignado_en = timezone.now()
    survey.comentario_asignacion = comentario
    survey.save(update_fields=["cotizador_asignado", "asignado_por", "asignado_en", "comentario_asignacion", "actualizado_en"])
    registrar_evento_ventas(
        accion="EXPEDIENTE_COTIZADOR_REASIGNADO",
        descripcion=f"Se reasignó el expediente {expediente.folio} a otro cotizador.",
        actor=request.user,
        expediente=expediente,
        entidad_tipo="ventas.ExpedienteServicio",
        entidad_id=expediente.pk,
        entidad_etiqueta=expediente.folio,
        antes={"atributos": {"cotizador_id": anterior}},
        despues={"atributos": {"cotizador_id": cotizador.pk}},
        referencias={"site_survey_id": survey.pk, "cotizador_anterior_id": anterior,
                     "cotizador_nuevo_id": cotizador.pk},
        metadatos={"causa": "REASIGNACION_SITE_SURVEY", "comentario": comentario},
    )
    messages.success(request, f"Expediente {expediente.folio} reasignado correctamente.")
    return redirect("ventas:site_surveys_asignacion_index")


@login_required
@permiso_modulo_required("VENTAS", "ver")
def site_surveys_index(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    cotizador_id = request.GET.get("cotizador", "").strip()
    fecha = request.GET.get("fecha", "").strip()
    coordinacion = puede_gestionar_site_surveys(request.user)

    base_queryset = (
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
            "revisado_por",
            "cotizador_asignado",
            "asignado_por",
        )
        .filter(
            activo=True,
        )
        .order_by("-recibido_en")
    )

    if not coordinacion:
        base_queryset = base_queryset.filter(
            Q(cotizador_asignado=request.user)
            | Q(expediente__cotizador_responsable=request.user)
            | Q(expediente__cotizaciones__creada_por=request.user)
        ).distinct()

    kpis = base_queryset.aggregate(
        recibidos=Count("pk", distinct=True),
        sin_asignar=Count(
            "pk",
            filter=(
                Q(cotizador_asignado__isnull=True, cotizacion__isnull=True)
                & ~Q(estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA)
            ),
            distinct=True,
        ),
        en_cotizacion=Count(
            "pk",
            filter=Q(cotizacion__isnull=False) | Q(estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA),
            distinct=True,
        ),
    )
    kpis["asignados"] = base_queryset.filter(
        cotizador_asignado__isnull=False,
        cotizacion__isnull=True,
    ).exclude(estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA).distinct().count()
    site_surveys = base_queryset

    if q:
        site_surveys = site_surveys.filter(
            Q(folio_externo__icontains=q)
            | Q(titulo_proyecto__icontains=q)
            | Q(cliente_nombre__icontains=q)
            | Q(cliente_contacto__icontains=q)
            | Q(cliente_telefono__icontains=q)
            | Q(cliente_direccion__icontains=q)
        )

    if estado == "SIN_ASIGNAR":
        site_surveys = site_surveys.filter(
            cotizador_asignado__isnull=True,
            cotizacion__isnull=True,
        ).exclude(estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA)
    elif estado == "ASIGNADO":
        site_surveys = site_surveys.filter(
            cotizador_asignado__isnull=False, cotizacion__isnull=True,
        ).exclude(estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA)
    elif estado == "EN_COTIZACION":
        site_surveys = site_surveys.filter(
            Q(cotizacion__isnull=False) | Q(estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA)
        )

    if cotizador_id.isdigit():
        site_surveys = site_surveys.filter(cotizador_asignado_id=int(cotizador_id))
    fecha_valida = parse_date(fecha) if fecha else None
    if fecha_valida:
        site_surveys = site_surveys.filter(recibido_en__date=fecha_valida)

    pagina = Paginator(site_surveys.distinct(), 25).get_page(request.GET.get("page"))
    for site_survey in pagina:
        site_survey.siguiente_accion = obtener_siguiente_accion_site_survey(site_survey)
        if site_survey.cotizacion_id or site_survey.estado == SiteSurveyEntrada.Estado.COTIZACION_GENERADA:
            site_survey.estado_asignacion = "EN_COTIZACION"
        elif site_survey.cotizador_asignado_id:
            site_survey.estado_asignacion = "ASIGNADO"
        else:
            site_survey.estado_asignacion = "SIN_ASIGNAR"

    context = {
        "site_surveys": pagina,
        "q": q,
        "estado": estado,
        "cotizador_id": cotizador_id,
        "fecha": fecha,
        "estados_asignacion": (
            ("SIN_ASIGNAR", "Sin asignar"),
            ("ASIGNADO", "Asignado"),
            ("EN_COTIZACION", "En cotización"),
        ),
        "cotizadores": obtener_cotizadores_ventas(),
        "es_coordinacion_ventas": coordinacion,
        "kpis": kpis,
        "site_survey_import_max_bytes": limites_site_survey().max_bytes,
        "site_survey_import_form": SiteSurveyJSONImportForm(
            usuario_actual=request.user,
            initial={"expediente": request.GET.get("expediente", "")},
        ),
        "site_survey_asignacion_form": SiteSurveyAsignacionForm(),
        "abrir_importacion_site_survey": request.GET.get("importar") == "1",
    }

    return render(request, "ventas/site_surveys/index.html", context)


@login_required
@require_POST
def site_survey_asignar_cotizador(request, pk):
    if (
        not usuario_tiene_permiso(request.user, "VENTAS", "ver")
        or not puede_gestionar_site_surveys(request.user)
    ):
        return JsonResponse(
            {"ok": False, "message": "Solo la coordinación de Ventas puede asignar Site Surveys."},
            status=403,
        )
    form = SiteSurveyAsignacionForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {
                "ok": False,
                "message": "Revisa los datos de la asignación.",
                "errors": {
                    campo: [str(error) for error in errores]
                    for campo, errores in form.errors.items()
                },
            },
            status=400,
        )
    try:
        resultado = asignar_cotizador_site_survey(
            site_survey_id=pk,
            cotizador_id=form.cleaned_data["cotizador"].pk,
            actor=request.user,
            comentario=form.cleaned_data["comentario"],
        )
    except (ValidationError, PermissionDenied) as exc:
        mensajes = exc.messages if isinstance(exc, ValidationError) else [str(exc)]
        return JsonResponse({"ok": False, "message": "; ".join(mensajes)}, status=409)
    return JsonResponse({
        "ok": True,
        "changed": resultado.cambiado,
        "message": (
            "Cotizador asignado correctamente."
            if resultado.cambiado else "El Site Survey ya estaba asignado a ese cotizador."
        ),
    })


@login_required
@permiso_modulo_required("VENTAS", "ver")
def site_survey_detail(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
            "revisado_por",
            "cotizador_asignado",
            "asignado_por",
        ).prefetch_related(
            "instaladores_asignados__trabajador",
            "instaladores_asignados__persona_operativa",
        ),
        pk=pk,
        activo=True,
    )

    if not puede_gestionar_site_surveys(request.user):
        expediente = site_survey.expediente
        if (
            site_survey.cotizador_asignado_id != request.user.pk
            and (not expediente or not puede_ver_expediente_cotizador(request.user, expediente))
        ):
            raise PermissionDenied("El Site Survey no pertenece a tus trabajos.")

    siguiente_accion = obtener_siguiente_accion_site_survey(site_survey)

    origen = request.GET.get("origen", "").strip()
    expediente_origen_id = request.GET.get("expediente_id", "").strip()
    if (
        origen != "expediente"
        or not expediente_origen_id.isdigit()
        or int(expediente_origen_id) != site_survey.expediente_id
    ):
        origen = ""
        expediente_origen_id = ""

    # El origen puede ser un objeto {"materiales": [...], "servicios": [...]}
    # o una lista de alternativas. Reusar el extractor de Cotizaciones evita
    # interpretar las claves de un diccionario como propuestas independientes.
    partidas_estructuradas = extraer_propuestas_estructuradas_site_survey(
        site_survey.propuestas_json
    )
    materiales_estructurados = [
        partida for partida in partidas_estructuradas
        if partida["tipo_detectado"] == "MATERIAL"
    ]
    servicios_estructurados = [
        partida for partida in partidas_estructuradas
        if partida["tipo_detectado"] == "SERVICIO"
    ]
    # Solo una lista de alternativas con contenedores explícitos constituye
    # propuestas agrupadas. Un objeto plano no representa dos alternativas.
    grupos_propuestas = []
    if isinstance(site_survey.propuestas_json, list):
        for indice, grupo in enumerate(site_survey.propuestas_json, start=1):
            if not isinstance(grupo, dict) or not any(
                isinstance(grupo.get(clave), (dict, list))
                for clave in ("materiales", "servicios")
            ):
                continue
            partidas_grupo = extraer_propuestas_estructuradas_site_survey(grupo)
            grupos_propuestas.append({
                "nombre": grupo.get("nombre") or grupo.get("titulo") or f"Alternativa {indice}",
                "materiales_count": sum(
                    partida["tipo_detectado"] == "MATERIAL"
                    for partida in partidas_grupo
                ),
                "servicios_count": sum(
                    partida["tipo_detectado"] == "SERVICIO"
                    for partida in partidas_grupo
                ),
            })

    context = {
        "site_survey": site_survey,
        "materiales_estructurados": materiales_estructurados,
        "servicios_estructurados": servicios_estructurados,
        "grupos_propuestas": grupos_propuestas,
        "solo_consulta_coordinacion": bool(
            puede_gestionar_site_surveys(request.user)
            and not es_jefatura_ventas(request.user)
            and site_survey.expediente_id is not None
            and not (
                site_survey.expediente
                and puede_ver_expediente_cotizador(request.user, site_survey.expediente)
            )
        ),
        "puede_ver_asignaciones": puede_gestionar_site_surveys(request.user),
        "siguiente_accion": siguiente_accion,
        "tecnicos_instaladores": personas_responsables_tecnicos_activas(),
        "origen": origen,
        "expediente_origen_id": expediente_origen_id,
    }

    return render(request, "ventas/site_surveys/detail.html", context)


@login_required
@permiso_cualquier_modulo_required(
    [("VENTAS", "ver"), ("PROYECTOS", "ver"), ("DIRECCION", "ver")],
    denegar_con_403=True,
)
@require_GET
def site_survey_consulta_transversal(request, pk):
    """Consulta técnica acotada al expediente, sin datos de contacto ni acciones."""
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related("expediente", "cotizacion").prefetch_related(
            "instaladores_asignados__trabajador",
            "instaladores_asignados__persona_operativa",
        ),
        pk=pk,
        activo=True,
    )
    expediente_id = request.GET.get("expediente_id", "").strip()
    if (
        not expediente_id.isdigit()
        or site_survey.expediente_id is None
        or int(expediente_id) != site_survey.expediente_id
    ):
        raise Http404("El Site Survey no corresponde al expediente consultado.")

    return render(
        request,
        "ventas/site_surveys/consulta_transversal.html",
        {"site_survey": site_survey},
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
def site_survey_vincular_instalador(request, pk, asignacion_pk):
    site_survey = get_object_or_404(SiteSurveyEntrada, pk=pk, activo=True)
    asignacion = get_object_or_404(
        SiteSurveyInstaladorAsignado,
        pk=asignacion_pk,
        site_survey=site_survey,
        activo=True,
    )
    if asignacion.esta_vinculado:
        messages.info(request, "La asignación ya estaba vinculada con RH.")
    else:
        persona_id = request.POST.get("persona_operativa_id")
        if persona_id:
            persona = get_object_or_404(PersonaOperativa, pk=persona_id)
            if not persona_puede_ser_responsable_tecnico(persona):
                raise PermissionDenied("La persona no tiene autorización técnica vigente.")
            asignacion.persona_operativa = persona
            asignacion.trabajador = persona.trabajador
        else:
            trabajador = get_object_or_404(
                responsables_tecnicos_servicio_activos(),
                pk=request.POST.get("trabajador_id"),
            )
            persona = getattr(trabajador, "identidad_operativa", None)
            asignacion.persona_operativa = persona
            asignacion.trabajador = trabajador
        asignacion.save(update_fields=["persona_operativa", "trabajador"])
        messages.success(
            request,
            f"“{asignacion.nombre_snapshot}” quedó vinculado con "
            f"{(persona or trabajador).nombre_completo}.",
        )
    return redirect(
        f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def site_survey_marcar_revisado(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_for_update(),
        pk=pk,
        activo=True,
    )

    if request.method != "POST":
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        messages.warning(
            request,
            "No se puede marcar como revisado un Site Survey descartado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.fecha_revision:
        messages.info(
            request, "El Site Survey ya fue revisado; su proceso no fue reiniciado."
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    estado_anterior = site_survey.estado
    site_survey.estado = SiteSurveyEntrada.Estado.DATOS_REVISADOS
    site_survey.revisado_por = request.user
    site_survey.fecha_revision = timezone.now()
    site_survey.save(
        update_fields=[
            "estado",
            "revisado_por",
            "fecha_revision",
            "actualizado_en",
        ]
    )
    registrar_evento_ventas(
        accion="SITE_SURVEY_REVISADO",
        descripcion=f"Se revisó el Site Survey {site_survey.folio_externo}.",
        actor=request.user,
        entidad_tipo="ventas.SiteSurveyEntrada", entidad_id=site_survey.pk,
        entidad_etiqueta=site_survey.folio_externo,
        documento_referencia=site_survey.folio_externo,
        expediente=site_survey.expediente,
        antes={"estado": {"codigo": estado_anterior}},
        despues={"estado": {"codigo": site_survey.estado}},
        referencias={"site_survey_id": site_survey.pk},
        metadatos={"sistema_origen": site_survey.sistema_origen, "folio_externo": site_survey.folio_externo},
        clave_deduplicacion=f"ventas:site-survey:{site_survey.pk}:revisado",
    )

    if site_survey.expediente_id:
        from .services.flujo_expediente import ESTADOS_LEVANTAMIENTO

        expediente = ExpedienteServicio.objects.select_for_update().get(
            pk=site_survey.expediente_id
        )
        expediente_anterior = estado_expediente(expediente)
        if expediente.estado not in ESTADOS_LEVANTAMIENTO:
            return redirect(
                f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
            )
        expediente.requiere_site_survey = False
        expediente.site_survey_externo_id = site_survey.folio_externo
        expediente.site_survey_estado = "Validado"
        expediente.estado = ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
        expediente.save(
            update_fields=[
                "requiere_site_survey",
                "site_survey_externo_id",
                "site_survey_estado",
                "estado",
                "actualizado_en",
            ]
        )
        if expediente_anterior != estado_expediente(expediente):
            registrar_evento_ventas(
                accion="EXPEDIENTE_ESTADO_CAMBIADO",
                descripcion="El expediente quedó listo para cotizar tras revisar el Site Survey.",
                actor=request.user, expediente=expediente,
                entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                entidad_etiqueta=expediente.folio,
                antes={"estado": expediente_anterior},
                despues={"estado": estado_expediente(expediente)},
                referencias={"site_survey_id": site_survey.pk},
                metadatos={"causa": "SITE_SURVEY_REVISADO"},
            )

    messages.success(
        request,
        "Site Survey marcado como revisado. Ahora puedes registrar o vincular el cliente.",
    )

    return redirect(
        f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "crear")
@transaction.atomic
def site_survey_registrar_cliente(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada,
        pk=pk,
        activo=True,
    )

    if request.method != "POST":
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        messages.warning(
            request,
            "No se puede registrar cliente desde un Site Survey descartado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.fecha_revision:
        messages.warning(
            request,
            "Primero debes marcar el Site Survey como revisado antes de registrar el cliente.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.cliente_vinculado_id:
        messages.info(
            request,
            "Este Site Survey ya tiene un cliente vinculado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    nombre_cliente = (site_survey.cliente_nombre or "").strip()
    direccion_cliente = (site_survey.cliente_direccion or "").strip()
    telefono_cliente = (site_survey.cliente_telefono or "").strip()
    contacto_cliente = (site_survey.cliente_contacto or "").strip()
    ciudad_cliente = (site_survey.ciudad or "").strip()

    if not nombre_cliente:
        messages.error(
            request,
            "El Site Survey no tiene nombre de cliente. Completa o corrige la información antes de continuar.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not direccion_cliente:
        messages.error(
            request,
            "El Site Survey no tiene dirección del cliente. Completa o corrige la información antes de continuar.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    cliente_existente = Cliente.objects.filter(
        nombre_comercial__iexact=nombre_cliente,
        activo=True,
    ).first()

    if cliente_existente:
        site_survey.cliente_vinculado = cliente_existente
        site_survey.estado = SiteSurveyEntrada.Estado.CLIENTE_VINCULADO
        site_survey.save(
            update_fields=[
                "cliente_vinculado",
                "estado",
                "actualizado_en",
            ]
        )

        messages.warning(
            request,
            f'Ya existía un cliente activo llamado "{cliente_existente.nombre_comercial}". '
            "El Site Survey fue vinculado a ese cliente para evitar duplicados.",
        )

        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    cliente = Cliente.objects.create(
        nombre_comercial=nombre_cliente,
        tipo_cliente=Cliente.TipoCliente.NUEVO,
        telefono=telefono_cliente or None,
        correo=None,
        observaciones=(
            f"Cliente registrado desde Site Survey {site_survey.folio_externo}.\n"
            f"Proyecto: {site_survey.titulo_proyecto}"
        ),
        activo=True,
    )

    if contacto_cliente:
        ContactoCliente.objects.create(
            cliente=cliente,
            nombre=contacto_cliente,
            puesto=None,
            telefono=telefono_cliente or None,
            correo=None,
            principal=True,
            activo=True,
        )

    DireccionCliente.objects.create(
        cliente=cliente,
        tipo=DireccionCliente.TipoDireccion.SERVICIO,
        nombre_referencia="Dirección de servicio",
        direccion=direccion_cliente,
        ciudad=ciudad_cliente or None,
        estado=None,
        codigo_postal=None,
        principal=True,
        activo=True,
    )

    site_survey.cliente_vinculado = cliente
    site_survey.estado = SiteSurveyEntrada.Estado.CLIENTE_VINCULADO
    site_survey.save(
        update_fields=[
            "cliente_vinculado",
            "estado",
            "actualizado_en",
        ]
    )

    messages.success(
        request,
        f'Cliente "{cliente.nombre_comercial}" registrado y vinculado correctamente al Site Survey.',
    )

    return redirect(
        f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def site_survey_vincular_cliente(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada,
        pk=pk,
        activo=True,
    )

    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        messages.warning(
            request,
            "No se puede vincular cliente a un Site Survey descartado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.fecha_revision:
        messages.warning(
            request,
            "Primero debes marcar el Site Survey como revisado antes de vincular un cliente.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.cliente_vinculado_id:
        messages.info(
            request,
            "Este Site Survey ya tiene un cliente vinculado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if request.method == "POST":
        cliente_id = request.POST.get("cliente_id")

        cliente = get_object_or_404(
            Cliente,
            pk=cliente_id,
            activo=True,
        )

        site_survey.cliente_vinculado = cliente
        site_survey.estado = SiteSurveyEntrada.Estado.CLIENTE_VINCULADO
        site_survey.save(
            update_fields=[
                "cliente_vinculado",
                "estado",
                "actualizado_en",
            ]
        )

        messages.success(
            request,
            f'Site Survey vinculado correctamente al cliente "{cliente.nombre_comercial}".',
        )

        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    q = request.GET.get("q", "").strip()

    if not q:
        q = site_survey.cliente_nombre or ""

    clientes = Cliente.objects.prefetch_related(
        "contactos",
        "direcciones",
    ).filter(
        activo=True,
    )

    if q:
        terminos = q.split()

        for termino in terminos:
            clientes = clientes.filter(
                Q(nombre_comercial__icontains=termino)
                | Q(telefono__icontains=termino)
                | Q(correo__icontains=termino)
                | Q(contactos__nombre__icontains=termino)
                | Q(contactos__telefono__icontains=termino)
                | Q(contactos__correo__icontains=termino)
                | Q(direcciones__direccion__icontains=termino)
                | Q(direcciones__ciudad__icontains=termino)
            )

    clientes = clientes.distinct().order_by("nombre_comercial")[:30]

    context = {
        "site_survey": site_survey,
        "clientes": clientes,
        "q": q,
    }

    return render(
        request,
        "ventas/site_surveys/vincular_cliente.html",
        context,
    )


@login_required
@permiso_modulo_required("VENTAS", "crear")
@transaction.atomic
def site_survey_crear_expediente(request, pk):
    responsable_ventas = obtener_responsable_ventas_fijo()
    if not responsable_ventas:
        messages.error(
            request,
            "Debe existir exactamente una jefatura activa de Ventas antes de crear expedientes.",
        )
        return redirect(f"{reverse('ventas:site_survey_detail', args=[pk])}?embed=1")
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
        ),
        pk=pk,
        activo=True,
    )

    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        messages.warning(
            request,
            "No se puede crear expediente desde un Site Survey descartado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.fecha_revision:
        messages.warning(
            request,
            "Primero debes marcar el Site Survey como revisado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.cliente_vinculado_id:
        messages.warning(
            request,
            "Primero debes registrar o vincular un cliente antes de crear el expediente.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.expediente_id:
        messages.info(
            request,
            "Este Site Survey ya tiene un expediente vinculado.",
        )
        return redirect(
            f"{reverse('ventas:expediente_detail', args=[site_survey.expediente_id])}?embed=1"
        )

    cliente = site_survey.cliente_vinculado

    contacto_principal = cliente.contactos.filter(
        activo=True,
        principal=True,
    ).first()

    if not contacto_principal:
        contacto_principal = (
            cliente.contactos.filter(
                activo=True,
            )
            .order_by("nombre")
            .first()
        )

    direccion_principal = cliente.direcciones.filter(
        activo=True,
        principal=True,
    ).first()

    if not direccion_principal:
        direccion_principal = (
            cliente.direcciones.filter(
                activo=True,
            )
            .order_by("tipo", "nombre_referencia")
            .first()
        )

    initial = {
        "cliente": cliente,
        "contacto": contacto_principal,
        "direccion_servicio": direccion_principal,
        "telefono_contacto": (
            contacto_principal.telefono
            if contacto_principal and contacto_principal.telefono
            else site_survey.cliente_telefono
        ),
        "correo_contacto": (
            contacto_principal.correo
            if contacto_principal and contacto_principal.correo
            else ""
        ),
        "origen_solicitud": ExpedienteServicio.OrigenSolicitud.VISITA_GDS_CLIENTE,
        "descripcion_solicitud": construir_descripcion_expediente_desde_site_survey(
            site_survey
        ),
        "site_survey_externo_id": site_survey.folio_externo,
        "activo": True,
    }

    if request.method == "POST":
        form = ExpedienteServicioForm(
            request.POST,
            request.FILES,
            usuario_actual=request.user,
            site_survey=site_survey,
        )

        if form.is_valid():
            expediente = form.save(commit=False)

            if expediente.cliente_id != site_survey.cliente_vinculado_id:
                form.add_error(
                    "cliente",
                    "El expediente debe crearse con el cliente vinculado al Site Survey.",
                )
            else:
                expediente.creado_por = request.user
                expediente.responsable_ventas = responsable_ventas
                expediente.estado = (
                    ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
                )
                expediente.requiere_site_survey = False
                expediente.site_survey_externo_id = site_survey.folio_externo
                expediente.site_survey_estado = "Validado"
                expediente.save()

                site_survey.expediente = expediente
                site_survey.estado = SiteSurveyEntrada.Estado.EXPEDIENTE_CREADO
                site_survey.save(
                    update_fields=[
                        "expediente",
                        "estado",
                        "actualizado_en",
                    ]
                )
                registrar_evento_ventas(
                    accion="EXPEDIENTE_CREADO",
                    descripcion=f"Se creó {expediente.folio} desde un Site Survey.",
                    actor=request.user, expediente=expediente,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                    entidad_etiqueta=expediente.folio,
                    despues={"estado": estado_expediente(expediente)},
                    referencias={"cliente_id": expediente.cliente_id, "site_survey_id": site_survey.pk},
                    metadatos={"causa": "SITE_SURVEY"},
                    clave_deduplicacion=f"ventas:expediente:{expediente.pk}:site-survey:{site_survey.pk}",
                )

                messages.success(
                    request,
                    f'Expediente "{expediente.folio}" creado correctamente desde el Site Survey.',
                )

                return redirect(
                    f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
                )
    else:
        form = ExpedienteServicioForm(
            usuario_actual=request.user,
            site_survey=site_survey,
            initial=initial,
        )

    context = {
        "form": form,
        "titulo": "Nuevo expediente desde Site Survey",
        "modo": "crear",
        "site_survey": site_survey,
        "desde_site_survey": True,
        "responsable_ventas_fijo": responsable_ventas,
    }

    return render(request, "ventas/expedientes/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "crear")
@proteger_creacion_cotizacion
@transaction.atomic
def site_survey_crear_cotizacion(request, pk):
    from .services.flujo_expediente import (
        validar_expediente_para_cotizar,
        marcar_expediente_cotizado,
    )

    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
            "expediente__cliente",
        ),
        pk=pk,
        activo=True,
    )

    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        messages.warning(
            request,
            "No se puede crear cotización desde un Site Survey descartado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.fecha_revision:
        messages.warning(
            request,
            "Primero debes marcar el Site Survey como revisado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.cliente_vinculado_id:
        messages.warning(
            request,
            "Primero debes registrar o vincular un cliente.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if not site_survey.expediente_id:
        messages.warning(
            request,
            "Primero debes crear el expediente desde el Site Survey.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    if site_survey.cotizacion_id:
        messages.info(
            request,
            "Este Site Survey ya tiene una cotización vinculada.",
        )
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[site_survey.cotizacion_id])}?embed=1&origen=site_survey"
        )

    expediente = ExpedienteServicio.objects.select_for_update().get(
        pk=site_survey.expediente_id
    )
    try:
        validar_expediente_para_cotizar(expediente)
    except ValidationError as error:
        messages.warning(request, "; ".join(error.messages))
        return redirect(
            f"{reverse('ventas:expediente_update', args=[expediente.pk])}?embed=1"
        )
    cliente = expediente.cliente

    sugerencias_asunto = generar_sugerencias_asunto_site_survey(site_survey)

    condicion_pago = Cotizacion.CondicionPago.ANTICIPO_70
    tipo_formato = Cotizacion.TipoFormato.PUBLICO_GENERAL

    if cliente.es_gobierno:
        condicion_pago = Cotizacion.CondicionPago.CREDITO_30_DIAS
        tipo_formato = Cotizacion.TipoFormato.GOBIERNO
    elif cliente.es_frecuente:
        condicion_pago = Cotizacion.CondicionPago.CONTADO

    initial = {
        "tipo_formato": tipo_formato,
        "condicion_pago": condicion_pago,
        "fecha": timezone.localdate(),
        "porcentaje_ganancia": Decimal("35.00"),
        "vigencia_dias_habiles": 10,
        "tiempo_entrega": "Programado",
        "asunto": construir_asunto_cotizacion_desde_site_survey(site_survey),
        "observaciones_internas": construir_observaciones_cotizacion_desde_site_survey(
            site_survey
        ),
    }

    fuera_asignacion = expediente.cotizador_responsable_id != request.user.pk
    if request.method == "POST" and fuera_asignacion and request.POST.get("confirmar_fuera_asignacion") != "1":
        raise PermissionDenied("Debes confirmar la creación fuera de tu asignación.")

    if request.method == "POST":
        form = CotizacionForm(request.POST)

        if form.is_valid():
            expediente_anterior = estado_expediente(expediente)
            cotizacion = form.save(commit=False)
            cotizacion.expediente = expediente
            cotizacion.cliente = cliente
            cotizacion.creada_por = request.user
            cotizacion.estado = Cotizacion.EstadoCotizacion.BORRADOR
            cotizacion.estado_envio = Cotizacion.EstadoEnvio.PENDIENTE
            cotizacion.medio_envio = Cotizacion.MedioEnvio.SIN_MEDIO
            asignar_folio_cotizacion(cotizacion, usuario=request.user)

            marcar_expediente_cotizado(expediente)

            site_survey.cotizacion = cotizacion
            site_survey.estado = SiteSurveyEntrada.Estado.COTIZACION_GENERADA
            site_survey.save(
                update_fields=[
                    "cotizacion",
                    "estado",
                    "actualizado_en",
                ]
            )
            expediente.refresh_from_db(fields=["estado"])
            registrar_evento_ventas(
                accion="COTIZACION_CREADA",
                descripcion=f"Se creó {cotizacion.folio_presentacion} desde un Site Survey.",
                actor=request.user, cotizacion=cotizacion,
                entidad_tipo="ventas.Cotizacion", entidad_id=cotizacion.pk,
                entidad_etiqueta=cotizacion.folio_presentacion,
                despues={"estado": estado_cotizacion(cotizacion), "totales": totales_cotizacion(cotizacion)},
                referencias={"site_survey_id": site_survey.pk},
                metadatos={"causa": "SITE_SURVEY", "tipo_cotizacion": cotizacion.tipo_cotizacion, "numero_version": cotizacion.version,
                           "creacion_fuera_asignacion": fuera_asignacion,
                           "cotizador_responsable_id": expediente.cotizador_responsable_id},
                clave_deduplicacion=f"ventas:cotizacion:{cotizacion.pk}:site-survey:{site_survey.pk}",
            )
            if expediente_anterior != estado_expediente(expediente):
                registrar_evento_ventas(
                    accion="EXPEDIENTE_ESTADO_CAMBIADO",
                    descripcion="El expediente cambió de estado al crear su cotización desde Site Survey.",
                    actor=request.user, expediente=expediente,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                    entidad_etiqueta=expediente.folio,
                    antes={"estado": expediente_anterior},
                    despues={"estado": estado_expediente(expediente)},
                    referencias={"cotizacion_id": cotizacion.pk, "site_survey_id": site_survey.pk},
                    metadatos={"causa": "COTIZACION_SITE_SURVEY_CREADA"},
                )

            messages.success(
                request,
                f'Cotización "{cotizacion.folio_presentacion}" creada desde el Site Survey. Ahora puedes agregar o revisar partidas.',
            )

            return redirect(
                f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey"
            )
    else:
        form = CotizacionForm(initial=initial)

    context = {
        "form": form,
        "expediente": expediente,
        "site_survey": site_survey,
        "titulo": "Nueva cotización desde Site Survey",
        "desde_site_survey": True,
        "sugerencias_asunto": sugerencias_asunto,
        "fuera_asignacion": fuera_asignacion,
    }

    return render(request, "ventas/cotizaciones/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def site_survey_sugerencias_cotizacion(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
            "cotizacion__cliente",
            "cotizacion__expediente",
        ),
        pk=pk,
        activo=True,
    )

    if not site_survey.cotizacion_id:
        messages.warning(
            request,
            "Primero debes crear la cotización base desde el Site Survey.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    cotizacion = _validar_alcance_cotizacion_site_survey(request.user, site_survey.cotizacion)
    sugerencias = construir_sugerencias_desde_site_survey(site_survey)
    sugerencias = presentar_propuestas(
        site_survey=site_survey,
        cotizacion=cotizacion,
        sugerencias=sugerencias,
    )

    total_con_coincidencias = 0
    total_sin_coincidencias = 0
    total_agregadas = 0

    for sugerencia in sugerencias:
        if sugerencia["agregada"]:
            total_agregadas += 1

        if sugerencia["coincidencias"]:
            total_con_coincidencias += 1
        else:
            total_sin_coincidencias += 1

    puede_editar = cotizacion_puede_editar(cotizacion)

    context = {
        "site_survey": site_survey,
        "cotizacion": cotizacion,
        "sugerencias": sugerencias,
        "total_sugerencias": len(sugerencias),
        "total_con_coincidencias": total_con_coincidencias,
        "total_sin_coincidencias": total_sin_coincidencias,
        "total_agregadas": total_agregadas,
        "puede_editar": puede_editar,
    }

    return render(
        request,
        "ventas/site_surveys/sugerencias_cotizacion.html",
        context,
    )


def _sugerencia_con_cantidad_confirmada(sugerencia, cantidad_raw=None, unidad_raw=None):
    resultado = dict(sugerencia)
    resultado["clave_revision"] = sugerencia["clave"]
    if cantidad_raw not in (None, ""):
        try:
            cantidad = Decimal(str(cantidad_raw).replace(",", "."))
            if cantidad <= 0:
                raise InvalidOperation
            resultado["cantidad"] = cantidad
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError("La cantidad debe ser un número mayor que cero.")
    if unidad_raw not in (None, ""):
        unidad = str(unidad_raw).strip().upper()[:20]
        if not unidad:
            raise ValidationError("Selecciona una unidad válida.")
        resultado["unidad"] = unidad
    return resultado


def _incorporar_propuesta_site_survey(*, site_survey, cotizacion, sugerencia, producto_id, usuario):
    cotizacion = Cotizacion.objects.select_for_update().get(pk=cotizacion.pk)
    existentes = presentar_propuestas(
        site_survey=site_survey,
        cotizacion=cotizacion,
        sugerencias=[sugerencia],
    )
    if existentes[0]["agregada"]:
        return None, False

    producto = None
    if producto_id:
        producto = get_object_or_404(ProductoCotizable, pk=producto_id, activo=True)
    try:
        cantidad = Decimal(str(sugerencia.get("cantidad") or "1.00").replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        cantidad = Decimal("1.00")
    if cantidad <= 0:
        cantidad = Decimal("1.00")
    texto = str(sugerencia.get("texto") or "").strip()
    texto_original = str(sugerencia.get("texto_original") or texto).strip()
    unidad = str(sugerencia.get("unidad") or "PZA").strip() or "PZA"
    tipo_detectado = str(sugerencia.get("tipo_detectado") or "MATERIAL").strip()
    partida = obtener_siguiente_partida_cotizacion(cotizacion)
    tipo_detalle = mapear_tipo_detalle_desde_sugerencia(tipo_detectado, producto=producto)
    margen_detalle = (
        Decimal("0.00")
        if tipo_detalle in {
            CotizacionDetalle.TipoConcepto.SERVICIO,
            CotizacionDetalle.TipoConcepto.MANO_OBRA,
        }
        else cotizacion.porcentaje_ganancia
    )
    if producto:
        detalle = CotizacionDetalle.objects.create(
            cotizacion=cotizacion,
            producto_cotizable=producto,
            partida=partida,
            tipo=tipo_detalle,
            cantidad=cantidad,
            # No se convierte MTS a BOBINA/CAJA (ni a la inversa) sin una
            # equivalencia explícita. La unidad confirmada es la requerida.
            unidad=unidad,
            descripcion=producto.descripcion_cotizacion,
            porcentaje_ganancia=margen_detalle,
            descripcion_original_site_survey=texto_original,
            observaciones=f"Agregado desde sugerencia del Site Survey {site_survey.folio_externo}.",
        )
    else:
        detalle = CotizacionDetalle.objects.create(
            cotizacion=cotizacion,
            producto_cotizable=None,
            partida=partida,
            tipo=tipo_detalle,
            cantidad=cantidad,
            nombre_concepto=texto[:180],
            descripcion=texto,
            unidad=unidad,
            costo_unitario=Decimal("0.00"),
            porcentaje_ganancia=margen_detalle,
            descripcion_original_site_survey=texto_original,
            observaciones=(
                f"Partida manual creada desde sugerencia del Site Survey {site_survey.folio_externo}. "
                "Revisar costo, descripción y clave SAT antes de enviar a autorización."
            ),
        )
    revision = registrar_revision(
        site_survey=site_survey,
        cotizacion=cotizacion,
        sugerencia=sugerencia,
        estado=RevisionPropuestaSiteSurvey.Estado.INCORPORADA,
        usuario=usuario,
        detalle=detalle,
    )
    registrar_evento_ventas(
        accion="SITE_SURVEY_PROPUESTA_IMPORTADA",
        descripcion=f"Se incorporó una propuesta de {site_survey.folio_externo} a {cotizacion.folio_presentacion}.",
        actor=usuario, cotizacion=cotizacion,
        entidad_tipo="ventas.RevisionPropuestaSiteSurvey", entidad_id=revision.pk,
        entidad_etiqueta=f"{site_survey.folio_externo} · partida {detalle.partida}",
        despues={"atributos": {"cantidad": str(detalle.cantidad), "unidad": detalle.unidad, "tipo": detalle.tipo}},
        referencias={"site_survey_id": site_survey.pk, "detalle_id": detalle.pk},
        metadatos={"cantidad": str(detalle.cantidad), "unidad": detalle.unidad},
        clave_deduplicacion=(
            f"ventas:site-survey-propuesta:{revision.pk}:"
            f"partida:{detalle.pk}:importada"
        ),
    )
    return detalle, True


def _validar_alcance_cotizacion_site_survey(usuario, cotizacion):
    """El acceso al levantamiento no concede acceso a todas sus cotizaciones."""
    if cotizacion is None:
        raise Http404("No existe una cotización vinculada a este Site Survey.")
    if not cotizaciones_alcance(usuario, Cotizacion.objects.filter(
        pk=cotizacion.pk, activo=True
    )).exists():
        raise PermissionDenied("La cotización no pertenece a tu bandeja de trabajo.")
    return cotizacion


def _resolver_cotizacion_site_survey(site_survey, cotizacion_id=None, *, usuario):
    """Resuelve la cotización autorizada, incluso para un vínculo antiguo pendiente.

    La asociación pendiente solo se persiste ante un POST de usuario autorizado,
    dentro de una transacción, nunca por abrir el detalle (GET).
    """
    if not cotizacion_id:
        return _validar_alcance_cotizacion_site_survey(usuario, site_survey.cotizacion)
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("expediente"),
        pk=cotizacion_id,
        activo=True,
    )
    if cotizacion.pk == site_survey.cotizacion_id:
        return _validar_alcance_cotizacion_site_survey(usuario, cotizacion)
    original = site_survey.cotizacion
    misma_familia = bool(
        original
        and site_survey.expediente_id
        and cotizacion.expediente_id == site_survey.expediente_id
        and original.consecutivo is not None
        and cotizacion.consecutivo == original.consecutivo
    )
    if misma_familia:
        return _validar_alcance_cotizacion_site_survey(usuario, cotizacion)

    if site_survey.cotizacion_id is None:
        survey_valido = _site_survey_pendiente_de_vincular(cotizacion)
        if survey_valido and survey_valido.pk == site_survey.pk:
            _validar_alcance_cotizacion_site_survey(usuario, cotizacion)
            # Los POST consumidores están bajo transaction.atomic. El bloqueo
            # evita que un segundo POST reasigne silenciosamente el origen.
            survey_bloqueado = SiteSurveyEntrada.objects.select_for_update().get(
                pk=site_survey.pk
            )
            if survey_bloqueado.cotizacion_id is None:
                survey_bloqueado.cotizacion = cotizacion
                survey_bloqueado.estado = SiteSurveyEntrada.Estado.COTIZACION_GENERADA
                survey_bloqueado.save(
                    update_fields=["cotizacion", "estado", "actualizado_en"]
                )
                site_survey.cotizacion = cotizacion
                site_survey.estado = survey_bloqueado.estado
                return cotizacion
    raise Http404("La cotización no corresponde a este Site Survey.")

@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def site_survey_agregar_sugerencia_cotizacion(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related(
            "cotizacion",
            "cotizacion__cliente",
            "cotizacion__expediente",
        ),
        pk=pk,
        activo=True,
    )

    if request.method != "POST":
        if site_survey.cotizacion_id:
            return redirect(
                f"{reverse('ventas:cotizacion_detail', args=[site_survey.cotizacion_id])}?embed=1&origen=site_survey&abrir_sugerencias=1"
            )
        return redirect("ventas:site_survey_detail", pk=site_survey.pk)

    cotizacion = _resolver_cotizacion_site_survey(
        site_survey, request.POST.get("cotizacion_id"), usuario=request.user
    )

    if not cotizacion_puede_editar(cotizacion):
        messages.warning(
            request,
            "La cotización ya no se puede editar en su estado actual.",
        )
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )

    clave = request.POST.get("clave", "").strip()
    if clave:
        propuestas = presentar_propuestas(
            site_survey=site_survey,
            cotizacion=cotizacion,
            sugerencias=construir_sugerencias_desde_site_survey(site_survey),
        )
        sugerencia = next((item for item in propuestas if item["clave"] == clave), None)
        if not sugerencia or sugerencia["descartada"]:
            messages.warning(request, "La propuesta ya no está pendiente de revisión.")
        else:
            try:
                sugerencia = _sugerencia_con_cantidad_confirmada(
                    sugerencia,
                    request.POST.get("cantidad"),
                    request.POST.get("unidad"),
                )
                _, creada = _incorporar_propuesta_site_survey(
                    site_survey=site_survey,
                    cotizacion=cotizacion,
                    sugerencia=sugerencia,
                    producto_id=request.POST.get("producto_id", "").strip(),
                    usuario=request.user,
                )
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
                creada = False
            messages.success(
                request,
                "Propuesta incorporada a la cotización." if creada
                else "Esta propuesta ya había sido incorporada.",
            )
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )

    texto_original = request.POST.get("texto_original", "").strip()
    texto = request.POST.get("texto", "").strip()
    unidad = request.POST.get("unidad", "").strip().upper() or "PZA"
    tipo_detectado = request.POST.get("tipo_detectado", "").strip() or "MATERIAL"
    producto_id = request.POST.get("producto_id", "").strip()

    try:
        cantidad = Decimal(request.POST.get("cantidad", "1.00").replace(",", "."))
    except Exception:
        cantidad = Decimal("1.00")

    if cantidad <= 0:
        cantidad = Decimal("1.00")

    if not texto_original:
        texto_original = texto

    if not texto:
        messages.warning(
            request,
            "No se pudo identificar el texto de la sugerencia.",
        )
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )
    # Compatibilidad con formularios anteriores que aún no enviaban la clave.
    # El bloqueo conserva idempotencia ante doble clic o solicitudes repetidas.
    cotizacion = Cotizacion.objects.select_for_update().get(pk=cotizacion.pk)
    ya_existe = cotizacion.detalles.filter(
        activo=True,
        descripcion_original_site_survey=texto_original,
    ).exists()

    if ya_existe:
        messages.info(
            request,
            "Esta sugerencia ya fue agregada a la cotización.",
        )
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )

    producto = None

    if producto_id:
        producto = get_object_or_404(
            ProductoCotizable,
            pk=producto_id,
            activo=True,
        )

    partida = obtener_siguiente_partida_cotizacion(cotizacion)

    if producto:
        tipo_detalle = mapear_tipo_detalle_desde_sugerencia(
            tipo_detectado,
            producto=producto,
        )
        margen_detalle = (
            Decimal("0.00")
            if tipo_detalle in {
                CotizacionDetalle.TipoConcepto.SERVICIO,
                CotizacionDetalle.TipoConcepto.MANO_OBRA,
            }
            else cotizacion.porcentaje_ganancia
        )

        detalle = CotizacionDetalle(
            cotizacion=cotizacion,
            producto_cotizable=producto,
            partida=partida,
            tipo=tipo_detalle,
            cantidad=cantidad,
            unidad=producto.unidad_cotizacion or unidad,
            descripcion=producto.descripcion_cotizacion,
            porcentaje_ganancia=margen_detalle,
            descripcion_original_site_survey=texto_original,
            observaciones=(
                f"Agregado desde sugerencia del Site Survey {site_survey.folio_externo}."
            ),
        )

        detalle.save()

        messages.success(
            request,
            f'Producto "{producto.nombre}" agregado a la cotización.',
        )

    else:
        tipo_detalle = mapear_tipo_detalle_desde_sugerencia(
            tipo_detectado,
            producto=None,
        )
        margen_detalle = (
            Decimal("0.00")
            if tipo_detalle in {
                CotizacionDetalle.TipoConcepto.SERVICIO,
                CotizacionDetalle.TipoConcepto.MANO_OBRA,
            }
            else cotizacion.porcentaje_ganancia
        )

        detalle = CotizacionDetalle(
            cotizacion=cotizacion,
            producto_cotizable=None,
            partida=partida,
            tipo=tipo_detalle,
            cantidad=cantidad,
            nombre_concepto=texto[:180],
            descripcion=texto,
            unidad=unidad,
            costo_unitario=Decimal("0.00"),
            porcentaje_ganancia=margen_detalle,
            descripcion_original_site_survey=texto_original,
            observaciones=(
                f"Partida manual creada desde sugerencia del Site Survey {site_survey.folio_externo}. "
                "Revisar costo, descripción y clave SAT antes de enviar a Dirección."
            ),
        )

        detalle.save()

        messages.success(
            request,
            "Partida manual agregada a la cotización. Revisa costo y datos fiscales.",
        )

    return redirect(
        f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def site_survey_agregar_sugerencias_masivas(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_for_update().select_related("cotizacion"),
        pk=pk,
        activo=True,
    )
    cotizacion = _resolver_cotizacion_site_survey(
        site_survey, request.POST.get("cotizacion_id"), usuario=request.user
    )
    if not cotizacion or not cotizacion_puede_editar(cotizacion):
        messages.error(request, "La cotización no está disponible para incorporar propuestas.")
        return redirect("ventas:site_survey_detail", pk=site_survey.pk)
    propuestas = presentar_propuestas(
        site_survey=site_survey,
        cotizacion=cotizacion,
        sugerencias=construir_sugerencias_desde_site_survey(site_survey),
    )
    pendientes = {item["clave"]: item for item in propuestas if item["pendiente"]}
    agregar_todas = request.POST.get("accion") == "todas"
    claves = set(pendientes) if agregar_todas else set(request.POST.getlist("claves"))
    agregadas = 0
    requieren_confirmacion = 0
    for clave in sorted(claves):
        sugerencia = pendientes.get(clave)
        if not sugerencia:
            continue
        if agregar_todas and sugerencia.get("requiere_confirmacion"):
            requieren_confirmacion += 1
            continue
        producto_id = request.POST.get(f"producto_{clave}", "").strip()
        try:
            sugerencia = _sugerencia_con_cantidad_confirmada(
                sugerencia,
                request.POST.get(f"cantidad_{clave}"),
                request.POST.get(f"unidad_{clave}"),
            )
            _, creada = _incorporar_propuesta_site_survey(
                site_survey=site_survey,
                cotizacion=cotizacion,
                sugerencia=sugerencia,
                producto_id=producto_id,
                usuario=request.user,
            )
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
            continue
        agregadas += int(creada)
    messages.success(request, f"Se incorporaron {agregadas} propuesta(s) a la cotización.")
    if requieren_confirmacion:
        messages.warning(
            request,
            f"{requieren_confirmacion} propuesta(s) requieren confirmar cantidad y unidad antes de incorporarse.",
        )
    return redirect(
        f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def site_survey_completar_revision_propuestas(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_for_update().select_related("cotizacion"),
        pk=pk,
        activo=True,
    )
    cotizacion = _resolver_cotizacion_site_survey(
        site_survey, request.POST.get("cotizacion_id"), usuario=request.user
    )
    cotizacion = Cotizacion.objects.select_for_update().get(pk=cotizacion.pk)
    if not cotizacion or not cotizacion_puede_editar(cotizacion):
        messages.error(request, "La cotización no está disponible para completar esta revisión.")
        return redirect("ventas:site_survey_detail", pk=site_survey.pk)
    if request.POST.get("confirmar_descarte") != "1":
        messages.warning(request, "Confirma expresamente si deseas descartar las propuestas pendientes.")
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )
    propuestas = presentar_propuestas(
        site_survey=site_survey,
        cotizacion=cotizacion,
        sugerencias=construir_sugerencias_desde_site_survey(site_survey),
    )
    descartadas = 0
    for sugerencia in propuestas:
        if not sugerencia["pendiente"]:
            continue
        registrar_revision(
            site_survey=site_survey,
            cotizacion=cotizacion,
            sugerencia=sugerencia,
            estado=RevisionPropuestaSiteSurvey.Estado.DESCARTADA,
            usuario=request.user,
        )
        descartadas += 1
    messages.success(request, f"Revisión completada; {descartadas} propuesta(s) quedaron descartadas.")
    return redirect(
        f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey"
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def site_survey_recuperar_propuesta(request, pk, revision_pk):
    site_survey = get_object_or_404(SiteSurveyEntrada.objects.select_related("cotizacion"), pk=pk, activo=True)
    cotizacion = _resolver_cotizacion_site_survey(
        site_survey, request.POST.get("cotizacion_id"), usuario=request.user
    )
    revision = get_object_or_404(
        RevisionPropuestaSiteSurvey.objects.select_for_update(),
        pk=revision_pk,
        site_survey=site_survey,
        cotizacion=cotizacion,
        estado=RevisionPropuestaSiteSurvey.Estado.DESCARTADA,
    )
    if not cotizacion_puede_editar(cotizacion):
        messages.error(request, "La cotización ya no se puede editar.")
    else:
        recuperar_propuesta(revision=revision, usuario=request.user)
        messages.success(request, "Propuesta recuperada. Ya puedes incorporarla a la cotización.")
    return redirect(
        f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "ver")
def cliente_opciones_ajax(request):
    cliente_id = request.GET.get("cliente_id")

    if not cliente_id:
        return JsonResponse(
            {
                "ok": False,
                "message": "Cliente no especificado.",
                "contactos": [],
                "direcciones": [],
            }
        )

    cliente = get_object_or_404(
        Cliente.objects.prefetch_related("contactos", "direcciones"),
        pk=cliente_id,
        activo=True,
    )

    contactos = []

    for contacto in cliente.contactos.filter(activo=True).order_by(
        "-principal", "nombre"
    ):
        contactos.append(
            {
                "id": contacto.id,
                "nombre": contacto.nombre,
                "telefono": contacto.telefono or "",
                "correo": contacto.correo or "",
                "principal": contacto.principal,
                "label": contacto.nombre,
            }
        )

    direcciones = []

    for direccion in cliente.direcciones.filter(
        activo=True,
        tipo=DireccionCliente.TipoDireccion.SERVICIO,
    ).order_by(
        "-principal", "tipo"
    ):
        direcciones.append(
            {
                "id": direccion.id,
                "tipo": direccion.get_tipo_display(),
                "direccion": direccion.direccion,
                "ciudad": direccion.ciudad or "",
                "estado": direccion.estado or "",
                "principal": direccion.principal,
                "label": f"{direccion.get_tipo_display()} - {direccion.direccion[:80]}",
            }
        )

    return JsonResponse(
        {
            "ok": True,
            "cliente": {
                "id": cliente.id,
                "nombre": cliente.nombre_comercial,
                "telefono": cliente.telefono or "",
                "correo": cliente.correo or "",
            },
            "contactos": contactos,
            "direcciones": direcciones,
        }
    )


@login_required
@permiso_modulo_required("VENTAS", "editar")
@require_POST
@transaction.atomic
def cotizacion_detalle_guardar_catalogo(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related(
            "cotizacion",
            "producto_cotizable",
        ),
        pk=pk,
        activo=True,
    )

    cotizacion = detalle.cotizacion

    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request,
            "La cotización ya no se puede editar.",
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    # Ya pertenece al catálogo.
    if detalle.producto_cotizable_id:
        messages.info(
            request,
            "Esta partida ya está relacionada con el catálogo.",
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    # =====================================================
    # GUARDAR PRIMERO LOS VALORES ACTUALES DE LA FILA
    # =====================================================

    cantidad = limpiar_decimal_post(
        request.POST.get("cantidad"),
        detalle.cantidad,
    )

    costo_unitario = limpiar_decimal_post(
        request.POST.get("costo_unitario"),
        detalle.costo_unitario,
    )

    precio_unitario = limpiar_decimal_post(
        request.POST.get("precio_unitario"),
        detalle.precio_unitario,
    )

    porcentaje_ganancia = limpiar_decimal_post(
        request.POST.get("porcentaje_ganancia"),
        detalle.porcentaje_ganancia,
    )

    if cantidad is None or cantidad <= Decimal("0.00"):
        messages.error(
            request,
            "La cantidad debe ser mayor a cero.",
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    if costo_unitario is None or costo_unitario < Decimal("0.00"):
        messages.error(
            request,
            "El costo unitario no puede ser negativo.",
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    if porcentaje_ganancia is None or porcentaje_ganancia < Decimal("0.00"):
        messages.error(
            request,
            "El porcentaje de ganancia no puede ser negativo.",
        )

    if precio_unitario is None or precio_unitario < Decimal("0.00"):
        messages.error(
            request,
            "El precio unitario no puede ser negativo.",
        )
        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    nombre = request.POST.get(
        "nombre_concepto",
        "",
    ).strip()

    descripcion = request.POST.get(
        "descripcion",
        "",
    ).strip()

    if not nombre:
        nombre = detalle.nombre_concepto or detalle.descripcion[:180]

    if not descripcion:
        descripcion = detalle.descripcion

    if not nombre:
        messages.error(
            request,
            "El concepto necesita un nombre.",
        )

        return redirect(
            "ventas:cotizacion_detail",
            pk=cotizacion.pk,
        )

    detalle.nombre_concepto = nombre[:180]
    detalle.descripcion = descripcion

    detalle.cantidad = cantidad
    detalle.costo_unitario = costo_unitario
    detalle.precio_unitario = precio_unitario
    detalle.porcentaje_ganancia = (
        Decimal("0.00") if detalle.es_servicio else porcentaje_ganancia
    )

    detalle.clave_sat = request.POST.get(
        "clave_sat",
        detalle.clave_sat or "",
    ).strip()

    detalle.importe = Decimal("0.00")

    detalle.save()

    # =====================================================
    # CLAVE SAT
    # =====================================================

    clave_sat_obj = None

    if detalle.clave_sat:
        clave_sat_obj, _ = ClaveSAT.objects.update_or_create(
            clave=detalle.clave_sat,
            defaults={
                "descripcion": (f"Clave SAT {detalle.clave_sat}"),
                "activo": True,
            },
        )

    # =====================================================
    # UNIDAD SAT
    # =====================================================

    unidad_sat_obj = None

    if detalle.unidad_sat:
        unidad_sat_obj = UnidadSAT.objects.filter(
            clave__iexact=detalle.unidad_sat,
            activo=True,
        ).first()

    # =====================================================
    # VERIFICAR SI YA EXISTE EXACTAMENTE
    # =====================================================

    producto = ProductoCotizable.objects.filter(
        nombre__iexact=detalle.nombre_concepto,
        activo=True,
    ).first()

    producto_creado = False

    if not producto:
        tipo_catalogo = detalle.tipo

        if tipo_catalogo not in dict(ProductoCotizable.TipoConcepto.choices):
            tipo_catalogo = ProductoCotizable.TipoConcepto.OTRO

        producto = ProductoCotizable.objects.create(
            nombre=detalle.nombre_concepto,
            descripcion_cotizacion=detalle.descripcion,
            tipo=tipo_catalogo,
            unidad_cotizacion=detalle.unidad,
            clave_sat=clave_sat_obj,
            unidad_sat=unidad_sat_obj,
            mostrar_imagen_cotizacion=detalle.mostrar_imagen,
            margen_predeterminado=(detalle.porcentaje_ganancia or Decimal("0.00")),
            activo=True,
        )

        producto_creado = True

        PrecioProductoCotizable.objects.create(
            producto=producto,
            costo=detalle.costo_unitario,
            precio_unitario=detalle.precio_unitario,
            moneda=PrecioProductoCotizable.Moneda.MXN,
            fecha_vigencia=timezone.localdate(),
            vigente=True,
            actualizado_por=request.user,
            activo=True,
            observaciones=(
                "Producto creado desde una partida " "independiente de cotización."
            ),
        )

    # =====================================================
    # SI EL MANUAL TENÍA FOTO, PASARLA AL CATÁLOGO
    # =====================================================

    imagen_manual_nombre = None
    imagen_manual_storage = None
    imagen_migrada = False

    if detalle.imagen_manual:
        imagen_manual_nombre = detalle.imagen_manual.name
        imagen_manual_storage = detalle.imagen_manual.storage

        # Si el producto existente ya tiene fotografía,
        # usamos la del catálogo.
        if producto.imagen:
            imagen_migrada = True

        else:
            try:
                detalle.imagen_manual.open("rb")

                contenido = detalle.imagen_manual.read()

                detalle.imagen_manual.close()

                nombre_imagen = (
                    f"producto-{producto.pk}-" f"{uuid.uuid4().hex[:12]}.png"
                )

                producto.imagen.save(
                    nombre_imagen,
                    ContentFile(contenido),
                    save=False,
                )

                producto.mostrar_imagen_cotizacion = True

                producto.save(
                    update_fields=[
                        "imagen",
                        "mostrar_imagen_cotizacion",
                        "actualizado_en",
                    ]
                )

                imagen_migrada = True

            except Exception:
                imagen_migrada = False

    # =====================================================
    # RELACIONAR LA PARTIDA CON EL CATÁLOGO
    # =====================================================

    campos_update = {
        "producto_cotizable": producto,
    }

    if imagen_migrada:
        campos_update["imagen_manual"] = None

    CotizacionDetalle.objects.filter(pk=detalle.pk).update(**campos_update)

    if imagen_migrada and imagen_manual_nombre and imagen_manual_storage:
        transaction.on_commit(
            lambda storage=imagen_manual_storage, nombre=imagen_manual_nombre: storage.delete(
                nombre
            )
        )

    if producto_creado:
        messages.success(
            request,
            (
                f'"{producto.nombre}" se guardó en el '
                "catálogo y la partida quedó relacionada."
            ),
        )

    else:
        messages.success(
            request,
            (
                f"La partida se relacionó con el producto "
                f'existente "{producto.nombre}".'
            ),
        )

    return redirect(
        "ventas:cotizacion_detail",
        pk=cotizacion.pk,
    )
