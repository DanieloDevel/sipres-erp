import uuid
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.sistema.services.permisos_service import usuario_tiene_permiso

from .forms import PagoExternoCompraForm, SolicitudPagoCompraForm
from .models import ConfirmacionProveedorCompra, EnvioOrdenCompra, OrdenCompra, PagoExternoCompra, SolicitudAutorizacionCompra, SolicitudPagoCompra
from .services.adquisiciones import (
    confirmar_compra_y_despacho, confirmar_proveedor, crear_ordenes_desde_adjudicacion, crear_ordenes_desde_autorizacion, devolver_solicitud_pago,
    registrar_envio, registrar_pago_externo, reportar_entrega_envio, solicitar_pago,
)


def _error(exc):
    return " ".join(getattr(exc, "messages", None) or [str(exc)])


def _puede_ver_pagos_direccion(usuario):
    """El permiso específico de pagos permite consultar únicamente esta bandeja."""
    return (usuario_tiene_permiso(usuario, "DIRECCION", "ver")
            or usuario_tiene_permiso(usuario, "DIRECCION", "registrar_pago"))


@login_required
def ordenes(request):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
        raise PermissionDenied
    qs = OrdenCompra.objects.select_related("proveedor", "autorizacion", "adjudicacion").order_by("-actualizado_en")
    q, estado = request.GET.get("q", "").strip(), request.GET.get("estado", "").strip()
    if q:
        qs = qs.filter(Q(folio__icontains=q) | Q(proveedor__nombre__icontains=q) | Q(referencia_proveedor__icontains=q))
    if estado in OrdenCompra.Estado.values:
        qs = qs.filter(estado=estado)
    return render(request, "compras/adquisiciones/list.html", {
        "pagina": Paginator(qs, 25).get_page(request.GET.get("page")),
        "q": q, "estado": estado, "estados": OrdenCompra.Estado.choices,
    })


@login_required
def orden_detalle(request, pk):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
        raise PermissionDenied
    orden = get_object_or_404(OrdenCompra.objects.select_related("proveedor", "autorizacion", "adjudicacion").prefetch_related("partidas", "solicitudes_pago__pagos_reportados", "envios__partidas__partida_orden", "envios__recepciones_fisicas__paquete", "historial__actor"), pk=pk)
    comprometido = orden.solicitudes_pago.exclude(
        estado__in=[SolicitudPagoCompra.Estado.DEVUELTA, SolicitudPagoCompra.Estado.RECHAZADA],
    ).aggregate(total=Sum("importe"))["total"] or Decimal("0")
    saldo_solicitable = max(orden.total_autorizado - comprometido, Decimal("0"))
    total_enviado = total_entregado = Decimal("0")
    hay_pendiente_envio = False
    for partida in orden.partidas.all():
        partida.enviada_reportada = partida.partidas_envio.aggregate(total=Sum("cantidad_enviada"))["total"] or Decimal("0")
        partida.entregada_reportada = partida.partidas_envio.aggregate(total=Sum("cantidad_entrega_reportada"))["total"] or Decimal("0")
        partida.pendiente_reportar = partida.cantidad - partida.enviada_reportada
        partida.pendiente_entrega = partida.enviada_reportada - partida.entregada_reportada
        total_enviado += partida.enviada_reportada
        total_entregado += partida.entregada_reportada
        hay_pendiente_envio = hay_pendiente_envio or partida.pendiente_reportar > 0
    for envio in orden.envios.all():
        for partida_envio in envio.partidas.all():
            partida_envio.pendiente_entrega = (
                partida_envio.cantidad_enviada - partida_envio.cantidad_entrega_reportada
            )
    for evento in orden.historial.all():
        evento.etiqueta_accion = evento.accion.replace("_", " ").title()
    puede_editar = usuario_tiene_permiso(request.user, "COMPRAS", "editar")
    # En ALCANCE_V1 la solicitud de pago usa COMPRAS/enviar y no capta datos bancarios.
    puede_pedir = (usuario_tiene_permiso(request.user, "COMPRAS", "enviar")
                   if orden.adjudicacion_id else puede_editar)
    puede_solicitar_pago = puede_pedir and saldo_solicitable > 0 and orden.estado in {
        OrdenCompra.Estado.PREPARACION, OrdenCompra.Estado.PAGO_SOLICITADO,
    }
    confirmacion = getattr(orden, "confirmacion_proveedor", None)
    pago_reportado = PagoExternoCompra.objects.filter(solicitud_pago__orden=orden,
        estado__in=[PagoExternoCompra.Estado.REPORTADO, PagoExternoCompra.Estado.EN_VERIFICACION]).exists()
    puede_confirmar_compra = (puede_editar and pago_reportado and orden.estado != OrdenCompra.Estado.CANCELADA
        and (hay_pendiente_envio or not (confirmacion and confirmacion.pedido_confirmado)))
    return render(request, "compras/adquisiciones/detail.html", {
        "orden": orden,
        "pago_form": SolicitudPagoCompraForm(
            initial={"clave_idempotencia": uuid.uuid4()}, saldo_disponible=saldo_solicitable,
            flujo_nuevo=bool(orden.adjudicacion_id),
        ),
        "puede_editar": puede_editar, "puede_solicitar_pago": puede_solicitar_pago,
        "saldo_solicitable": saldo_solicitable, "comprometido": comprometido,
        "total_enviado": total_enviado, "total_entregado": total_entregado,
        "hay_pendiente_envio": hay_pendiente_envio, "puede_confirmar_compra": puede_confirmar_compra,
        "pago_reportado": pago_reportado,
        "puede_registrar_envio": puede_editar and hay_pendiente_envio and bool(confirmacion and confirmacion.pedido_confirmado),
    })


@login_required
@require_POST
def crear_ordenes(request, autorizacion_id):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "editar"):
        raise PermissionDenied
    try:
        ordenes_creadas, _ = crear_ordenes_desde_autorizacion(autorizacion_id=autorizacion_id, usuario=request.user, clave_idempotencia=uuid.UUID(request.POST["clave_idempotencia"]))
    except (ValidationError, ValueError, KeyError) as exc:
        messages.error(request, _error(exc))
        return redirect(f"{reverse('compras:autorizacion_detalle', args=[autorizacion_id])}?embed=1")
    messages.success(request, "Órdenes internas creadas desde la autorización vigente.")
    return redirect(f"{reverse('compras:orden_detalle', args=[ordenes_creadas[0].pk])}?embed=1")


@login_required
@require_POST
def crear_ordenes_adjudicacion(request, adjudicacion_id):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "crear"):
        raise PermissionDenied
    url = f"{reverse('compras:adjudicacion_detalle', args=[adjudicacion_id])}?embed=1"
    try:
        distribucion = {}
        for campo, valor in request.POST.items():
            if not campo.startswith("destino_"):
                continue
            partes = campo.split("_")
            if len(partes) != 3 or not all(p.isdecimal() for p in partes[1:]):
                raise ValidationError("La distribución de destinos contiene campos no válidos.")
            distribucion.setdefault(partes[1], {})[partes[2]] = valor
        ordenes, _ = crear_ordenes_desde_adjudicacion(
            adjudicacion_id=adjudicacion_id, usuario=request.user,
            clave_idempotencia=request.POST.get("clave_idempotencia"),
            distribucion_destinos=distribucion,
        )
    except (ValidationError, ValueError) as exc:
        messages.error(request, _error(exc))
        return redirect(url)
    messages.success(request, "Órdenes internas generadas desde los ganadores autorizados por Dirección.")
    return redirect(f"{reverse('compras:orden_detalle', args=[ordenes[0].pk])}?embed=1")


@login_required
@require_POST
def solicitar_pago_view(request, pk):
    orden = get_object_or_404(OrdenCompra, pk=pk)
    permiso = "enviar" if orden.adjudicacion_id else "editar"
    if not usuario_tiene_permiso(request.user, "COMPRAS", permiso):
        raise PermissionDenied
    form = SolicitudPagoCompraForm(
        request.POST, request.FILES, flujo_nuevo=bool(orden.adjudicacion_id),
    )
    if form.is_valid():
        try:
            solicitar_pago(
                orden_id=pk,
                usuario=request.user,
                importe=form.cleaned_data["importe"],
                beneficiario=form.cleaned_data.get("beneficiario"),
                datos_enmascarados=form.cleaned_data.get("datos_bancarios_enmascarados", ""),
                concepto=form.cleaned_data["concepto"],
                vencimiento=form.cleaned_data["vencimiento"],
                observaciones=form.cleaned_data["observaciones"],
                clave_idempotencia=form.cleaned_data["clave_idempotencia"],
                instrucciones_documento=form.cleaned_data["instrucciones_documento"],
            )
        except ValidationError as exc:
            messages.error(request, _error(exc))
        else:
            messages.success(request, "Solicitud de pago enviada a Dirección.")
    else:
        messages.error(request, "Revisa los datos de pago.")
    return redirect(f"{reverse('compras:orden_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def confirmar_proveedor_view(request, pk):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "editar"):
        raise PermissionDenied
    accion = request.POST.get('accion', '')
    if accion in {'confirmar_despacho', 'confirmar_sin_despacho'}:
        get_object_or_404(OrdenCompra, pk=pk)
        try:
            cantidades, saldos = {}, {}
            for campo in request.POST:
                if campo.startswith(('enviada_', 'saldo_')):
                    prefijo, _, sufijo = campo.partition('_')
                    if not sufijo.isdecimal() or len(request.POST.getlist(campo)) != 1:
                        raise ValidationError('Partida de envío inválida o duplicada.')
                    (cantidades if prefijo == 'enviada' else saldos)[int(sufijo)] = request.POST[campo]
            _, envio = confirmar_compra_y_despacho(
                orden_id=pk, usuario=request.user, despachado=accion == 'confirmar_despacho',
                cantidades=cantidades, saldos_vistos=saldos,
                numero_pedido=request.POST.get('numero_pedido'),
                entrega_estimada=request.POST.get('entrega_estimada'),
                paqueteria=request.POST.get('paqueteria', ''), guia=request.POST.get('guia', ''),
                enlace_rastreo=request.POST.get('enlace_rastreo', ''),
                observaciones=request.POST.get('observaciones', ''), evidencia=request.FILES.get('evidencia'),
            )
        except ValidationError as exc:
            messages.error(request, _error(exc))
        else:
            if envio:
                messages.success(request, 'Pedido confirmado y envío reportado. Almacén puede continuar la recepción cuando llegue el material.')
            else:
                messages.success(request, 'Pedido confirmado. Almacén recibió el preaviso; el despacho sigue pendiente.')
        return redirect(f"{reverse('compras:orden_detalle', args=[pk])}?embed=1")
    try:
        confirmar_proveedor(
            orden_id=pk, usuario=request.user,
            pago_reconocido=(request.POST.getlist("pago_reconocido")[-1] in {"1", "on"}) if "pago_reconocido" in request.POST else None,
            pedido_confirmado=(request.POST.getlist("pedido_confirmado")[-1] in {"1", "on"}) if "pedido_confirmado" in request.POST else None,
            numero_pedido=request.POST.get("numero_pedido"),
            entrega_estimada=request.POST.get("entrega_estimada") if "entrega_estimada" in request.POST else None,
            incidencia=request.POST.get("incidencia"), evidencia=request.FILES.get("evidencia"),
        )
    except ValidationError as exc:
        messages.error(request, _error(exc))
    else:
        messages.success(request, "Confirmación del proveedor registrada.")
    return redirect(f"{reverse('compras:orden_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def registrar_envio_view(request, pk):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "editar"):
        raise PermissionDenied
    orden = get_object_or_404(OrdenCompra.objects.prefetch_related("partidas"), pk=pk)
    try:
        partidas = []
        for partida in orden.partidas.all():
            enviada = Decimal(request.POST.get(f"enviada_{partida.pk}", "0"))
            entregada = Decimal(request.POST.get(f"entregada_{partida.pk}", "0"))
            if enviada > 0:
                partidas.append((partida, enviada, entregada))
        if not partidas:
            raise ValidationError("Indica al menos una cantidad enviada.")
        registrar_envio(
            orden_id=pk, usuario=request.user, estado=request.POST.get("estado", "ENVIADO"),
            partidas=partidas, paqueteria=request.POST.get("paqueteria", ""),
            guia=request.POST.get("guia", ""), enlace_rastreo=request.POST.get("enlace_rastreo", ""),
            entrega_estimada=request.POST.get("entrega_estimada") or None,
            observaciones=request.POST.get("observaciones", ""), evidencia=request.FILES.get("evidencia"),
        )
    except (ValidationError, InvalidOperation) as exc:
        messages.error(request, _error(exc))
    else:
        messages.success(request, "Envío reportado; la recepción física continúa pendiente de Almacén.")
    return redirect(f"{reverse('compras:orden_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def reportar_entrega_envio_view(request, envio_id):
    if not usuario_tiene_permiso(request.user, "COMPRAS", "editar"):
        raise PermissionDenied
    envio = get_object_or_404(
        EnvioOrdenCompra.objects.select_related("orden").prefetch_related("partidas"),
        pk=envio_id,
    )
    try:
        cantidades = {
            partida.pk: Decimal(request.POST[f"entregada_{partida.pk}"])
            for partida in envio.partidas.all()
            if f"entregada_{partida.pk}" in request.POST
        }
        if not cantidades:
            raise ValidationError("Indica las cantidades entregadas acumuladas.")
        _, actualizado = reportar_entrega_envio(
            envio_id=envio.pk, usuario=request.user, cantidades=cantidades,
        )
    except (ValidationError, InvalidOperation) as exc:
        messages.error(request, _error(exc))
    else:
        if actualizado:
            messages.success(request, "Entrega del paquete actualizada; Almacén aún debe validar la recepción física.")
        else:
            messages.info(request, "La entrega ya tenía esas cantidades; no se duplicó el historial.")
    return redirect(f"{reverse('compras:orden_detalle', args=[envio.orden_id])}?embed=1")


@login_required
def pagos_direccion(request):
    if not _puede_ver_pagos_direccion(request.user):
        raise PermissionDenied
    qs = SolicitudPagoCompra.objects.select_related("orden__proveedor", "solicitada_por").order_by("-solicitada_en")
    estado, q = request.GET.get("estado", "").strip(), request.GET.get("q", "").strip()
    if estado in SolicitudPagoCompra.Estado.values:
        qs = qs.filter(estado=estado)
    if q:
        from django.db.models import Q
        qs = qs.filter(Q(orden__folio__icontains=q) | Q(orden__proveedor__nombre__icontains=q) | Q(beneficiario__icontains=q))
    return render(request, "direccion/autorizaciones/compras/pagos_list.html", {
        "pagina": Paginator(qs, 25).get_page(request.GET.get("page")), "estados": SolicitudPagoCompra.Estado.choices,
        "estado": estado, "q": q,
    })


@login_required
def pago_direccion_detalle(request, pk):
    if not _puede_ver_pagos_direccion(request.user):
        raise PermissionDenied
    solicitud = get_object_or_404(SolicitudPagoCompra.objects.select_related(
        "orden__proveedor", "orden__autorizacion", "orden__confirmacion_proveedor",
        "solicitada_por",
    ).prefetch_related("pagos_reportados"), pk=pk)
    pagado = solicitud.pagos_reportados.exclude(estado="RECHAZADO").aggregate(total=Sum("importe"))["total"] or Decimal("0")
    saldo = max(solicitud.importe - pagado, Decimal("0"))
    puede_pagar = usuario_tiene_permiso(request.user, "DIRECCION", "registrar_pago")
    puede_registrar = puede_pagar and saldo > 0 and solicitud.estado in {
        SolicitudPagoCompra.Estado.PENDIENTE, SolicitudPagoCompra.Estado.EN_VERIFICACION,
    }
    confirmacion_proveedor = getattr(solicitud.orden, "confirmacion_proveedor", None)
    return render(request, "direccion/autorizaciones/compras/pago_detail.html", {
        "solicitud": solicitud,
        "form": PagoExternoCompraForm(saldo_disponible=saldo),
        "puede_pagar": puede_pagar, "puede_registrar": puede_registrar,
        "pagado": pagado, "saldo": saldo,
        "confirmacion_proveedor": confirmacion_proveedor,
    })


@login_required
@require_POST
def registrar_pago_view(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "registrar_pago"):
        raise PermissionDenied
    form = PagoExternoCompraForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            registrar_pago_externo(solicitud_id=pk, usuario=request.user, **form.cleaned_data)
        except ValidationError as exc:
            messages.error(request, _error(exc))
        else:
            messages.success(request, "Transferencia externa registrada; falta confirmación del proveedor.")
    else:
        messages.error(request, "Revisa el importe y comprobante.")
    return redirect(f"{reverse('direccion:solicitud_pago_compra_detalle', args=[pk])}?embed=1")


@login_required
@require_POST
def devolver_pago_view(request, pk):
    if not usuario_tiene_permiso(request.user, "DIRECCION", "registrar_pago"):
        raise PermissionDenied
    try:
        devolver_solicitud_pago(solicitud_id=pk, usuario=request.user, motivo=request.POST.get("motivo", ""))
    except ValidationError as exc:
        messages.error(request, _error(exc))
    else:
        messages.warning(request, "Solicitud devuelta a Compras.")
    return redirect(f"{reverse('direccion:solicitud_pago_compra_detalle', args=[pk])}?embed=1")


@login_required
def documento_pago(request, tipo, pk):
    if tipo == "instrucciones":
        if not (_puede_ver_pagos_direccion(request.user) or usuario_tiene_permiso(request.user, "COMPRAS", "ver")):
            raise PermissionDenied
        obj = get_object_or_404(SolicitudPagoCompra, pk=pk)
        archivo = obj.instrucciones_documento
    elif tipo == "comprobante":
        if not (_puede_ver_pagos_direccion(request.user) or usuario_tiene_permiso(request.user, "COMPRAS", "ver")):
            raise PermissionDenied
        obj = get_object_or_404(PagoExternoCompra, pk=pk)
        archivo = obj.comprobante
    elif tipo == "confirmacion":
        if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
            raise PermissionDenied
        obj = get_object_or_404(ConfirmacionProveedorCompra, pk=pk)
        archivo = obj.evidencia
    elif tipo == "envio":
        if not usuario_tiene_permiso(request.user, "COMPRAS", "ver"):
            raise PermissionDenied
        obj = get_object_or_404(EnvioOrdenCompra, pk=pk)
        archivo = obj.evidencia
    else:
        raise PermissionDenied
    if not archivo:
        raise PermissionDenied
    return FileResponse(archivo.open("rb"), as_attachment=True, filename=archivo.name.rsplit("/", 1)[-1])
