from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q, Sum, Exists, OuterRef
from django.core.exceptions import ValidationError, ObjectDoesNotExist
from decimal import Decimal
from django.shortcuts import get_object_or_404, redirect, render
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from uuid import uuid4

from apps.sistema.decorators import permiso_modulo_required

from .forms_paqueteria import (
    ContenidoReabastecimientoForm,
    EntregaPaqueteForm,
    EvidenciaPaqueteForm,
    PaqueteIdentificacionForm,
    PaqueteRecepcionForm,
)
from .models import AlmacenFisico, PaqueteAlmacen
from apps.compras.models import (
    AsignacionDestinoContenidoCompra,
    ConciliacionContenidoCompra,
    DestinoSolicitudCompra,
    EnvioOrdenCompra,
    RecepcionCompra,
    ConfirmacionProveedorCompra,
    OrdenCompra,
    PartidaRecepcionCompra,
)
from apps.compras.services.recepciones import registrar_recepcion_compra, envios_aplicables, _cantidad
from .services.recepcion_fisica import contexto_pedido_esperado
from .services.recepcion_guiada import es_guiada, verificar_recepcion_guiada, preparar_contenido_guiado, pendientes_preparacion_guiada
from .services.ingresos_compras import validar_compra_protegida, ErrorIngresoCompraProtegido
from .services.paqueteria import (
    ErrorPaqueteria,
    actualizar_identificacion,
    agregar_contenido_reabastecimiento,
    agregar_evidencia,
    entregar_paquete,
    ingresar_reabastecimiento,
    registrar_paquete,
)


def _detalle_url(paquete):
    return f"{reverse('almacen:paqueteria_detalle', args=[paquete.pk])}?embed=1"


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def paqueteria_index(request):
    paquetes = PaqueteAlmacen.objects.select_related(
        "almacen_receptor", "ubicacion_resguardo", "trabajador_destinatario", "orden_compra_esperada",
    ).annotate(tiene_recepcion=Exists(RecepcionCompra.objects.filter(paquete_id=OuterRef("pk"))))
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    clasificacion = request.GET.get("clasificacion", "").strip()
    if q:
        paquetes = paquetes.filter(
            Q(folio__icontains=q)
            | Q(descripcion_contenido__icontains=q)
            | Q(trabajador_destinatario__nombre__icontains=q)
            | Q(trabajador_destinatario__apellido_paterno__icontains=q)
        )
    if estado:
        paquetes = paquetes.filter(estado=estado)
    if clasificacion:
        paquetes = paquetes.filter(clasificacion=clasificacion)
    pagina = Paginator(paquetes, 25).get_page(request.GET.get("page"))

    # Lista de preavisos derivados de pedidos confirmados. No se crea un
    # PaqueteAlmacen hasta que personal autorizado registra recepción física.
    confirmaciones = list(
        ConfirmacionProveedorCompra.objects.filter(pedido_confirmado=True)
        .exclude(orden__estado=OrdenCompra.Estado.CANCELADA)
        .select_related("orden__proveedor")
        .prefetch_related("orden__partidas", "orden__envios")
        .order_by("-registrado_en")[:150]
    )
    ordenes_ids = [c.orden_id for c in confirmaciones]
    paquetes_activos_por_orden = {}
    for paquete in (
        PaqueteAlmacen.objects.filter(orden_compra_esperada_id__in=ordenes_ids)
        .exclude(estado__in=[PaqueteAlmacen.Estado.CANCELADO,
                             PaqueteAlmacen.Estado.INGRESADO_INVENTARIO,
                             PaqueteAlmacen.Estado.ENTREGADO])
        .annotate(tiene_recepcion=Exists(RecepcionCompra.objects.filter(paquete_id=OuterRef("pk"))))
        .filter(tiene_recepcion=False)
        .select_related("almacen_receptor")
        .order_by("-fecha_recepcion", "-pk")
    ):
        paquetes_activos_por_orden.setdefault(paquete.orden_compra_esperada_id, paquete)
    recepciones = {
        fila["partida_envio__partida_orden_id"]: fila
        for fila in (
            PartidaRecepcionCompra.objects.filter(recepcion__envio__orden_id__in=ordenes_ids)
            .values("partida_envio__partida_orden_id")
            .annotate(recibida=Sum("cantidad_recibida"), aceptada=Sum("cantidad_aceptada"), rechazada=Sum("cantidad_rechazada"))
        )
    }
    ids_almacen = set()
    for confirmacion in confirmaciones:
        for partida in confirmacion.orden.partidas.all():
            ids_almacen.update(
                item.get("almacen_id") for item in (partida.destino_snapshot or [])
                if isinstance(item, dict) and item.get("almacen_id")
            )
    almacenes = AlmacenFisico.objects.in_bulk(ids_almacen) if ids_almacen else {}
    proximas_entregas = []
    for confirmacion in confirmaciones:
        orden = confirmacion.orden
        pendientes = []
        incidencias = []
        for partida in orden.partidas.all():
            resumen = recepciones.get(partida.pk, {})
            recibida = resumen.get("recibida") or Decimal("0")
            aceptada = resumen.get("aceptada") or Decimal("0")
            rechazada = resumen.get("rechazada") or Decimal("0")
            falta = max(partida.cantidad - recibida, Decimal("0"))
            sin_clasificar = max(recibida - aceptada - rechazada, Decimal("0"))
            falta_aceptar = max(partida.cantidad - aceptada, Decimal("0"))
            if falta > 0:
                pendientes.append(f"{falta:g} {partida.unidad} · {partida.descripcion}")
            if rechazada > 0 or sin_clasificar > 0:
                incidencias.append({"material": partida.descripcion, "unidad": partida.unidad,
                                    "rechazada": rechazada, "sin_clasificar": sin_clasificar,
                                    "falta_aceptar": falta_aceptar})
        if not pendientes and not incidencias:
            continue
        envios = list(orden.envios.all())
        enviado = any(e.estado in (EnvioOrdenCompra.Estado.ENVIADO, EnvioOrdenCompra.Estado.ENTREGA_REPORTADA) for e in envios)
        nombres_destino = sorted({
            str(almacenes[destino["almacen_id"]])
            for partida in orden.partidas.all()
            for destino in (partida.destino_snapshot or [])
            if isinstance(destino, dict) and destino.get("almacen_id") in almacenes
        })
        proximas_entregas.append({
            "orden": orden, "confirmacion": confirmacion,
            "materiales": pendientes, "incidencias": incidencias, "almacenes": nombres_destino,
            "envio_reportado": enviado,
            "guias": [e.guia for e in envios if e.guia and e.estado != EnvioOrdenCompra.Estado.CANCELADO],
            "paquete_activo": paquetes_activos_por_orden.get(orden.pk),
        })
    proximas_entregas.sort(key=lambda x: (x["confirmacion"].entrega_estimada is None, x["confirmacion"].entrega_estimada or timezone.localdate(), x["orden"].pk))
    from apps.licitaciones.views_logistica import preavisos
    return render(request, "almacen/paqueteria/index.html", {
        "lic_preavisos": preavisos(),
        "proximas_entregas": proximas_entregas,
        "pagina": pagina, "q": q, "estado": estado, "clasificacion": clasificacion,
        "estados": PaqueteAlmacen.Estado.choices,
        "clasificaciones": PaqueteAlmacen.Clasificacion.choices,
    })


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
def paqueteria_registrar(request):
    orden = None
    if "orden_compra" in request.GET:
        orden_id = request.GET.get("orden_compra", "")
        if not orden_id.isdecimal():
            raise Http404("Pedido esperado no válido.")
        orden = get_object_or_404(
            OrdenCompra.objects.filter(confirmacion_proveedor__pedido_confirmado=True)
            .exclude(estado=OrdenCompra.Estado.CANCELADA), pk=int(orden_id),
        )
    form = PaqueteRecepcionForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        orden_contextual=orden,
    )
    if request.method == "POST" and form.is_valid():
        try:
            paquete = registrar_paquete(form=form, usuario=request.user)
        except ErrorPaqueteria as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Paquete recibido y evidencias registradas.")
            return redirect(_detalle_url(paquete))
    return render(request, "almacen/paqueteria/form.html", {
        "form": form,
        "almacen_receptor_fijo": form.almacen_receptor_fijo,
        "orden_contextual": orden,
        "contexto_pedido": form.contexto_pedido,
    })


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def paqueteria_detalle(request, pk):
    paquete = get_object_or_404(
        PaqueteAlmacen.objects.select_related(
            "almacen_receptor", "ubicacion_resguardo__almacen",
            "trabajador_destinatario__usuario", "recibido_por",
        ).prefetch_related(
            "evidencias__cargada_por", "historial__usuario",
            "contenidos_reabastecimiento__producto",
            "contenidos_reabastecimiento__ubicacion_destino__almacen",
        ), pk=pk,
    )
    envio_id = request.GET.get("envio_compra", "")
    envio_seleccionado = None
    recepcion = RecepcionCompra.objects.filter(paquete=paquete).select_related("envio__orden").prefetch_related("partidas__partida_envio__partida_orden").first()
    terminal = paquete.estado in {PaqueteAlmacen.Estado.CANCELADO, PaqueteAlmacen.Estado.INGRESADO_INVENTARIO, PaqueteAlmacen.Estado.ENTREGADO}
    envios_compra = []
    if not recepcion and not terminal:
        consulta = envios_aplicables(paquete.orden_compra_esperada_id)
        envios_compra = list(consulta if paquete.orden_compra_esperada_id else consulta[:100])
        if envio_id.isdecimal():
            envio_seleccionado = next((e for e in envios_compra if e.pk == int(envio_id)), None)
        if paquete.orden_compra_esperada_id and len(envios_compra) == 1:
            envio_seleccionado = envios_compra[0]
    recepcion_clasificada = bool(recepcion and all(
        p.cantidad_recibida == p.cantidad_aceptada + p.cantidad_rechazada for p in recepcion.partidas.all()
    ))
    recepcion_con_aceptadas = bool(recepcion and any(p.cantidad_aceptada > 0 for p in recepcion.partidas.all()))
    estado_operativo = paquete.get_estado_display()
    if not terminal and paquete.orden_compra_esperada_id:
        if recepcion:
            estado_operativo = "Recepción cuantificada; pendiente de conciliación e ingreso"
            if not recepcion_clasificada:
                estado_operativo = "Recepción histórica con cantidades sin clasificar"
            elif not recepcion_con_aceptadas:
                estado_operativo = "Material rechazado; pendiente de resolución con Compras"
        elif not envios_compra:
            estado_operativo = "Llegada registrada; pendiente de envío aplicable de Compras"
        elif not envio_seleccionado:
            estado_operativo = "Identificar envío recibido"
        else:
            estado_operativo = "Verificar material recibido"
    conciliaciones_destino = []
    if hasattr(paquete, "recepcion_compra"):
        conciliaciones = list(
            ConciliacionContenidoCompra.objects.filter(contenido__paquete=paquete)
            .select_related(
                "contenido__producto",
                "partida_recepcion__partida_envio__partida_orden__partida_solicitud",
            )
            .prefetch_related(
                "asignaciones_destino__destino__detalle_requisicion",
                "asignaciones_destino__destino__almacen_destino",
            )
            .order_by("pk")
        )
        partidas_solicitud_ids = {
            item.partida_recepcion.partida_envio.partida_orden.partida_solicitud_id
            for item in conciliaciones
        }
        destinos_por_partida = {}
        for destino in (
            DestinoSolicitudCompra.objects.filter(partida_id__in=partidas_solicitud_ids)
            .select_related("detalle_requisicion", "almacen_destino")
            .order_by("pk")
        ):
            destinos_por_partida.setdefault(destino.partida_id, []).append(destino)
        for conciliacion in conciliaciones:
            asignaciones = list(conciliacion.asignaciones_destino.all())
            total_asignado = sum(
                (item.cantidad_asignada for item in asignaciones), Decimal("0")
            )
            partida_solicitud_id = (
                conciliacion.partida_recepcion.partida_envio.partida_orden.partida_solicitud_id
            )
            conciliaciones_destino.append({
                "conciliacion": conciliacion,
                "asignaciones": asignaciones,
                "total_asignado": total_asignado,
                "pendiente": max(
                    conciliacion.cantidad_conciliada - total_asignado,
                    Decimal("0"),
                ),
                "destinos": destinos_por_partida.get(partida_solicitud_id, []),
                "clave_idempotencia": str(uuid4()),
            })

    guiada = es_guiada(paquete)
    lista_ingreso = False
    bloqueo_ingreso = ""
    if recepcion and not terminal:
        try:
            validar_compra_protegida(paquete_id=paquete.pk)
        except ErrorIngresoCompraProtegido as exc:
            bloqueo_ingreso = str(exc)
        else:
            lista_ingreso = True
            estado_operativo = "Listo para ingresar"
    # Las recepciones manuales históricas conservan una vía explícita de revisión.
    revision_legacy = bool(guiada and paquete.contenidos_reabastecimiento.exists() and not lista_ingreso and not terminal)
    plantilla = "almacen/paqueteria/detalle_guiado.html" if guiada and not (revision_legacy and request.GET.get("modo") == "revision") else "almacen/paqueteria/detalle.html"
    return render(request, plantilla, {
        "terminal": terminal,
        "lista_ingreso": lista_ingreso,
        "bloqueo_ingreso": bloqueo_ingreso,
        "revision_legacy": revision_legacy,
        "pendientes_preparacion": pendientes_preparacion_guiada(paquete, recepcion) if guiada and not terminal else [],
        "recepcion_con_aceptadas": recepcion_con_aceptadas,
        "recepcion_clasificada": recepcion_clasificada,
        "paquete": paquete,
        "contexto_pedido": contexto_pedido_esperado(paquete.orden_compra_esperada) if paquete.orden_compra_esperada_id else None,
        "envios_compra": envios_compra,
        "envio_unico": bool(paquete.orden_compra_esperada_id and envio_seleccionado and len(envios_compra) == 1),
        "envio_compra_seleccionado": envio_seleccionado,
        "recepcion_compra": recepcion,
        "estado_operativo": estado_operativo,
        "puede_iniciar_ingreso": not terminal and (
            lista_ingreso if recepcion else not paquete.orden_compra_esperada_id
        ),
        "identificacion_form": PaqueteIdentificacionForm(instance=paquete),
        "evidencia_form": EvidenciaPaqueteForm(),
        "contenido_form": ContenidoReabastecimientoForm(paquete=paquete),
        "entrega_form": EntregaPaqueteForm(initial={
            "recibido_por_nombre": paquete.trabajador_destinatario.nombre_completo
            if paquete.trabajador_destinatario_id else "",
        }),
        "conciliaciones_destino": conciliaciones_destino,
    })


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_verificar_guiada(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    try:
        accion = request.POST.get("accion")
        if accion == "preparar":
            preparar_contenido_guiado(paquete_id=pk, usuario=request.user)
            messages.success(request, "Material conciliado y listo para confirmar ingreso.")
        elif accion == "verificar":
            envio_id = request.POST.get("envio_id", "")
            if not envio_id.isdecimal():
                raise ValidationError("Identifica un envío válido.")
            envio = get_object_or_404(EnvioOrdenCompra, pk=int(envio_id), orden_id=paquete.orden_compra_esperada_id)
            ids = set(envio.partidas.values_list("pk", flat=True))
            cantidades = {}
            for clave in request.POST:
                if clave.startswith(("recibida_", "rechazada_")):
                    sufijo = clave.split("_", 1)[1]
                    if not sufijo.isdecimal() or int(sufijo) not in ids or len(request.POST.getlist(clave)) != 1:
                        raise ValidationError("La captura contiene partidas inválidas o duplicadas.")
            for item in ids:
                if f"recibida_{item}" in request.POST or f"rechazada_{item}" in request.POST:
                    cantidades[item] = (request.POST.get(f"recibida_{item}", ""), request.POST.get(f"rechazada_{item}", ""))
            _, bloqueo = verificar_recepcion_guiada(paquete_id=pk, envio_id=envio.pk, cantidades=cantidades,
                                                     usuario=request.user, observaciones=request.POST.get("observaciones", ""))
            if bloqueo:
                messages.warning(request, "Verificación guardada, sin modificar inventario. " + bloqueo)
            else:
                messages.success(request, "Verificación y conciliación completadas. Confirma el ingreso cuando estés listo.")
        else:
            raise ValidationError("Acción no válida.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    except ObjectDoesNotExist:
        messages.error(request, "Un registro del pedido ya no está disponible. Actualiza y revisa el pedido.")
    url = _detalle_url(paquete)
    envio_id = request.POST.get("envio_id", "")
    if envio_id.isdecimal():
        url += f"&envio_compra={int(envio_id)}"
    return redirect(url)


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_identificar(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    form = PaqueteIdentificacionForm(request.POST, instance=paquete)
    if form.is_valid():
        try:
            actualizar_identificacion(paquete_id=pk, form=form, usuario=request.user)
            messages.success(request, "Identificación y resguardo actualizados.")
        except ErrorPaqueteria as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Revisa los datos de identificación y resguardo.")
    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_evidencia(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    form = EvidenciaPaqueteForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            agregar_evidencia(
                paquete_id=pk, tipo=form.cleaned_data["tipo"],
                archivo=form.cleaned_data["archivo"],
                observaciones=form.cleaned_data["observaciones"], usuario=request.user,
            )
            messages.success(request, "Evidencia agregada.")
        except ErrorPaqueteria as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "La evidencia no es válida.")
    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_contenido(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    form = ContenidoReabastecimientoForm(request.POST, paquete=paquete)
    if form.is_valid():
        try:
            agregar_contenido_reabastecimiento(paquete_id=pk, form=form, usuario=request.user)
            messages.success(request, "Contenido de reabastecimiento identificado.")
        except ErrorPaqueteria as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Revisa el producto, la cantidad y la ubicación destino.")
    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "ajustar_inventario")
@require_POST
def paqueteria_ingresar_inventario(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    try:
        ingresar_reabastecimiento(paquete_id=pk, usuario=request.user)
        messages.success(request, "Material ingresado y reservado para el servicio." if paquete.clasificacion == PaqueteAlmacen.Clasificacion.SERVICIO else "Material ingresado al inventario.")
    except ErrorPaqueteria as exc:
        messages.error(request, str(exc))
    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "entregar_material")
@require_POST
def paqueteria_entregar(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    form = EntregaPaqueteForm(request.POST)
    if form.is_valid():
        try:
            entregar_paquete(paquete_id=pk, usuario=request.user, **form.cleaned_data)
            messages.success(request, "Entrega del paquete registrada.")
        except ErrorPaqueteria as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Indica quién recibe el paquete.")
    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_vincular_compra(request, pk):
    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    envio_id = request.POST.get("envio_id", "")
    if not envio_id.isdecimal():
        messages.error(request, "Selecciona un envío válido.")
        return redirect(_detalle_url(paquete))
    envio = get_object_or_404(EnvioOrdenCompra, pk=int(envio_id))
    if paquete.orden_compra_esperada_id and envio.orden_id != paquete.orden_compra_esperada_id:
        messages.error(request, "El envío no corresponde al pedido esperado al registrar la llegada.")
        return redirect(_detalle_url(paquete))
    partidas = {}
    for item in envio.partidas.all():
        try:
            recibida, aceptada, rechazada = (_cantidad(request.POST.get(f"{campo}_{item.pk}", "0"))
                                              for campo in ("recibida", "aceptada", "rechazada"))
            if recibida == 0 and (aceptada or rechazada):
                raise ValidationError("No se puede aceptar o rechazar material que no se recibió.")
            if recibida > 0:
                partidas[item.pk] = (recibida, aceptada, rechazada)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect(_detalle_url(paquete))
    try:
        registrar_recepcion_compra(envio_id=envio.pk, paquete_id=paquete.pk, partidas=partidas, usuario=request.user, observaciones=request.POST.get("observaciones", ""))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Recepción física vinculada. El inventario NO se ha modificado.")
    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_conciliar_compra(request, pk):
    from apps.compras.services.conciliaciones import conciliar_contenido_compra
    from django.core.exceptions import ObjectDoesNotExist

    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)

    try:
        contenido_id = int(request.POST.get("contenido_id", ""))
        partida_id = int(request.POST.get("partida_recepcion_id", ""))
    except (ValueError, TypeError):
        messages.error(request, "Selecciona un contenido y una partida válidos.")
        return redirect(_detalle_url(paquete))

    from apps.almacen.models import ContenidoReabastecimientoPaquete

    if not ContenidoReabastecimientoPaquete.objects.filter(
        pk=contenido_id,
        paquete=paquete,
    ).exists():
        messages.error(request, "El contenido no pertenece a este paquete.")
        return redirect(_detalle_url(paquete))

    try:
        conciliar_contenido_compra(
            partida_recepcion_id=partida_id,
            contenido_id=contenido_id,
            usuario=request.user,
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    except ObjectDoesNotExist:
        messages.error(
            request,
            "La partida o el contenido seleccionado ya no existe.",
        )
    else:
        messages.success(
            request,
            "Contenido conciliado con Compras. El inventario no se ha modificado.",
        )

    return redirect(_detalle_url(paquete))


@login_required
@permiso_modulo_required("ALMACEN", "preparar_material")
@require_POST
def paqueteria_asignar_destino(request, pk):
    from apps.compras.services.destinos_recepcion import asignar_contenido_a_destino
    from django.core.exceptions import ObjectDoesNotExist

    paquete = get_object_or_404(PaqueteAlmacen, pk=pk)
    try:
        conciliacion_id = int(request.POST.get("conciliacion_id", ""))
        destino_id = int(request.POST.get("destino_id", ""))
    except (ValueError, TypeError):
        messages.error(request, "Selecciona una conciliación y un destino válidos.")
        return redirect(_detalle_url(paquete))

    if not ConciliacionContenidoCompra.objects.filter(
        pk=conciliacion_id,
        contenido__paquete=paquete,
    ).exists():
        messages.error(request, "La conciliación no pertenece a este paquete.")
        return redirect(_detalle_url(paquete))

    try:
        _, creada = asignar_contenido_a_destino(
            conciliacion_id=conciliacion_id,
            destino_id=destino_id,
            cantidad=request.POST.get("cantidad", ""),
            usuario=request.user,
            clave_idempotencia=request.POST.get("clave_idempotencia", ""),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    except ObjectDoesNotExist:
        messages.error(request, "La conciliación o el destino ya no existe.")
    else:
        if creada:
            messages.success(request, "Cantidad asignada al destino autorizado.")
        else:
            messages.info(request, "Esta asignación ya había sido registrada.")
    return redirect(_detalle_url(paquete))
