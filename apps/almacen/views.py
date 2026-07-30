from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.db.models import Q
from django.utils import timezone

from apps.sistema.decorators import permiso_modulo_required
from apps.ventas.models import RequisicionMaterialVenta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Q

from .forms import (
    UbicacionAlmacenForm,
    ProductoAlmacenForm,
    ExistenciaAlmacenForm,
)

from .models import (
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
)

from .models import (
    ProductoAlmacen,
    ExistenciaAlmacen,
    ValidacionRequisicionAlmacen,
    SugerenciaTomaExistenciaRequisicion,
)

from decimal import Decimal, InvalidOperation

from apps.ventas.models import (
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
)

from .models import (
    ProductoAlmacen,
    ExistenciaAlmacen,
    ValidacionRequisicionAlmacen,
)

import unicodedata
from difflib import SequenceMatcher

import unicodedata
from difflib import SequenceMatcher
from decimal import Decimal, InvalidOperation

from django.urls import reverse


def normalizar_texto_almacen(texto):
    if not texto:
        return ""

    texto = str(texto).lower().strip()

    texto = "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caracter) != "Mn"
    )

    for caracter in ["-", "_", "/", ".", ",", ":", ";", "(", ")", "[", "]"]:
        texto = texto.replace(caracter, " ")

    return " ".join(texto.split())


def obtener_tokens_almacen(texto):
    texto = normalizar_texto_almacen(texto)

    palabras_ignoradas = {
        "de",
        "del",
        "la",
        "el",
        "los",
        "las",
        "para",
        "por",
        "con",
        "sin",
        "en",
        "un",
        "una",
        "unos",
        "unas",
        "y",
        "o",
        "pieza",
        "piezas",
        "pza",
        "pz",
        "metro",
        "metros",
        "m",
        "servicio",
        "material",
        "equipo",
    }

    return [
        token
        for token in texto.split()
        if token and token not in palabras_ignoradas and len(token) > 1
    ]


def obtener_texto_busqueda_detalle(detalle):
    partes = [
        detalle.descripcion,
        detalle.tipo,
        detalle.unidad,
    ]

    if detalle.producto_cotizable:
        partes.extend(
            [
                getattr(detalle.producto_cotizable, "nombre", ""),
                getattr(detalle.producto_cotizable, "descripcion", ""),
                getattr(detalle.producto_cotizable, "descripcion_cotizacion", ""),
                getattr(detalle.producto_cotizable, "marca", ""),
                getattr(detalle.producto_cotizable, "modelo", ""),
            ]
        )

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def obtener_texto_busqueda_producto_almacen(producto):
    partes = [
        producto.codigo,
        producto.sku,
        producto.codigo_barras,
        producto.nombre,
        producto.descripcion,
        producto.marca,
        producto.modelo,
        producto.numero_parte,
        producto.categoria.nombre if producto.categoria else "",
        producto.unidad.nombre if producto.unidad else "",
    ]

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def calcular_score_producto_para_detalle(detalle, producto):
    texto_detalle = obtener_texto_busqueda_detalle(detalle)
    texto_producto = obtener_texto_busqueda_producto_almacen(producto)

    if not texto_detalle or not texto_producto:
        return Decimal("0.00")

    score = Decimal(str(SequenceMatcher(None, texto_detalle, texto_producto).ratio()))

    tokens_detalle = set(obtener_tokens_almacen(texto_detalle))
    tokens_producto = set(obtener_tokens_almacen(texto_producto))

    if tokens_detalle:
        coincidencias = tokens_detalle.intersection(tokens_producto)
        porcentaje_tokens = Decimal(len(coincidencias)) / Decimal(len(tokens_detalle))
        score += porcentaje_tokens * Decimal("0.35")

    detalle_marca = ""
    detalle_modelo = ""

    if detalle.producto_cotizable:
        detalle_marca = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "marca", "")
        )
        detalle_modelo = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "modelo", "")
        )

    producto_marca = normalizar_texto_almacen(producto.marca)
    producto_modelo = normalizar_texto_almacen(producto.modelo)
    producto_codigo = normalizar_texto_almacen(producto.codigo)

    if detalle_modelo and producto_modelo and detalle_modelo == producto_modelo:
        score += Decimal("0.35")

    if detalle_marca and producto_marca and detalle_marca == producto_marca:
        score += Decimal("0.20")

    if producto_modelo and producto_modelo in texto_detalle:
        score += Decimal("0.25")

    if producto_marca and producto_marca in texto_detalle:
        score += Decimal("0.15")

    if producto_codigo and producto_codigo in texto_detalle:
        score += Decimal("0.30")

    if texto_producto in texto_detalle or texto_detalle in texto_producto:
        score += Decimal("0.20")

    if score > Decimal("1.00"):
        score = Decimal("1.00")

    return score.quantize(Decimal("0.01"))


def buscar_candidatos_almacen_para_detalle(detalle):
    productos = ProductoAlmacen.objects.select_related(
        "categoria",
        "unidad",
        "ubicacion_predeterminada",
    ).filter(activo=True)

    candidatos = []

    for producto in productos:
        score = calcular_score_producto_para_detalle(detalle, producto)

        if score >= Decimal("0.35"):
            candidatos.append(
                {
                    "producto": producto,
                    "score": score,
                    "stock": producto.stock_disponible,
                }
            )

    candidatos.sort(
        key=lambda item: (
            item["score"],
            item["stock"],
        ),
        reverse=True,
    )

    return candidatos


def crear_sugerencias_toma(validacion, producto, cantidad_requerida, tipo_sugerencia):
    SugerenciaTomaExistenciaRequisicion.objects.filter(
        validacion=validacion,
        tipo_sugerencia=tipo_sugerencia,
    ).delete()

    cantidad_pendiente = cantidad_requerida
    cantidad_cubierta = Decimal("0.00")
    cantidad_disponible_total = Decimal("0.00")

    existencias = (
        ExistenciaAlmacen.objects.select_related(
            "producto",
            "ubicacion",
            "ubicacion__almacen",
        )
        .filter(
            producto=producto,
            activo=True,
            cantidad_disponible__gt=0,
        )
        .order_by(
            "ubicacion__almacen__empresa",
            "ubicacion__almacen__nombre",
            "ubicacion__nombre",
        )
    )

    for existencia in existencias:
        disponible = existencia.cantidad_disponible or Decimal("0.00")
        cantidad_disponible_total += disponible

        if cantidad_pendiente <= Decimal("0.00"):
            cantidad_tomar = Decimal("0.00")
        else:
            cantidad_tomar = min(disponible, cantidad_pendiente)

        cantidad_despues = disponible - cantidad_tomar

        if cantidad_tomar > Decimal("0.00"):
            SugerenciaTomaExistenciaRequisicion.objects.create(
                validacion=validacion,
                existencia=existencia,
                tipo_sugerencia=tipo_sugerencia,
                cantidad_disponible_antes=disponible,
                cantidad_sugerida_tomar=cantidad_tomar,
                cantidad_disponible_despues=cantidad_despues,
            )

            cantidad_cubierta += cantidad_tomar
            cantidad_pendiente -= cantidad_tomar

    return cantidad_disponible_total, cantidad_cubierta


def limpiar_sugerencias_validacion(validacion):
    validacion.sugerencias_toma.all().delete()


def aplicar_prevalidacion_automatica_detalle(detalle):
    validacion = detalle.validacion_almacen

    # Si ya fue editada manualmente por el almacenista, no se pisa.
    if validacion.validado_por and not validacion.prevalidado_automaticamente:
        return validacion

    limpiar_sugerencias_validacion(validacion)

    cantidad_requerida = detalle.cantidad_requerida or Decimal("0.00")

    producto_relacionado = None

    if detalle.producto_cotizable:
        producto_relacionado = getattr(
            detalle.producto_cotizable,
            "producto_almacen_relacionado",
            None,
        )

        if producto_relacionado and not producto_relacionado.activo:
            producto_relacionado = None

    candidatos = buscar_candidatos_almacen_para_detalle(detalle)

    producto_exacto = producto_relacionado
    alternativas = []

    for candidato in candidatos:
        producto = candidato["producto"]
        score = candidato["score"]

        if producto_relacionado and producto.pk == producto_relacionado.pk:
            continue

        if score >= Decimal("0.90") and producto_exacto is None:
            producto_exacto = producto
        elif score >= Decimal("0.45"):
            alternativas.append(producto)

    validacion.cantidad_requerida = cantidad_requerida
    validacion.producto_exacto = None
    validacion.producto_alternativo = None
    validacion.cantidad_disponible_exacta = Decimal("0.00")
    validacion.cantidad_disponible_alternativa = Decimal("0.00")
    validacion.cantidad_cubierta = Decimal("0.00")
    validacion.producto_requiere_alta = False
    validacion.requiere_decision_ventas = False
    validacion.prevalidado_automaticamente = True
    validacion.validado_por = None

    if producto_exacto:
        disponible_total, cubierta = crear_sugerencias_toma(
            validacion=validacion,
            producto=producto_exacto,
            cantidad_requerida=cantidad_requerida,
            tipo_sugerencia=SugerenciaTomaExistenciaRequisicion.TipoSugerencia.EXACTO,
        )

        validacion.producto_exacto = producto_exacto
        validacion.cantidad_disponible_exacta = disponible_total
        validacion.cantidad_cubierta = cubierta

        if disponible_total >= cantidad_requerida:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
            )

            if producto_relacionado:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto relacionado directamente entre Ventas y Almacén "
                    "con existencia suficiente. La tabla de ubicaciones muestra de dónde "
                    "se puede tomar y cuánto quedaría disponible."
                )
            else:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto exacto en almacén con existencia suficiente. "
                    "La tabla de ubicaciones muestra de dónde se puede tomar y cuánto quedaría disponible."
                )

        elif disponible_total > Decimal("0.00"):
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
            )

            if producto_relacionado:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto relacionado directamente entre Ventas y Almacén, "
                    "pero la existencia disponible no cubre la cantidad requerida. "
                    "Se debe abastecer la cantidad faltante."
                )
            else:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto exacto en almacén, pero la existencia disponible no cubre "
                    "la cantidad requerida. Se debe abastecer la cantidad faltante."
                )

        else:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )

            if producto_relacionado:
                validacion.mensaje_autovalidacion = (
                    "El producto relacionado directamente entre Ventas y Almacén existe, "
                    "pero no tiene existencia disponible. Se debe solicitar abastecimiento."
                )
            else:
                validacion.mensaje_autovalidacion = (
                    "El producto parece estar dado de alta en almacén, pero no tiene existencia disponible. "
                    "Se debe solicitar abastecimiento."
                )

    elif alternativas:
        alternativa_con_stock = None
        alternativa_sin_stock = alternativas[0]

        for producto in alternativas:
            if producto.stock_disponible > Decimal("0.00"):
                alternativa_con_stock = producto
                break

        if alternativa_con_stock:
            disponible_total, cubierta = crear_sugerencias_toma(
                validacion=validacion,
                producto=alternativa_con_stock,
                cantidad_requerida=cantidad_requerida,
                tipo_sugerencia=SugerenciaTomaExistenciaRequisicion.TipoSugerencia.ALTERNATIVA,
            )

            validacion.producto_alternativo = alternativa_con_stock
            validacion.cantidad_disponible_alternativa = disponible_total
            validacion.cantidad_cubierta = cubierta
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            )
            validacion.requiere_decision_ventas = True
            validacion.mensaje_autovalidacion = (
                "No se encontró producto exacto con coincidencia suficiente, pero se encontró "
                "un producto parecido con existencia. Ventas/Proyectos debe decidir si acepta la alternativa."
            )

        else:
            validacion.producto_alternativo = alternativa_sin_stock
            validacion.cantidad_disponible_alternativa = Decimal("0.00")
            validacion.cantidad_cubierta = Decimal("0.00")
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )
            validacion.mensaje_autovalidacion = (
                "Se encontraron productos parecidos dados de alta, pero ninguno tiene existencia disponible. "
                "Se debe abastecer o comprar el material requerido."
            )

    else:
        validacion.estado = ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        validacion.producto_requiere_alta = True
        validacion.cantidad_cubierta = Decimal("0.00")
        validacion.mensaje_autovalidacion = (
            "No se encontró producto exacto ni producto parecido dado de alta en almacén. "
            "Puede tratarse de una primera compra; se recomienda dar de alta el producto y enviarlo a Compras."
        )

    validacion.observaciones_almacen = validacion.mensaje_autovalidacion
    validacion.save()

    return validacion


def prevalidar_requisicion_automaticamente(requisicion):
    detalles = obtener_o_crear_validaciones_requisicion(requisicion)

    for detalle in detalles:
        aplicar_prevalidacion_automatica_detalle(detalle)

    actualizar_estado_requisicion_por_validaciones(requisicion)

    return detalles


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def almacen_index(request):
    total_pendientes = RequisicionMaterialVenta.objects.filter(
        activo=True,
        estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
    ).count()

    context = {
        "total_pendientes": total_pendientes,
    }

    return render(request, "almacen/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def requisiciones_pendientes(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()

    estados_visibles_almacen = [
        RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN,
        RequisicionMaterialVenta.EstadoRequisicion.CON_FALTANTES,
        RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES,
        RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
        RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
    ]

    requisiciones = (
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        )
        .filter(
            activo=True,
            estado__in=estados_visibles_almacen,
        )
        .order_by(
            "-fecha_envio_almacen",
            "-fecha_generacion",
            "-creado_en",
        )
    )

    if estado:
        requisiciones = requisiciones.filter(estado=estado)

    if q:
        requisiciones = requisiciones.filter(
            Q(folio__icontains=q)
            | Q(cotizacion__folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(expediente__folio__icontains=q)
            | Q(cotizacion__asunto__icontains=q)
        )

    context = {
        "requisiciones": requisiciones,
        "q": q,
        "estado": estado,
        "estados_requisicion": RequisicionMaterialVenta.EstadoRequisicion.choices,
    }

    return render(request, "almacen/requisiciones_pendientes.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def productos_index(request):
    q = request.GET.get("q", "").strip()

    productos = (
        ProductoAlmacen.objects.select_related(
            "categoria",
            "unidad",
            "ubicacion_predeterminada",
        )
        .filter(activo=True)
        .order_by("nombre")
    )

    if q:
        productos = productos.filter(
            Q(codigo__icontains=q)
            | Q(nombre__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(numero_parte__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(categoria__nombre__icontains=q)
        )

    context = {
        "productos": productos,
        "q": q,
    }

    return render(request, "almacen/productos/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "crear")
def producto_create(request):
    if request.method == "POST":
        form = ProductoAlmacenForm(request.POST, request.FILES)

        if form.is_valid():
            producto = form.save(commit=False)
            producto.creado_por = request.user
            producto.actualizado_por = request.user
            producto.save()

            messages.success(request, "Producto de almacén registrado correctamente.")
            return redirect("almacen:productos")
    else:
        form = ProductoAlmacenForm()

    context = {
        "form": form,
        "titulo": "Nuevo producto de almacén",
        "accion": "Crear producto",
    }

    return render(request, "almacen/productos/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def producto_update(request, pk):
    producto = get_object_or_404(
        ProductoAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = ProductoAlmacenForm(request.POST, request.FILES, instance=producto)

        if form.is_valid():
            producto = form.save(commit=False)
            producto.actualizado_por = request.user
            producto.save()

            messages.success(request, "Producto de almacén actualizado correctamente.")
            return redirect("almacen:productos")
    else:
        form = ProductoAlmacenForm(instance=producto)

    context = {
        "form": form,
        "producto": producto,
        "titulo": "Editar producto de almacén",
        "accion": "Actualizar producto",
    }

    return render(request, "almacen/productos/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def ubicaciones_index(request):
    q = request.GET.get("q", "").strip()

    ubicaciones = UbicacionAlmacen.objects.filter(activo=True).order_by("nombre")

    if q:
        ubicaciones = ubicaciones.filter(
            Q(nombre__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(tipo_ubicacion__icontains=q)
        )

    context = {
        "ubicaciones": ubicaciones,
        "q": q,
    }

    return render(request, "almacen/ubicaciones/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "crear")
def ubicacion_create(request):
    if request.method == "POST":
        form = UbicacionAlmacenForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(request, "Ubicación registrada correctamente.")
            return redirect("almacen:ubicaciones")
    else:
        form = UbicacionAlmacenForm()

    context = {
        "form": form,
        "titulo": "Nueva ubicación",
        "accion": "Crear ubicación",
    }

    return render(request, "almacen/ubicaciones/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def ubicacion_update(request, pk):
    ubicacion = get_object_or_404(
        UbicacionAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = UbicacionAlmacenForm(request.POST, instance=ubicacion)

        if form.is_valid():
            form.save()

            messages.success(request, "Ubicación actualizada correctamente.")
            return redirect("almacen:ubicaciones")
    else:
        form = UbicacionAlmacenForm(instance=ubicacion)

    context = {
        "form": form,
        "ubicacion": ubicacion,
        "titulo": "Editar ubicación",
        "accion": "Actualizar ubicación",
    }

    return render(request, "almacen/ubicaciones/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def existencias_index(request):
    q = request.GET.get("q", "").strip()

    existencias = (
        ExistenciaAlmacen.objects.select_related(
            "producto",
            "ubicacion",
        )
        .filter(activo=True)
        .order_by("producto__nombre", "ubicacion__nombre")
    )

    if q:
        existencias = existencias.filter(
            Q(producto__codigo__icontains=q)
            | Q(producto__nombre__icontains=q)
            | Q(producto__marca__icontains=q)
            | Q(producto__modelo__icontains=q)
            | Q(ubicacion__nombre__icontains=q)
        )

    context = {
        "existencias": existencias,
        "q": q,
    }

    return render(request, "almacen/existencias/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "crear")
def existencia_create(request):
    if request.method == "POST":
        form = ExistenciaAlmacenForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(request, "Existencia registrada correctamente.")
            return redirect("almacen:existencias")
    else:
        form = ExistenciaAlmacenForm()

    context = {
        "form": form,
        "titulo": "Nueva existencia",
        "accion": "Crear existencia",
    }

    return render(request, "almacen/existencias/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def existencia_update(request, pk):
    existencia = get_object_or_404(
        ExistenciaAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = ExistenciaAlmacenForm(request.POST, instance=existencia)

        if form.is_valid():
            form.save()

            messages.success(request, "Existencia actualizada correctamente.")
            return redirect("almacen:existencias")
    else:
        form = ExistenciaAlmacenForm(instance=existencia)

    context = {
        "form": form,
        "existencia": existencia,
        "titulo": "Editar existencia",
        "accion": "Actualizar existencia",
    }

    return render(request, "almacen/existencias/form.html", context)


def limpiar_decimal_almacen(valor, default=Decimal("0.00")):
    if valor in [None, ""]:
        return default

    try:
        return Decimal(str(valor).replace(",", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return default


def obtener_stock_producto(producto):
    if not producto:
        return Decimal("0.00")

    return producto.stock_disponible or Decimal("0.00")


def obtener_o_crear_validaciones_requisicion(requisicion):
    detalles = requisicion.detalles.filter(activo=True).order_by("partida", "id")

    for detalle in detalles:
        ValidacionRequisicionAlmacen.objects.get_or_create(
            requisicion=requisicion,
            detalle_requisicion=detalle,
            defaults={
                "estado": ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR,
            },
        )

    return detalles


def actualizar_estado_requisicion_por_validaciones(requisicion):
    detalles = requisicion.detalles.filter(activo=True)
    total_detalles = detalles.count()

    validaciones = ValidacionRequisicionAlmacen.objects.filter(
        requisicion=requisicion,
        detalle_requisicion__activo=True,
    )

    if total_detalles == 0 or validaciones.count() < total_detalles:
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN
        requisicion.save(update_fields=["estado", "actualizado_en"])
        return

    estados = list(validaciones.values_list("estado", flat=True))

    if ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA in estados:
        requisicion.estado = (
            RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES
        )

    elif any(
        estado in estados
        for estado in [
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL,
            ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO,
            ValidacionRequisicionAlmacen.EstadoValidacion.ENVIAR_A_COMPRAS,
        ]
    ):
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.CON_FALTANTES

    elif all(
        estado == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
        for estado in estados
    ):
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.COMPLETA

    else:
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN

    requisicion.save(update_fields=["estado", "actualizado_en"])


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def validar_requisicion(request, pk):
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

    detalles = prevalidar_requisicion_automaticamente(requisicion)

    validaciones = (
        ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
            "producto_exacto__unidad",
            "producto_alternativo__unidad",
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
            validacion.disponible_visual = Decimal("0.00")

    context = {
        "requisicion": requisicion,
        "validaciones": validaciones,
    }

    return render(request, "almacen/requisiciones/validar_requisicion.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def validar_requisicion_detalle(request, pk, validacion_pk):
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

    validacion = get_object_or_404(
        ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
        ).prefetch_related(
            "sugerencias_toma",
            "sugerencias_toma__existencia",
            "sugerencias_toma__existencia__producto",
            "sugerencias_toma__existencia__ubicacion",
            "sugerencias_toma__existencia__ubicacion__almacen",
        ),
        pk=validacion_pk,
        requisicion=requisicion,
    )

    detalle = validacion.detalle_requisicion
    detalle.validacion_precalculada = validacion

    productos_almacen = (
        ProductoAlmacen.objects.select_related(
            "categoria",
            "unidad",
            "ubicacion_predeterminada",
        )
        .filter(activo=True)
        .order_by("nombre")
    )

    if request.method == "POST":
        estado = request.POST.get(f"estado_{detalle.pk}", "").strip()
        producto_exacto_id = request.POST.get(
            f"producto_exacto_{detalle.pk}", ""
        ).strip()
        producto_alternativo_id = request.POST.get(
            f"producto_alternativo_{detalle.pk}", ""
        ).strip()

        cantidad_disponible_exacta = limpiar_decimal_almacen(
            request.POST.get(f"cantidad_disponible_exacta_{detalle.pk}")
        )

        cantidad_disponible_alternativa = limpiar_decimal_almacen(
            request.POST.get(f"cantidad_disponible_alternativa_{detalle.pk}")
        )

        cantidad_cubierta = limpiar_decimal_almacen(
            request.POST.get(f"cantidad_cubierta_{detalle.pk}")
        )

        observaciones_almacen = request.POST.get(
            f"observaciones_almacen_{detalle.pk}", ""
        ).strip()

        producto_exacto = None
        producto_alternativo = None

        if producto_exacto_id:
            producto_exacto = ProductoAlmacen.objects.filter(
                pk=producto_exacto_id,
                activo=True,
            ).first()

        if producto_alternativo_id:
            producto_alternativo = ProductoAlmacen.objects.filter(
                pk=producto_alternativo_id,
                activo=True,
            ).first()

        if estado not in dict(ValidacionRequisicionAlmacen.EstadoValidacion.choices):
            estado = ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR

        validacion.estado = estado
        validacion.producto_exacto = producto_exacto
        validacion.producto_alternativo = producto_alternativo
        validacion.cantidad_requerida = detalle.cantidad_requerida or Decimal("0.00")
        validacion.cantidad_disponible_exacta = cantidad_disponible_exacta
        validacion.cantidad_disponible_alternativa = cantidad_disponible_alternativa
        validacion.cantidad_cubierta = cantidad_cubierta
        validacion.observaciones_almacen = observaciones_almacen or None
        validacion.validado_por = request.user
        validacion.prevalidado_automaticamente = False
        validacion.producto_requiere_alta = (
            estado == ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        )
        validacion.requiere_decision_ventas = (
            estado
            == ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
        )
        validacion.save()

        actualizar_estado_requisicion_por_validaciones(requisicion)

        messages.success(
            request,
            f"Se actualizó la partida {detalle.partida} de la requisición {requisicion.folio}.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    context = {
        "requisicion": requisicion,
        "detalles": [detalle],
        "productos_almacen": productos_almacen,
        "estados_validacion": ValidacionRequisicionAlmacen.EstadoValidacion.choices,
    }

    return render(
        request, "almacen/requisiciones/validar_requisicion_detalle.html", context
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def recalcular_validacion_requisicion(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
        ),
        pk=pk,
        activo=True,
    )

    if request.method != "POST":
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    if requisicion.resultado_almacen_enviado:
        messages.warning(
            request,
            "Esta requisición ya fue enviada a Ventas. Para evitar inconsistencias, no se puede recalcular automáticamente después del envío.",
        )
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    prevalidar_requisicion_automaticamente(requisicion)

    messages.success(
        request,
        "Validación automática recalculada correctamente. Se respetaron las partidas editadas manualmente.",
    )

    return redirect(
        f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
    )

@login_required
@permiso_modulo_required("ALMACEN", "editar")
def finalizar_validacion_requisicion(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta,
        pk=pk,
        activo=True,
    )

    if request.method != "POST":
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    validaciones = ValidacionRequisicionAlmacen.objects.filter(
        requisicion=requisicion,
        detalle_requisicion__activo=True,
    )

    pendientes = validaciones.filter(
        estado=ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR
    ).exists()

    if pendientes:
        messages.error(
            request,
            "No puedes enviar a Ventas porque todavía hay partidas pendientes de validar.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    actualizar_estado_requisicion_por_validaciones(requisicion)
    
    requisicion.resultado_almacen_enviado = True
    requisicion.fecha_resultado_almacen_enviado = timezone.now()
    requisicion.resultado_almacen_enviado_por = request.user
    requisicion.ventas_reviso_resultado_almacen = False
    requisicion.fecha_revision_resultado_ventas = None
    requisicion.resultado_ventas_revisado_por = None

    observacion = f"Validación de existencia enviada a Ventas por {request.user.get_full_name() or request.user.username}."

    if requisicion.observaciones:
        requisicion.observaciones = f"{requisicion.observaciones}\n{observacion}"
    else:
        requisicion.observaciones = observacion

    requisicion.save(update_fields=[
        'estado',
        'observaciones',
        'resultado_almacen_enviado',
        'fecha_resultado_almacen_enviado',
        'resultado_almacen_enviado_por',
        'ventas_reviso_resultado_almacen',
        'fecha_revision_resultado_ventas',
        'resultado_ventas_revisado_por',
        'actualizado_en',
    ])
    messages.success(
        request,
        f"La validación de la requisición {requisicion.folio} fue enviada a Ventas.",
    )

    return redirect("almacen:requisiciones_pendientes")


def normalizar_texto_almacen(texto):
    if not texto:
        return ""

    texto = str(texto).lower().strip()

    texto = "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caracter) != "Mn"
    )

    reemplazos = {
        "-": " ",
        "_": " ",
        "/": " ",
        ".": " ",
        ",": " ",
        "  ": " ",
    }

    for viejo, nuevo in reemplazos.items():
        texto = texto.replace(viejo, nuevo)

    return " ".join(texto.split())


def obtener_texto_busqueda_detalle(detalle):
    partes = [
        detalle.descripcion,
        detalle.tipo,
        detalle.unidad,
    ]

    if detalle.producto_cotizable:
        partes.extend(
            [
                detalle.producto_cotizable.nombre,
                detalle.producto_cotizable.descripcion_cotizacion,
                detalle.producto_cotizable.marca,
                detalle.producto_cotizable.modelo,
            ]
        )

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def obtener_texto_busqueda_producto_almacen(producto):
    partes = [
        producto.codigo,
        producto.sku,
        producto.codigo_barras,
        producto.nombre,
        producto.descripcion,
        producto.marca,
        producto.modelo,
        producto.numero_parte,
        producto.categoria.nombre if producto.categoria else "",
        producto.unidad.nombre if producto.unidad else "",
    ]

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def calcular_similitud_texto(texto_a, texto_b):
    if not texto_a or not texto_b:
        return 0

    return SequenceMatcher(None, texto_a, texto_b).ratio()


def calcular_score_producto_para_detalle(detalle, producto):
    texto_detalle = obtener_texto_busqueda_detalle(detalle)
    texto_producto = obtener_texto_busqueda_producto_almacen(producto)

    descripcion_detalle = normalizar_texto_almacen(detalle.descripcion)
    nombre_producto = normalizar_texto_almacen(producto.nombre)

    nombre_catalogo_ventas = ""
    marca_catalogo_ventas = ""
    modelo_catalogo_ventas = ""

    if detalle.producto_cotizable:
        nombre_catalogo_ventas = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "nombre", "")
        )
        marca_catalogo_ventas = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "marca", "")
        )
        modelo_catalogo_ventas = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "modelo", "")
        )

    marca_producto = normalizar_texto_almacen(producto.marca)
    modelo_producto = normalizar_texto_almacen(producto.modelo)
    codigo_producto = normalizar_texto_almacen(producto.codigo)
    numero_parte_producto = normalizar_texto_almacen(producto.numero_parte)

    # 1. Coincidencia exacta por descripción de la requisición vs nombre de almacén.
    if (
        descripcion_detalle
        and nombre_producto
        and descripcion_detalle == nombre_producto
    ):
        return Decimal("1.00")

    # 2. Coincidencia exacta por catálogo de ventas vs nombre de almacén.
    if (
        nombre_catalogo_ventas
        and nombre_producto
        and nombre_catalogo_ventas == nombre_producto
    ):
        return Decimal("1.00")

    # 3. Si el nombre de almacén está contenido completo en lo solicitado.
    if nombre_producto and nombre_producto in texto_detalle:
        return Decimal("0.95")

    # 4. Si lo solicitado está contenido completo en el nombre del producto.
    if descripcion_detalle and descripcion_detalle in nombre_producto:
        return Decimal("0.95")

    if not texto_detalle or not texto_producto:
        return Decimal("0.00")

    score = Decimal(str(SequenceMatcher(None, texto_detalle, texto_producto).ratio()))

    tokens_detalle = set(obtener_tokens_almacen(texto_detalle))
    tokens_producto = set(obtener_tokens_almacen(nombre_producto))

    if tokens_detalle:
        coincidencias = tokens_detalle.intersection(tokens_producto)
        porcentaje_tokens = Decimal(len(coincidencias)) / Decimal(len(tokens_detalle))

        # Si todos los tokens importantes del detalle están en el nombre del producto,
        # lo tratamos como coincidencia fuerte.
        if porcentaje_tokens >= Decimal("0.90"):
            score += Decimal("0.45")
        else:
            score += porcentaje_tokens * Decimal("0.35")

    if (
        modelo_catalogo_ventas
        and modelo_producto
        and modelo_catalogo_ventas == modelo_producto
    ):
        score += Decimal("0.35")

    if (
        marca_catalogo_ventas
        and marca_producto
        and marca_catalogo_ventas == marca_producto
    ):
        score += Decimal("0.20")

    if modelo_producto and modelo_producto in texto_detalle:
        score += Decimal("0.25")

    if marca_producto and marca_producto in texto_detalle:
        score += Decimal("0.15")

    if codigo_producto and codigo_producto in texto_detalle:
        score += Decimal("0.30")

    if numero_parte_producto and numero_parte_producto in texto_detalle:
        score += Decimal("0.30")

    if score > Decimal("1.00"):
        score = Decimal("1.00")

    return score.quantize(Decimal("0.01"))


def buscar_producto_exacto_y_alternativas(detalle, productos_almacen):
    candidatos = []

    for producto in productos_almacen:
        score = calcular_score_producto_para_detalle(detalle, producto)

        if score > 0:
            candidatos.append(
                {
                    "producto": producto,
                    "score": score,
                    "stock": producto.stock_disponible,
                }
            )

    candidatos.sort(
        key=lambda item: (
            item["score"],
            item["stock"],
        ),
        reverse=True,
    )

    producto_exacto = None
    alternativas = []

    for candidato in candidatos:
        producto = candidato["producto"]
        score = candidato["score"]

        if score >= 0.82 and not producto_exacto:
            producto_exacto = producto
        elif score >= 0.45:
            alternativas.append(producto)

    return producto_exacto, alternativas[:5]


def autovalidar_detalle_requisicion(detalle, productos_almacen):
    validacion = detalle.validacion_almacen

    # No sobrescribir validaciones que Almacén ya editó.
    if validacion.fecha_validacion:
        return validacion

    producto_exacto, alternativas = buscar_producto_exacto_y_alternativas(
        detalle, productos_almacen
    )

    requerido = detalle.cantidad_requerida or Decimal("0.00")

    if producto_exacto:
        stock_exacto = producto_exacto.stock_disponible or Decimal("0.00")

        validacion.producto_exacto = producto_exacto
        validacion.cantidad_disponible_exacta = stock_exacto

        if stock_exacto >= requerido:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
            )
            validacion.observaciones_almacen = "Prevalidación automática: se encontró producto exacto con existencia suficiente."

        elif stock_exacto > Decimal("0.00"):
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
            )
            validacion.observaciones_almacen = "Prevalidación automática: se encontró producto exacto, pero la existencia no cubre la cantidad requerida."

        else:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )
            validacion.observaciones_almacen = "Prevalidación automática: el producto parece estar dado de alta, pero no tiene existencia disponible."

    elif alternativas:
        alternativa = None

        for producto in alternativas:
            if producto.stock_disponible > Decimal("0.00"):
                alternativa = producto
                break

        if alternativa:
            validacion.producto_alternativo = alternativa
            validacion.cantidad_disponible_alternativa = alternativa.stock_disponible
            validacion.cantidad_disponible_exacta = Decimal("0.00")
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            )
            validacion.requiere_decision_ventas = True
            validacion.observaciones_almacen = (
                "Prevalidación automática: no se encontró producto exacto disponible, "
                "pero se encontró una posible alternativa en almacén."
            )
        else:
            validacion.cantidad_disponible_exacta = Decimal("0.00")
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )
            validacion.observaciones_almacen = "Prevalidación automática: se encontraron productos parecidos, pero sin existencia disponible."

    else:
        validacion.cantidad_disponible_exacta = Decimal("0.00")
        validacion.estado = ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        validacion.observaciones_almacen = (
            "Prevalidación automática: no se encontró producto exacto ni similar dado de alta en almacén. "
            "Puede tratarse de primera compra."
        )

    validacion.save()
    return validacion


def autovalidar_requisicion_si_pendiente(requisicion, productos_almacen):
    detalles = obtener_o_crear_validaciones_requisicion(requisicion)

    for detalle in detalles:
        autovalidar_detalle_requisicion(detalle, productos_almacen)

    actualizar_estado_requisicion_por_validaciones(requisicion)

    return detalles
