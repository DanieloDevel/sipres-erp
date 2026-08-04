from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse

from apps.sistema.decorators import permiso_modulo_required
from decimal import Decimal, InvalidOperation

from urllib.parse import quote
from django.http import HttpResponseRedirect

from .forms import (
    ClienteForm,
    ContactoClienteForm,
    DireccionClienteForm,
    ClienteFiscalForm,
    ExpedienteServicioForm,
    ProductoCotizableForm,
    PrecioProductoCotizableForm,
    CotizacionForm,
    CotizacionDetalleManualForm,
)

from .models import (
    Cliente,
    ContactoCliente,
    DireccionCliente,
    ClienteFiscal,
    Cotizacion,
    ExpedienteServicio,
    ProductoCotizable,
    PrecioProductoCotizable,
    CotizacionDetalle,
    ReglaSugerenciaServicio,
    SugerenciaServicioIgnorada,
    ConfiguracionEnvioCotizaciones,
    ControlAnticipoCotizacion,
    RequisicionMaterialVentaDetalle,
    RequisicionMaterialVenta,
    Cliente,
    ContactoCliente,
    DireccionCliente,
    SiteSurveyEntrada,
)
from apps.almacen.models import ValidacionRequisicionAlmacen

from django.template.loader import render_to_string
from django.http import HttpResponse
from weasyprint import HTML
from decimal import Decimal, ROUND_HALF_UP
from django.http import HttpResponse
from django.template.loader import render_to_string
from weasyprint import HTML

import json

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from django.db import transaction
from django.db.models import Max

from django.db.models import Count, Max
from django.http import HttpResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from django.db import transaction
from django.utils import timezone

from apps.almacen.models import ValidacionRequisicionAlmacen

from django.http import JsonResponse
from django.db.models import Q
from apps.almacen.models import ProductoAlmacen

from .models import SiteSurveyEntrada

from django.utils import timezone

from django.db import transaction
from django.utils import timezone

import re
import unicodedata
from difflib import SequenceMatcher
from decimal import Decimal
from django.db.models import Q, Max

from django.http import JsonResponse
from django.db.models import Q

from apps.ventas.models import ClaveSAT
import re
import unicodedata

import re
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from apps.ventas.services.sat_tavily_search import buscar_claves_sat_tavily


@login_required
@permiso_modulo_required("VENTAS", "ver")
def buscar_claves_sat_ajax(request):
    q = request.GET.get("q", "").strip()
    tipo = request.GET.get("tipo", "").strip()

    if len(q) < 3:
        return JsonResponse(
            {
                "ok": False,
                "results": [],
                "error": "Escribe al menos 3 caracteres para buscar en internet.",
            },
            status=400,
        )

    try:
        resultados = buscar_claves_sat_tavily(
            q,
            tipo_partida=tipo,
        )

    except ValueError as error:
        return JsonResponse(
            {
                "ok": False,
                "results": [],
                "error": str(error),
            },
            status=502,
        )

    except Exception:
        return JsonResponse(
            {
                "ok": False,
                "results": [],
                "error": (
                    "No se pudo consultar el buscador de claves SAT "
                    "en este momento. Revisa la conexión o la API key de Tavily."
                ),
            },
            status=502,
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

    return JsonResponse(
        {
            "ok": True,
            "clave": clave_sat.clave,
            "descripcion": clave_sat.descripcion,
            "producto_actualizado": producto_actualizado,
        }
    )

def cotizacion_detalle_es_material(detalle):
    return detalle.tipo in [
        CotizacionDetalle.TipoConcepto.MATERIAL,
        CotizacionDetalle.TipoConcepto.EQUIPO,
        CotizacionDetalle.TipoConcepto.OTRO,
    ]


def generar_requisicion_material_desde_cotizacion(cotizacion, usuario=None):
    requisicion, creada = RequisicionMaterialVenta.objects.get_or_create(
        cotizacion=cotizacion,
        defaults={
            "expediente": cotizacion.expediente,
            "cliente": cotizacion.cliente,
            "estado": RequisicionMaterialVenta.EstadoRequisicion.GENERADA,
            "generada_por": usuario,
            "observaciones": (
                f"Requisición generada automáticamente desde la cotización {cotizacion.folio}."
            ),
        },
    )

    if not creada:
        return requisicion, False

    detalles_materiales = cotizacion.detalles.filter(activo=True).order_by(
        "partida", "id"
    )

    partida_requisicion = 1

    for detalle in detalles_materiales:
        if not cotizacion_detalle_es_material(detalle):
            continue

        RequisicionMaterialVentaDetalle.objects.create(
            requisicion=requisicion,
            cotizacion_detalle=detalle,
            producto_cotizable=detalle.producto_cotizable,
            partida=partida_requisicion,
            tipo=detalle.tipo,
            descripcion=detalle.descripcion,
            cantidad_requerida=detalle.cantidad,
            unidad=detalle.unidad,
            observaciones=detalle.observaciones,
        )

        partida_requisicion += 1

    return requisicion, True


def obtener_o_crear_control_anticipo(cotizacion, usuario=None):
    control, creado = ControlAnticipoCotizacion.objects.get_or_create(
        cotizacion=cotizacion
    )

    if creado:
        es_cliente_nuevo = (
            cotizacion.cliente
            and cotizacion.cliente.tipo_cliente == Cliente.TipoCliente.NUEVO
        )

        if es_cliente_nuevo:
            control.porcentaje_requerido = Decimal("70.00")
            control.monto_requerido = control.calcular_monto_requerido()
            control.estado = ControlAnticipoCotizacion.EstadoAnticipo.SOLICITADO
            control.fecha_solicitud = timezone.localdate()
            control.solicitado_por = usuario
        else:
            control.porcentaje_requerido = Decimal("0.00")
            control.monto_requerido = Decimal("0.00")
            control.estado = (
                ControlAnticipoCotizacion.EstadoAnticipo.PENDIENTE_CONFIGURAR
            )
            control.solicitado_por = usuario

        control.save()

    return control


def redondear_moneda_pdf(valor):
    if valor is None:
        valor = Decimal("0.00")

    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def ventas_index(request):
    total_clientes = Cliente.objects.filter(activo=True).count()
    total_expedientes = ExpedienteServicio.objects.filter(activo=True).count()
    total_cotizaciones = Cotizacion.objects.filter(activo=True).count()

    cotizaciones_pendientes = Cotizacion.objects.filter(
        activo=True,
        estado__in=[
            Cotizacion.EstadoCotizacion.BORRADOR,
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
            Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
        ],
    ).count()

    context = {
        "total_clientes": total_clientes,
        "total_expedientes": total_expedientes,
        "total_cotizaciones": total_cotizaciones,
        "cotizaciones_pendientes": cotizaciones_pendientes,
    }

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
    if request.method == "POST":
        form = ClienteForm(request.POST)

        if form.is_valid():
            cliente = form.save()
            messages.success(
                request,
                f'Cliente "{cliente.nombre_comercial}" registrado correctamente.',
            )
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ClienteForm(
            initial={
                "activo": True,
            }
        )

    context = {
        "form": form,
        "modo": "crear",
        "titulo": "Nuevo cliente",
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
def cliente_update(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)

    if request.method == "POST":
        form = ClienteForm(request.POST, instance=cliente)

        if form.is_valid():
            cliente = form.save()
            messages.success(
                request,
                f'Cliente "{cliente.nombre_comercial}" actualizado correctamente.',
            )
            return redirect("ventas:cliente_detail", pk=cliente.pk)
    else:
        form = ClienteForm(instance=cliente)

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
            "creado_por",
        )
        .filter(activo=True)
        .order_by("-creado_en", "-id")
    )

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
def expediente_create(request):
    if request.method == "POST":
        form = ExpedienteServicioForm(
            request.POST,
            request.FILES,
            usuario_actual=request.user,
        )

        if form.is_valid():
            expediente = form.save(commit=False)
            expediente.creado_por = request.user
            expediente.estado = ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
            expediente.save()

            messages.success(
                request,
                f'Expediente "{expediente.folio}" registrado correctamente.',
            )

            return redirect("ventas:expediente_detail", pk=expediente.pk)
    else:
        form = ExpedienteServicioForm(
            usuario_actual=request.user,
            initial={
                "activo": True,
            },
        )

    context = {
        "form": form,
        "titulo": "Nuevo expediente de servicio",
        "modo": "crear",
    }

    return render(request, "ventas/expedientes/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def expediente_detail(request, pk):
    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_related(
            "cliente",
            "contacto",
            "direccion_servicio",
            "responsable_ventas",
            "creado_por",
        ).prefetch_related("cotizaciones"),
        pk=pk,
    )

    context = {
        "expediente": expediente,
        "cotizaciones": expediente.cotizaciones.all().order_by("-creado_en", "-id"),
    }

    return render(request, "ventas/expedientes/detail.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def expediente_update(request, pk):
    expediente = get_object_or_404(ExpedienteServicio, pk=pk)

    if request.method == "POST":
        form = ExpedienteServicioForm(
            request.POST,
            request.FILES,
            instance=expediente,
            usuario_actual=request.user,
        )

        if form.is_valid():
            expediente = form.save()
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

        if producto.ubicacion_predeterminada:
            ubicacion = producto.ubicacion_predeterminada.nombre

            if producto.ubicacion_predeterminada.codigo:
                ubicacion = f"{producto.ubicacion_predeterminada.codigo} - {ubicacion}"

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
@permiso_modulo_required("VENTAS", "ver")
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

    pdf_file = HTML(
        string=html_string, base_url=request.build_absolute_uri("/")
    ).write_pdf()

    response = HttpResponse(pdf_file, content_type="application/pdf")

    modo = request.GET.get("modo", "").strip()

    if modo == "inline":
        response["Content-Disposition"] = (
            f'inline; filename="cotizacion_{cotizacion.folio}.pdf"'
        )
    else:
        response["Content-Disposition"] = (
            f'attachment; filename="cotizacion_{cotizacion.folio}.pdf"'
        )

    return response


def cotizacion_puede_editar(cotizacion):
    return cotizacion.estado in [
        Cotizacion.EstadoCotizacion.BORRADOR,
        Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
    ]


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

    base_queryset = Cotizacion.objects.filter(activo=True)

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
        base_queryset.values("consecutivo")
        .annotate(ultima_version=Max("version"))
        .order_by("-consecutivo")
    )

    cotizaciones = []

    for grupo in grupos:
        cotizacion = (
            Cotizacion.objects.select_related(
                "cliente",
                "expediente",
                "creada_por",
                "aprobada_por",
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

    context = {
        "cotizaciones": cotizaciones,
        "q": q,
        "estado": estado,
        "tipo": tipo,
        "estados_cotizacion": Cotizacion.EstadoCotizacion.choices,
        "tipos_formato": Cotizacion.TipoFormato.choices,
    }

    return render(request, "ventas/cotizaciones/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "crear")
def cotizacion_create(request, expediente_pk):
    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_related("cliente"), pk=expediente_pk
    )

    if request.method == "POST":
        form = CotizacionForm(request.POST)

        if form.is_valid():
            cotizacion = form.save(commit=False)
            cotizacion.expediente = expediente
            cotizacion.cliente = expediente.cliente
            cotizacion.creada_por = request.user
            cotizacion.estado = Cotizacion.EstadoCotizacion.BORRADOR
            cotizacion.save()

            expediente.estado = ExpedienteServicio.EstadoExpediente.COTIZADO
            expediente.save(update_fields=["estado", "actualizado_en"])

            messages.success(
                request, f'Cotización "{cotizacion.folio}" creada correctamente.'
            )
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)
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
                "asunto": expediente.descripcion_solicitud[:240],
            }
        )

    context = {
        "form": form,
        "expediente": expediente,
        "titulo": "Nueva cotización",
    }

    return render(request, "ventas/cotizaciones/form.html", context)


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

    sugerencias_site_survey = []
    total_sugerencias_site_survey = 0
    total_agregadas_site_survey = 0
    total_con_coincidencias_site_survey = 0
    total_sin_coincidencias_site_survey = 0

    if site_survey_origen:
        sugerencias_site_survey = construir_sugerencias_desde_site_survey(site_survey_origen)

        textos_agregados_site_survey = set(
            cotizacion.detalles.filter(
                activo=True,
                descripcion_original_site_survey__isnull=False,
            )
            .exclude(descripcion_original_site_survey="")
            .values_list("descripcion_original_site_survey", flat=True)
        )

        for sugerencia in sugerencias_site_survey:
            sugerencia["agregada"] = (
                sugerencia["texto_original"] in textos_agregados_site_survey
            )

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

    puede_editar = cotizacion_puede_editar(cotizacion)
    servicios_sugeridos = (
        obtener_servicios_sugeridos(cotizacion) if puede_editar else []
    )
    origen = request.GET.get("origen", "").strip()

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
        "productos": productos[:80],
        "q": q,
        "tipo": tipo,
        "tipos_producto": ProductoCotizable.TipoConcepto.choices,
        "manual_form": manual_form,
        "puede_editar_cotizacion": cotizacion_puede_editar(cotizacion),
        "puede_editar": puede_editar,
        "servicios_sugeridos": servicios_sugeridos,
        "productos_agregados_ids": productos_agregados_ids,
        "origen": origen,
        "site_survey_origen": site_survey_origen,
        "sugerencias_site_survey": sugerencias_site_survey,
        "total_sugerencias_site_survey": total_sugerencias_site_survey,
        "total_agregadas_site_survey": total_agregadas_site_survey,
        "total_con_coincidencias_site_survey": total_con_coincidencias_site_survey,
        "total_sin_coincidencias_site_survey": total_sin_coincidencias_site_survey,
        "abrir_modal_sugerencias": request.GET.get("abrir_sugerencias") == "1",
    }

    return render(request, "ventas/cotizaciones/detail.html", context)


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
        unidad=producto.unidad_cotizacion,
        clave_sat=producto.clave_sat.clave if producto.clave_sat else "",
        unidad_sat=producto.unidad_sat.clave if producto.unidad_sat else "",
        costo_unitario=producto.costo_vigente,
        precio_unitario=producto.precio_unitario_vigente,
        porcentaje_ganancia=cotizacion.porcentaje_ganancia,
        mostrar_imagen=producto.mostrar_imagen_cotizacion,
    )

    messages.success(request, f'Producto "{producto.nombre}" agregado a la cotización.')
    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_agregar_manual(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if not cotizacion_puede_editar(cotizacion):
        messages.error(
            request,
            "Esta cotización ya fue enviada a autorización y no puede modificarse.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if request.method != "POST":
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    form = CotizacionDetalleManualForm(request.POST)

    if form.is_valid():
        detalle = form.save(commit=False)
        detalle.cotizacion = cotizacion
        detalle.nombre_concepto = detalle.descripcion[:180]

        ultima_partida = (
            cotizacion.detalles.filter(activo=True).order_by("-partida").first()
        )
        detalle.partida = 1

        if ultima_partida:
            detalle.partida = ultima_partida.partida + 1

        detalle.save()

        messages.success(request, "Concepto manual agregado correctamente.")
    else:
        messages.error(
            request,
            "No se pudo agregar el concepto manual. Revisa los datos capturados.",
        )

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_detalle_delete(request, pk):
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
        detalle.delete()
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
            detalle = form.save()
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

        porcentaje_ganancia = limpiar_decimal_post(
            request.POST.get("porcentaje_ganancia"), detalle.porcentaje_ganancia
        )

        if cantidad is None or cantidad <= Decimal("0.00"):
            messages.error(request, "La cantidad debe ser mayor a cero.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        if costo_unitario is None or costo_unitario < Decimal("0.00"):
            messages.error(request, "El costo unitario no puede ser negativo.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        if porcentaje_ganancia is None or porcentaje_ganancia < Decimal("0.00"):
            messages.error(request, "El porcentaje no puede ser negativo.")
            return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

        detalle.cantidad = cantidad
        detalle.costo_unitario = costo_unitario
        detalle.porcentaje_ganancia = porcentaje_ganancia
        detalle.clave_sat = request.POST.get("clave_sat", "").strip()
        if detalle.es_servicio:
            nombre_concepto = request.POST.get("nombre_concepto", "").strip()
            descripcion = request.POST.get("descripcion", "").strip()

            if nombre_concepto:
                detalle.nombre_concepto = nombre_concepto

            if descripcion:
                detalle.descripcion = descripcion

        detalle.precio_unitario = Decimal("0.00")
        detalle.importe = Decimal("0.00")

        detalle.save()

        messages.success(request, "Partida actualizada correctamente.")

    return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)


@login_required
@permiso_modulo_required("VENTAS", "ver")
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
        Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
        Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
        Cotizacion.EstadoCotizacion.APROBADA,
    ]:
        messages.error(
            request,
            "Esta cotización no está disponible para generar PDF de revisión interna.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    cotizacion.recalcular_totales()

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
    ganancia_con_iva = redondear_moneda_pdf(cotizacion.total - costo_total_con_iva)

    context = {
        "cotizacion": cotizacion,
        "detalles": detalles,
        "contacto_principal": contacto_principal,
        "direccion_principal": direccion_principal,
        "costo_subtotal": costo_subtotal,
        "costo_iva": costo_iva,
        "costo_total_con_iva": costo_total_con_iva,
        "ganancia_con_iva": ganancia_con_iva,
        "request": request,
    }

    html_string = render_to_string(
        "ventas/cotizaciones/pdf/cotizacion_revision_pdf.html", context
    )

    pdf_file = HTML(
        string=html_string, base_url=request.build_absolute_uri("/")
    ).write_pdf()

    response = HttpResponse(pdf_file, content_type="application/pdf")

    modo = request.GET.get("modo", "").strip()

    if modo == "inline":
        response["Content-Disposition"] = (
            f'inline; filename="revision_{cotizacion.folio}.pdf"'
        )
    else:
        response["Content-Disposition"] = (
            f'attachment; filename="revision_{cotizacion.folio}.pdf"'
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
def cotizacion_enviar_revision(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.prefetch_related("detalles"), pk=pk
    )

    if request.method != "POST":
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    if not cotizacion_puede_editar(cotizacion):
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

    cotizacion.recalcular_totales()

    if cotizacion.total <= Decimal("0.00"):
        messages.error(
            request, "No puedes enviar a autorización una cotización con total en cero."
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion.pk)

    cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION
    cotizacion.save()

    messages.success(
        request,
        f"La cotización {cotizacion.folio} fue enviada a autorización de Dirección.",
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

    cotizacion.recalcular_totales()
    cotizacion.estado = Cotizacion.EstadoCotizacion.APROBADA
    cotizacion.aprobada_por = request.user
    cotizacion.fecha_aprobacion = timezone.now()
    cotizacion.observaciones_direccion = request.POST.get(
        "observaciones_direccion", ""
    ).strip()
    cotizacion.save()

    messages.success(
        request, f"La cotización {cotizacion.folio} fue aprobada correctamente."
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
        request, f"Se solicitó corrección para la cotización {cotizacion.folio}."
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
        unidad=servicio.unidad_cotizacion,
        clave_sat=servicio.clave_sat.clave if servicio.clave_sat else "",
        unidad_sat=servicio.unidad_sat.clave if servicio.unidad_sat else "",
        costo_unitario=servicio.costo_vigente,
        precio_unitario=Decimal("0.00"),
        porcentaje_ganancia=cotizacion.porcentaje_ganancia,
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
        "folio": cotizacion.folio,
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
        request, f"La cotización {cotizacion.folio} fue marcada como impresa."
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

    for index, detalle_id in enumerate(orden, start=1):
        detalle = detalles_map.get(str(detalle_id))

        if detalle:
            detalle.partida = index
            detalle.save(update_fields=["partida"])

    return JsonResponse({"ok": True, "message": "Partidas reordenadas correctamente."})


@login_required
@permiso_modulo_required("VENTAS", "enviar")
def cotizacion_envio_confirmar(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.APROBADA,
        activo=True,
    )

    if request.method == "POST":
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
            return redirect("ventas:cotizaciones_envio")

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

        messages.success(
            request,
            f"La cotización {cotizacion.folio} fue marcada como enviada correctamente.",
        )

    return redirect("ventas:cotizaciones_envio")


@login_required
@permiso_modulo_required("VENTAS", "enviar")
def cotizacion_cliente_acepta(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
        activo=True,
    )

    if request.method == "POST":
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

        messages.success(
            request,
            f"La cotización {cotizacion.folio} fue marcada como aceptada por el cliente.",
        )

    return redirect("ventas:cotizaciones_envio")


@login_required
@permiso_modulo_required("VENTAS", "enviar")
def cotizacion_cliente_rechaza(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
        activo=True,
    )

    if request.method == "POST":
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

        messages.warning(
            request,
            f"La cotización {cotizacion.folio} fue marcada como rechazada por el cliente.",
        )

    return redirect("ventas:cotizaciones_envio")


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

    cotizaciones = list(cotizaciones)

    for cotizacion in cotizaciones:
        try:
            cotizacion.control_anticipo_obj = cotizacion.control_anticipo
        except ControlAnticipoCotizacion.DoesNotExist:
            cotizacion.control_anticipo_obj = None
        try:
            cotizacion.requisicion_material_obj = cotizacion.requisicion_material
        except RequisicionMaterialVenta.DoesNotExist:
            cotizacion.requisicion_material_obj = None

    context = {
        "cotizaciones": cotizaciones,
        "q": q,
        "estado_anticipo": estado_anticipo,
        "estados_anticipo": ControlAnticipoCotizacion.EstadoAnticipo.choices,
    }

    return render(request, "ventas/cotizaciones/aceptadas/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_registrar_anticipo(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        activo=True,
    )

    control = obtener_o_crear_control_anticipo(cotizacion, usuario=request.user)

    if request.method == "POST":
        porcentaje_requerido = limpiar_decimal_post(
            request.POST.get("porcentaje_requerido"), control.porcentaje_requerido
        )

        monto_recibido = limpiar_decimal_post(
            request.POST.get("monto_recibido"), control.monto_recibido
        )

        forma_pago = request.POST.get("forma_pago", "").strip()
        referencia_pago = request.POST.get("referencia_pago", "").strip()
        observaciones = request.POST.get("observaciones", "").strip()
        no_requiere_anticipo = request.POST.get("no_requiere_anticipo") == "on"

        if porcentaje_requerido is None or porcentaje_requerido < Decimal("0.00"):
            messages.error(request, "El porcentaje requerido no es válido.")
            return redirect("ventas:cotizaciones_aceptadas")

        if monto_recibido is None or monto_recibido < Decimal("0.00"):
            messages.error(request, "El monto recibido no es válido.")
            return redirect("ventas:cotizaciones_aceptadas")

        control.porcentaje_requerido = porcentaje_requerido
        control.monto_requerido = control.calcular_monto_requerido()
        control.monto_recibido = monto_recibido
        control.forma_pago = forma_pago or None
        control.referencia_pago = referencia_pago or None
        control.observaciones = observaciones or control.observaciones
        control.registrado_por = request.user

        if no_requiere_anticipo:
            control.estado = ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE
            control.monto_requerido = Decimal("0.00")
            control.monto_recibido = Decimal("0.00")
            control.fecha_pago = timezone.localdate()

        elif (
            control.monto_requerido > Decimal("0.00")
            and control.monto_recibido >= control.monto_requerido
        ):
            control.estado = ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO
            control.fecha_pago = timezone.localdate()

        elif control.monto_recibido > Decimal("0.00"):
            control.estado = ControlAnticipoCotizacion.EstadoAnticipo.PARCIAL
            control.fecha_pago = timezone.localdate()

        elif control.porcentaje_requerido > Decimal("0.00"):
            control.estado = ControlAnticipoCotizacion.EstadoAnticipo.SOLICITADO
            control.fecha_solicitud = control.fecha_solicitud or timezone.localdate()

        else:
            control.estado = (
                ControlAnticipoCotizacion.EstadoAnticipo.PENDIENTE_CONFIGURAR
            )

        control.save()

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

        messages.success(
            request,
            f"Se actualizó el control de anticipo de la cotización {cotizacion.folio}.",
        )

    return redirect("ventas:cotizaciones_aceptadas")


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def cotizacion_copiar_nueva_version(request, pk):
    cotizacion_original = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        activo=True,
    )

    if cotizacion_original.estado != Cotizacion.EstadoCotizacion.RECHAZADA:
        messages.error(
            request,
            "Solo se puede crear una nueva versión desde una cotización rechazada.",
        )
        return redirect("ventas:cotizacion_detail", pk=cotizacion_original.pk)

    if request.method == "POST":
        ultima_version = (
            Cotizacion.objects.filter(
                consecutivo=cotizacion_original.consecutivo
            ).aggregate(max_version=Max("version"))["max_version"]
            or cotizacion_original.version
        )

        nueva_version = ultima_version + 1

        folio_base = f"GDS/XAL-{cotizacion_original.consecutivo:05d}"
        folio_nuevo = f"{folio_base}-V{nueva_version}"

        nueva_cotizacion = Cotizacion.objects.create(
            folio=folio_nuevo,
            consecutivo=cotizacion_original.consecutivo,
            version=nueva_version,
            expediente=cotizacion_original.expediente,
            cliente=cotizacion_original.cliente,
            tipo_formato=cotizacion_original.tipo_formato,
            condicion_pago=cotizacion_original.condicion_pago,
            asunto=cotizacion_original.asunto,
            porcentaje_ganancia=cotizacion_original.porcentaje_ganancia,
            iva_porcentaje=cotizacion_original.iva_porcentaje,
            vigencia_dias_habiles=cotizacion_original.vigencia_dias_habiles,
            tiempo_entrega=cotizacion_original.tiempo_entrega,
            condiciones_comerciales=cotizacion_original.condiciones_comerciales,
            observaciones_internas=(
                f"Nueva versión creada a partir de la cotización rechazada "
                f"{cotizacion_original.folio}.\n\n"
                f'{cotizacion_original.observaciones_internas or ""}'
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
            CotizacionDetalle.objects.create(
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
                precio_unitario=detalle.precio_unitario,
                importe=detalle.importe,
                observaciones=detalle.observaciones,
                mostrar_imagen=detalle.mostrar_imagen,
                activo=True,
            )

        nueva_cotizacion.recalcular_totales()

        if nueva_cotizacion.expediente:
            nueva_cotizacion.expediente.estado = (
                ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR
            )
            nueva_cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])

        messages.success(request, f"Se creó la nueva versión {nueva_cotizacion.folio}.")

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

    context = {
        "cotizacion_base": cotizacion_base,
        "cotizaciones": cotizaciones,
        "consecutivo": consecutivo,
    }

    return render(request, "ventas/cotizaciones/versiones.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def cotizacion_generar_requisicion_material(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        activo=True,
    )

    if request.method == "POST":
        try:
            control = cotizacion.control_anticipo
        except ControlAnticipoCotizacion.DoesNotExist:
            messages.error(
                request, "Primero debes registrar el anticipo o la condición de pago."
            )
            return redirect("ventas:cotizaciones_aceptadas")

        if control.estado not in [
            ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
            ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        ]:
            messages.error(
                request,
                "La cotización aún no tiene anticipo recibido o condición de pago autorizada.",
            )
            return redirect("ventas:cotizaciones_aceptadas")

        requisicion, creada = generar_requisicion_material_desde_cotizacion(
            cotizacion, usuario=request.user
        )

        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN
        requisicion.fecha_envio_almacen = timezone.now()
        requisicion.save(
            update_fields=[
                "estado",
                "fecha_envio_almacen",
                "actualizado_en",
            ]
        )

        if cotizacion.expediente:
            cotizacion.expediente.estado = (
                ExpedienteServicio.EstadoExpediente.PENDIENTE_VALIDACION_MATERIAL
            )
            cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])

        if creada:
            messages.success(
                request,
                f"Se generó y envió la requisición {requisicion.folio} a Almacén.",
            )
        else:
            messages.info(
                request,
                f"La requisición {requisicion.folio} ya existía. Se marcó como enviada a Almacén.",
            )

    return redirect("ventas:cotizaciones_aceptadas")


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

    context = {
        "requisicion": requisicion,
        "detalles": detalles,
        "origen": origen,
    }

    return render(request, "ventas/requisiciones/material_detail.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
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

    pdf_file = HTML(
        string=html_string, base_url=request.build_absolute_uri("/")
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


def actualizar_estado_requisicion_por_decisiones_ventas(requisicion):
    validaciones = ValidacionRequisicionAlmacen.objects.filter(
        requisicion=requisicion,
        detalle_requisicion__activo=True,
    )

    if not validaciones.exists():
        return

    estados = list(validaciones.values_list("estado", flat=True))
    decisiones = list(validaciones.values_list("decision_ventas", flat=True))

    hay_alternativas_pendientes = validaciones.filter(
        estado=ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA,
        decision_ventas=ValidacionRequisicionAlmacen.DecisionVentas.PENDIENTE,
    ).exists()

    hay_compras = validaciones.filter(
        decision_ventas__in=[
            ValidacionRequisicionAlmacen.DecisionVentas.ENVIAR_A_COMPRAS,
            ValidacionRequisicionAlmacen.DecisionVentas.RECHAZAR_ALTERNATIVA,
        ]
    ).exists()

    hay_faltantes = validaciones.filter(cantidad_a_comprar__gt=0).exists()

    hay_no_registrados = (
        ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO in estados
    )

    if hay_alternativas_pendientes:
        requisicion.estado = (
            RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES
        )

    elif hay_compras or hay_faltantes or hay_no_registrados:
        requisicion.estado = (
            RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS
        )

    elif all(
        decision
        in [
            ValidacionRequisicionAlmacen.DecisionVentas.SIN_ACCION,
            ValidacionRequisicionAlmacen.DecisionVentas.CONTINUAR,
            ValidacionRequisicionAlmacen.DecisionVentas.ACEPTAR_ALTERNATIVA,
        ]
        for decision in decisiones
    ):
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.COMPLETA

    else:
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN

    requisicion.save(update_fields=["estado", "actualizado_en"])


@login_required
@permiso_modulo_required("VENTAS", "ver")
def requisicion_material_resultado_almacen(request, pk):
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

    validaciones = (
        ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
        )
        .prefetch_related(
            "sugerencias_toma",
            "sugerencias_toma__existencia",
            "sugerencias_toma__existencia__producto",
            "sugerencias_toma__existencia__ubicacion",
            "sugerencias_toma__existencia__ubicacion__almacen",
        )
        .filter(
            requisicion=requisicion,
            detalle_requisicion__activo=True,
        )
        .order_by(
            "detalle_requisicion__partida",
            "detalle_requisicion__id",
        )
    )

    resumen = {
        "total": validaciones.count(),
        "completas": 0,
        "faltantes": 0,
        "alternativas": 0,
        "no_registradas": 0,
        "comprar": 0,
    }

    for validacion in validaciones:
        sugerencias = list(validacion.sugerencias_toma.all())

        validacion.primera_sugerencia = sugerencias[0] if sugerencias else None
        validacion.producto_resultado = (
            validacion.producto_exacto or validacion.producto_alternativo
        )

        if validacion.producto_exacto:
            validacion.disponible_visual = validacion.cantidad_disponible_exacta
        elif validacion.producto_alternativo:
            validacion.disponible_visual = validacion.cantidad_disponible_alternativa
        else:
            validacion.disponible_visual = 0

        if (
            validacion.estado
            == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
        ):
            resumen["completas"] += 1

        if validacion.cantidad_a_comprar > 0:
            resumen["faltantes"] += 1
            resumen["comprar"] += 1

        if (
            validacion.estado
            == ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
        ):
            resumen["alternativas"] += 1

        if (
            validacion.estado
            == ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        ):
            resumen["no_registradas"] += 1
    origen = request.GET.get("origen", "").strip()

    context = {
        "requisicion": requisicion,
        "validaciones": validaciones,
        "resumen": resumen,
        "decisiones_ventas": ValidacionRequisicionAlmacen.DecisionVentas.choices,
        "origen": origen,
    }

    return render(request, "ventas/requisiciones/resultado_almacen.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
@transaction.atomic
def requisicion_material_decidir_validacion(request, pk, validacion_pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta,
        pk=pk,
        activo=True,
    )

    validacion = get_object_or_404(
        ValidacionRequisicionAlmacen,
        pk=validacion_pk,
        requisicion=requisicion,
    )

    if request.method != "POST":
        return redirect(
            f"{reverse('ventas:requisicion_material_resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    decision = request.POST.get("decision_ventas", "").strip()
    observaciones = request.POST.get("observaciones_ventas", "").strip()

    decisiones_validas = dict(ValidacionRequisicionAlmacen.DecisionVentas.choices)

    if decision not in decisiones_validas:
        messages.error(request, "La decisión seleccionada no es válida.")
        return redirect(
            f"{reverse('ventas:requisicion_material_resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    validacion.decision_ventas = decision
    validacion.decision_ventas_por = request.user
    validacion.fecha_decision_ventas = timezone.now()
    validacion.observaciones_ventas = observaciones or None

    if decision in [
        ValidacionRequisicionAlmacen.DecisionVentas.ACEPTAR_ALTERNATIVA,
        ValidacionRequisicionAlmacen.DecisionVentas.RECHAZAR_ALTERNATIVA,
        ValidacionRequisicionAlmacen.DecisionVentas.ENVIAR_A_COMPRAS,
        ValidacionRequisicionAlmacen.DecisionVentas.CONTINUAR,
        ValidacionRequisicionAlmacen.DecisionVentas.SIN_ACCION,
    ]:
        validacion.requiere_decision_ventas = False

    validacion.save()

    actualizar_estado_requisicion_por_decisiones_ventas(requisicion)
    requisicion.ventas_reviso_resultado_almacen = True
    requisicion.fecha_revision_resultado_ventas = timezone.now()
    requisicion.resultado_ventas_revisado_por = request.user
    requisicion.save(
        update_fields=[
            "ventas_reviso_resultado_almacen",
            "fecha_revision_resultado_ventas",
            "resultado_ventas_revisado_por",
            "actualizado_en",
        ]
    )

    messages.success(
        request,
        f"Se guardó la decisión de Ventas para la partida {validacion.detalle_requisicion.partida}.",
    )

    return redirect(
        f"{reverse('ventas:requisicion_material_resultado_almacen', args=[requisicion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("VENTAS", "ver")
def resultados_almacen_index(request):
    q = request.GET.get("q", "").strip()
    seguimiento = request.GET.get("seguimiento", "").strip()
    incidencia = request.GET.get("incidencia", "").strip()

    validaciones_prefetch = Prefetch(
        "validaciones_almacen",
        queryset=ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
        )
        .filter(
            detalle_requisicion__activo=True,
        )
        .order_by(
            "detalle_requisicion__partida",
            "detalle_requisicion__id",
        ),
        to_attr="validaciones_resultado",
    )

    requisiciones = (
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
            "resultado_almacen_enviado_por",
            "resultado_ventas_revisado_por",
        )
        .prefetch_related(validaciones_prefetch)
        .filter(
            activo=True,
            resultado_almacen_enviado=True,
        )
        .order_by(
            "ventas_reviso_resultado_almacen",
            "-fecha_resultado_almacen_enviado",
            "-fecha_envio_almacen",
        )
    )

    if q:
        requisiciones = requisiciones.filter(
            Q(folio__icontains=q)
            | Q(cotizacion__folio__icontains=q)
            | Q(cotizacion__asunto__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(expediente__folio__icontains=q)
        )

    if seguimiento == "pendiente":
        requisiciones = requisiciones.filter(ventas_reviso_resultado_almacen=False)

    elif seguimiento == "revisado":
        requisiciones = requisiciones.filter(ventas_reviso_resultado_almacen=True)

    if incidencia == "completo":
        requisiciones = requisiciones.filter(
            estado=RequisicionMaterialVenta.EstadoRequisicion.COMPLETA
        )

    elif incidencia == "faltantes":
        requisiciones = requisiciones.filter(
            estado__in=[
                RequisicionMaterialVenta.EstadoRequisicion.CON_FALTANTES,
                RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
            ]
        )

    elif incidencia == "alternativas":
        requisiciones = requisiciones.filter(
            estado=RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES
        )

    requisiciones_lista = []

    for requisicion in requisiciones:
        validaciones = getattr(requisicion, "validaciones_resultado", [])

        total_partidas = len(validaciones)
        completas = 0
        faltantes = 0
        alternativas = 0
        no_registradas = 0
        compras = 0
        decisiones_pendientes = 0

        for validacion in validaciones:
            if (
                validacion.estado
                == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
            ):
                completas += 1

            if validacion.cantidad_a_comprar > 0:
                faltantes += 1
                compras += 1

            if (
                validacion.estado
                == ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            ):
                alternativas += 1

            if (
                validacion.estado
                == ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
            ):
                no_registradas += 1

            if (
                validacion.decision_ventas
                == ValidacionRequisicionAlmacen.DecisionVentas.PENDIENTE
            ):
                if (
                    validacion.estado
                    != ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
                ):
                    decisiones_pendientes += 1

        requisicion.total_partidas = total_partidas
        requisicion.partidas_completas = completas
        requisicion.partidas_faltantes = faltantes
        requisicion.partidas_alternativas = alternativas
        requisicion.partidas_no_registradas = no_registradas
        requisicion.partidas_compras = compras
        requisicion.decisiones_pendientes = decisiones_pendientes

        requisiciones_lista.append(requisicion)

    context = {
        "requisiciones": requisiciones_lista,
        "q": q,
        "seguimiento": seguimiento,
        "incidencia": incidencia,
    }

    return render(request, "ventas/resultados_almacen/index.html", context)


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
    asunto = (site_survey.titulo_proyecto or "").strip()

    if not asunto and site_survey.expediente:
        asunto = (site_survey.expediente.descripcion_solicitud or "").strip()

    if not asunto:
        asunto = f"Cotización derivada del Site Survey {site_survey.folio_externo}"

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
    linea = re.sub(r"^\d+[\.\)]\s*", "", linea).strip()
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


def detectar_cantidad_unidad_texto(linea, tipo_detectado="MATERIAL"):
    linea_limpia = limpiar_linea_site_survey(linea)

    patron = re.compile(
        r"^\s*(?P<cantidad>\d+(?:[\.,]\d+)?)\s*"
        r"(?P<unidad>pza|pzas|pieza|piezas|m|ml|mts|metro|metros|bobina|caja|kit|lote|serv|servicio|servicios)?"
        r"[\s\-\:\)]*"
        r"(?P<texto>.+)$",
        re.IGNORECASE,
    )

    cantidad = Decimal("1.00")
    unidad = "SERV" if tipo_detectado in ["SERVICIO", "MANO_OBRA"] else "PZA"
    texto = linea_limpia

    match = patron.match(linea_limpia)

    if match:
        cantidad_raw = match.group("cantidad")
        unidad_raw = match.group("unidad")
        texto_raw = match.group("texto")

        if cantidad_raw:
            try:
                cantidad = Decimal(cantidad_raw.replace(",", "."))
            except Exception:
                cantidad = Decimal("1.00")

        if unidad_raw:
            unidad_normalizada = normalizar_texto_sugerencia(unidad_raw)

            mapa_unidades = {
                "pza": "PZA",
                "pzas": "PZA",
                "pieza": "PZA",
                "piezas": "PZA",
                "m": "M",
                "ml": "ML",
                "mts": "M",
                "metro": "M",
                "metros": "M",
                "bobina": "BOBINA",
                "caja": "CAJA",
                "kit": "KIT",
                "lote": "LOTE",
                "serv": "SERV",
                "servicio": "SERV",
                "servicios": "SERV",
            }

            unidad = mapa_unidades.get(unidad_normalizada, unidad)

        if texto_raw:
            texto = texto_raw.strip()

    return {
        "cantidad": cantidad,
        "unidad": unidad,
        "texto": texto,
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

    textos_json = extraer_textos_desde_json_site_survey(site_survey.propuestas_json)

    for texto in textos_json:
        sugerencias.extend(
            extraer_lineas_de_texto_site_survey(
                texto,
                "MATERIAL",
            )
        )

    sugerencias_limpias = []
    vistos = set()

    for sugerencia in sugerencias:
        llave = normalizar_texto_sugerencia(
            f"{sugerencia['tipo_detectado']} {sugerencia['texto']}"
        )

        if llave in vistos:
            continue

        vistos.add(llave)

        sugerencia["coincidencias"] = buscar_coincidencias_producto_cotizable(
            sugerencia["texto"],
            sugerencia["tipo_detectado"],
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
def site_surveys_index(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    origen = request.GET.get("origen", "").strip()

    site_surveys = (
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
            "revisado_por",
        )
        .filter(
            activo=True,
        )
        .order_by("-recibido_en")
    )

    if q:
        site_surveys = site_surveys.filter(
            Q(folio_externo__icontains=q)
            | Q(titulo_proyecto__icontains=q)
            | Q(cliente_nombre__icontains=q)
            | Q(cliente_contacto__icontains=q)
            | Q(cliente_telefono__icontains=q)
            | Q(cliente_direccion__icontains=q)
        )

    if estado:
        site_surveys = site_surveys.filter(estado=estado)

    if origen:
        site_surveys = site_surveys.filter(origen=origen)

    for site_survey in site_surveys:
        site_survey.siguiente_accion = obtener_siguiente_accion_site_survey(site_survey)

    context = {
        "site_surveys": site_surveys,
        "q": q,
        "estado": estado,
        "origen": origen,
        "estados_site_survey": SiteSurveyEntrada.Estado.choices,
        "origenes_site_survey": SiteSurveyEntrada.Origen.choices,
    }

    return render(request, "ventas/site_surveys/index.html", context)


@login_required
@permiso_modulo_required("VENTAS", "ver")
def site_survey_detail(request, pk):
    site_survey = get_object_or_404(
        SiteSurveyEntrada.objects.select_related(
            "cliente_vinculado",
            "expediente",
            "cotizacion",
            "revisado_por",
        ),
        pk=pk,
        activo=True,
    )

    siguiente_accion = obtener_siguiente_accion_site_survey(site_survey)

    context = {
        "site_survey": site_survey,
        "siguiente_accion": siguiente_accion,
    }

    return render(request, "ventas/site_surveys/detail.html", context)


@login_required
@permiso_modulo_required("VENTAS", "editar")
def site_survey_marcar_revisado(request, pk):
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
            "No se puede marcar como revisado un Site Survey descartado.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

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
        "origen_solicitud": ExpedienteServicio.OrigenSolicitud.VISITA,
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
    }

    return render(request, "ventas/expedientes/form.html", context)


@login_required
@permiso_modulo_required("VENTAS", "crear")
@transaction.atomic
def site_survey_crear_cotizacion(request, pk):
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

    expediente = site_survey.expediente
    cliente = expediente.cliente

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
        "asunto": construir_asunto_cotizacion_desde_site_survey(site_survey),
        "observaciones_internas": construir_observaciones_cotizacion_desde_site_survey(
            site_survey
        ),
        "condiciones_comerciales": (
            "Precios sujetos a revisión final de materiales, existencias y validación técnica."
        ),
    }

    if request.method == "POST":
        form = CotizacionForm(request.POST)

        if form.is_valid():
            cotizacion = form.save(commit=False)
            cotizacion.expediente = expediente
            cotizacion.cliente = cliente
            cotizacion.creada_por = request.user
            cotizacion.estado = Cotizacion.EstadoCotizacion.BORRADOR
            cotizacion.estado_envio = Cotizacion.EstadoEnvio.PENDIENTE
            cotizacion.medio_envio = Cotizacion.MedioEnvio.SIN_MEDIO
            cotizacion.save()

            expediente.estado = ExpedienteServicio.EstadoExpediente.COTIZADO
            expediente.save(
                update_fields=[
                    "estado",
                    "actualizado_en",
                ]
            )

            site_survey.cotizacion = cotizacion
            site_survey.estado = SiteSurveyEntrada.Estado.COTIZACION_GENERADA
            site_survey.save(
                update_fields=[
                    "cotizacion",
                    "estado",
                    "actualizado_en",
                ]
            )

            messages.success(
                request,
                f'Cotización "{cotizacion.folio}" creada desde el Site Survey. Ahora puedes agregar o revisar partidas.',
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

    cotizacion = site_survey.cotizacion
    sugerencias = construir_sugerencias_desde_site_survey(site_survey)

    textos_agregados = set(
        cotizacion.detalles.filter(
            activo=True,
            descripcion_original_site_survey__isnull=False,
        )
        .exclude(descripcion_original_site_survey="")
        .values_list("descripcion_original_site_survey", flat=True)
    )

    total_con_coincidencias = 0
    total_sin_coincidencias = 0
    total_agregadas = 0

    for sugerencia in sugerencias:
        sugerencia["agregada"] = sugerencia["texto_original"] in textos_agregados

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

@login_required
@permiso_modulo_required("VENTAS", "crear")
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
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[site_survey.cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )

    if not site_survey.cotizacion_id:
        messages.warning(
            request,
            "Primero debes crear la cotización base.",
        )
        return redirect(
            f"{reverse('ventas:site_survey_detail', args=[site_survey.pk])}?embed=1"
        )

    cotizacion = site_survey.cotizacion

    if not cotizacion_puede_editar(cotizacion):
        messages.warning(
            request,
            "La cotización ya no se puede editar en su estado actual.",
        )
        return redirect(
            f"{reverse('ventas:cotizacion_detail', args=[cotizacion.pk])}?embed=1&origen=site_survey&abrir_sugerencias=1"
        )

    texto_original = request.POST.get("texto_original", "").strip()
    texto = request.POST.get("texto", "").strip()
    unidad = request.POST.get("unidad", "").strip() or "PZA"
    tipo_detectado = request.POST.get("tipo_detectado", "").strip() or "MATERIAL"
    producto_id = request.POST.get("producto_id", "").strip()

    try:
        cantidad = Decimal(
            request.POST.get("cantidad", "1.00").replace(",", ".")
        )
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

        detalle = CotizacionDetalle(
            cotizacion=cotizacion,
            producto_cotizable=producto,
            partida=partida,
            tipo=tipo_detalle,
            cantidad=cantidad,
            unidad=producto.unidad_cotizacion or unidad,
            descripcion=producto.descripcion_cotizacion,
            porcentaje_ganancia=cotizacion.porcentaje_ganancia,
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
            porcentaje_ganancia=cotizacion.porcentaje_ganancia,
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

    for direccion in cliente.direcciones.filter(activo=True).order_by(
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
