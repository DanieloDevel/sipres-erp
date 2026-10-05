from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.http import require_POST

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    PreparacionServicioAlmacen,
    ProductoAlmacen,
    ValidacionRequisicionAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services import (
    ErrorProgramacionVisita,
    ErrorConclusionVisita,
    ErrorPagoPendienteServicio,
    ErrorSolicitudPreparacion,
    crear_borrador_visita_inicial,
    crear_preparacion_siguiente_visita,
    cerrar_servicio_desde_visita,
    enviar_visita_sucesiva_almacen,
    preparacion_enviada_almacen,
    programar_visita_servicio,
    registrar_conclusion_visita,
    solicitar_visita_inicial,
    vale_operativo_preparacion,
    vales_preparacion_terminados,
)
from apps.recursos_humanos.services.instaladores_service import tecnicos_instaladores_activos
from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo
from apps.ventas.models import (
    ControlAnticipoCotizacion,
    Cotizacion,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
)

from .services import (
    actualizar_estado_requisicion_por_decisiones_proyectos,
    generar_requisicion_material_desde_cotizacion,
    normalizar_decision_proyectos_anterior,
    obtener_decisiones_proyectos_permitidas,
)
from .services.consultas_operativas import consultar_conciliacion_servicio, consultar_conciliacion_visita


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_index(request):
    return render(request, "proyectos/index.html")


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_cotizaciones_aprobadas(request):
    cotizaciones = list(
        Cotizacion.objects.select_related(
            "cliente",
            "expediente",
            "enviada_proyectos_por",
            "control_anticipo",
        )
        .filter(
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            activo=True,
            fecha_envio_proyectos__isnull=False,
        )
        .order_by("-fecha_envio_proyectos")
    )
    for cotizacion in cotizaciones:
        try:
            cotizacion.requisicion_material_obj = cotizacion.requisicion_material
        except RequisicionMaterialVenta.DoesNotExist:
            cotizacion.requisicion_material_obj = None
    return render(
        request,
        "proyectos/cotizaciones/aprobadas.html",
        {"cotizaciones": cotizaciones},
    )


@login_required
@permiso_modulo_required("PROYECTOS", "crear")
@transaction.atomic
def cotizacion_generar_requisicion_material(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().select_related("cliente", "expediente"),
        pk=pk,
        estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        activo=True,
    )

    if not cotizacion.fecha_envio_proyectos:
        messages.error(
            request, "Ventas todavía no ha entregado esta cotización a Proyectos."
        )
        return redirect("proyectos:cotizaciones_aprobadas")

    if request.method == "POST":
        existente = RequisicionMaterialVenta.objects.filter(
            cotizacion=cotizacion
        ).first()
        if existente:
            messages.info(
                request,
                f"La requisición {existente.folio} ya existe; su proceso no fue reiniciado.",
            )
            return redirect("proyectos:cotizaciones_aprobadas")
        try:
            control = cotizacion.control_anticipo
        except ControlAnticipoCotizacion.DoesNotExist:
            messages.error(
                request, "Primero debes registrar el anticipo o la condición de pago."
            )
            return redirect("proyectos:cotizaciones_aprobadas")

        if control.estado not in [
            ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
            ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        ]:
            messages.error(
                request,
                "La cotización aún no tiene anticipo recibido o condición de pago autorizada.",
            )
            return redirect("proyectos:cotizaciones_aprobadas")

        requisicion, creada = generar_requisicion_material_desde_cotizacion(
            cotizacion, usuario=request.user
        )
        preparacion, _ = crear_borrador_visita_inicial(
            requisicion_id=requisicion.pk,
            usuario=request.user,
        )

        resolver_evento_flujo(
            evento="COTIZACION_ENTREGADA_PROYECTOS",
            referencia_id=cotizacion.pk,
            modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
        )
        if creada:
            messages.success(
                request,
                (
                    f"Se generó la requisición {requisicion.folio}. "
                    "Programa la visita antes de enviarla a Almacén."
                ),
            )
        else:
            messages.info(
                request,
                f"La requisición {requisicion.folio} ya existía; no se reinició su proceso.",
            )

        return redirect(
            f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
            "?embed=1&origen=proyectos_aprobadas"
        )

    return redirect("proyectos:cotizaciones_aprobadas")


@login_required
@permiso_modulo_required("PROYECTOS", "crear")
@require_POST
@transaction.atomic
def proyectos_enviar_requisicion_almacen(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_for_update().select_related(
            "cliente", "cotizacion", "expediente"
        ),
        pk=pk,
        activo=True,
    )

    if requisicion.estado != RequisicionMaterialVenta.EstadoRequisicion.GENERADA:
        messages.info(
            request,
            "La requisición ya fue enviada a Almacén; no se duplicó el envío.",
        )
        return redirect(
            f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
            "?embed=1&origen=proyectos_aprobadas"
        )

    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .prefetch_related("instaladores_programados")
        .filter(requisicion=requisicion, numero_visita=1)
        .first()
    )
    if not preparacion or not preparacion.fecha_programada:
        messages.error(request, "Programa la fecha de la visita antes de enviar a Almacén.")
        return redirect(
            f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
            "?embed=1&origen=proyectos_aprobadas"
        )

    ids_programados = set(
        preparacion.instaladores_programados.values_list("pk", flat=True)
    )
    ids_vigentes = set(
        tecnicos_instaladores_activos()
        .filter(pk__in=ids_programados)
        .values_list("pk", flat=True)
    )
    if not ids_programados or ids_programados != ids_vigentes:
        messages.error(
            request,
            "La visita debe conservar al menos un técnico activo válido antes del envío.",
        )
        return redirect(
            f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
            "?embed=1&origen=proyectos_aprobadas"
        )

    requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN
    requisicion.fecha_envio_almacen = timezone.now()
    requisicion.save(
        update_fields=["estado", "fecha_envio_almacen", "actualizado_en"]
    )

    notificar_evento_flujo(
        evento="REQUISICION_ENVIADA_ALMACEN",
        referencia_id=requisicion.pk,
        titulo="Nueva requisición de material",
        mensaje=f"{requisicion.folio} · {requisicion.cliente.nombre_comercial}",
        modulo_origen="PROYECTOS",
        modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        url_destino="/almacen/requisiciones/?embed=1",
        tab_id="almacen-requisiciones",
        tab_title="Almacén - Requisiciones",
        tab_icon="bi-box-seam",
    )

    if requisicion.expediente:
        requisicion.expediente.estado = (
            ExpedienteServicio.EstadoExpediente.PENDIENTE_VALIDACION_MATERIAL
        )
        requisicion.expediente.save(update_fields=["estado", "actualizado_en"])

    messages.success(
        request,
        f"La requisición {requisicion.folio} fue enviada a Almacén.",
    )
    return redirect(
        f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
        "?embed=1&origen=proyectos_aprobadas"
    )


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
            "instaladores_programados"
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

    return render(request, "proyectos/requisiciones/detail.html", context)


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_resultado_almacen(request, pk):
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

    # Convertimos el queryset a lista porque vamos a enriquecer
    # cada validación con información visual para Proyectos.
    validaciones = list(validaciones)

    D = ValidacionRequisicionAlmacen.DecisionProyectos
    E = ValidacionRequisicionAlmacen.EstadoValidacion

    # ============================================================
    # GRUPOS VISUALES DE PROYECTOS
    # ============================================================

    validaciones_pendientes = []
    validaciones_resueltas = []
    validaciones_disponibles = []

    # ============================================================
    # DECISIONES QUE IMPLICAN COMPRA
    # ============================================================

    decisiones_compra = {
        D.USAR_PARCIAL_Y_COMPRAR,
        D.COMPRAR_TODO,
        D.COMPRAR_SOLICITADO,
        # Compatibilidad temporal
        D.ENVIAR_A_COMPRAS,
        D.RECHAZAR_ALTERNATIVA,
    }

    # ============================================================
    # DECISIONES QUE PERMITEN PREPARAR MATERIAL DE ALMACÉN
    # ============================================================

    decisiones_preparables = {
        D.USAR_EXISTENCIA,
        D.USAR_PARCIAL_Y_COMPRAR,
        D.ACEPTAR_ALTERNATIVA,
        D.CONTINUAR_CON_DISPONIBLE,
        # Compatibilidad temporal
        D.SIN_ACCION,
    }

    # ============================================================
    # RESUMEN PARA LA NUEVA INTERFAZ
    # ============================================================

    resumen = {
        "total": len(validaciones),
        "pendientes": 0,
        "resueltas": 0,
        "disponibles": 0,
        "faltantes_almacen": 0,
        "alternativas": 0,
        "no_registradas": 0,
        "comprar": 0,
        "preparables": 0,
    }

    for validacion in validaciones:

        # ========================================================
        # DATOS AUXILIARES DEL RESULTADO DE ALMACÉN
        # ========================================================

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

        # ========================================================
        # OPCIONES QUE PROYECTOS PUEDE ELEGIR EN ESTA PARTIDA
        # ========================================================

        decisiones_permitidas = obtener_decisiones_proyectos_permitidas(validacion)

        validacion.decisiones_permitidas_ui = [
            {
                "value": decision.value,
                "label": decision.label,
            }
            for decision in decisiones_permitidas
        ]

        # ========================================================
        # DECISIÓN ACTUAL
        # ========================================================

        validacion.decision_actual_label = validacion.get_decision_proyectos_display()

        # ========================================================
        # DISPONIBLE EXACTO SIN DECISIÓN MANUAL
        #
        # Este caso se considera resoluble automáticamente.
        # En el cierre final lo convertiremos a USAR_EXISTENCIA.
        # ========================================================

        validacion.es_disponible_automatico = (
            validacion.estado == E.DISPONIBLE_EXACTO
        )

        # ========================================================
        # ¿PROYECTOS TIENE QUE TOMAR UNA DECISIÓN?
        # ========================================================

        validacion.esta_pendiente_proyectos = (
            validacion.decision_proyectos == D.PENDIENTE
            and not validacion.es_disponible_automatico
        )

        # Resultado operativo que recibirá Almacén después de que Proyectos
        # confirme. Se calcula con las mismas reglas usadas para crear la
        # preparación; no se persiste información duplicada.
        decision_operativa = normalizar_decision_proyectos_anterior(
            validacion,
            validacion.decision_proyectos,
        )
        if validacion.es_disponible_automatico:
            decision_operativa = D.USAR_EXISTENCIA

        validacion.producto_preparar_ui = None
        validacion.cantidad_preparar_ui = Decimal("0.00")
        validacion.cantidad_compra_ui = Decimal("0.00")

        if decision_operativa in {D.USAR_EXISTENCIA, D.SIN_ACCION}:
            validacion.producto_preparar_ui = validacion.producto_exacto
            validacion.cantidad_preparar_ui = validacion.cantidad_requerida
        elif decision_operativa == D.USAR_PARCIAL_Y_COMPRAR:
            validacion.producto_preparar_ui = validacion.producto_exacto
            validacion.cantidad_preparar_ui = validacion.cantidad_requerida
            validacion.cantidad_compra_ui = validacion.cantidad_a_comprar
        elif decision_operativa == D.COMPRAR_TODO:
            validacion.producto_preparar_ui = validacion.producto_exacto
            validacion.cantidad_preparar_ui = validacion.cantidad_requerida
            validacion.cantidad_compra_ui = validacion.cantidad_requerida
        elif decision_operativa == D.ACEPTAR_ALTERNATIVA:
            validacion.producto_preparar_ui = validacion.producto_alternativo
            validacion.cantidad_preparar_ui = min(
                validacion.cantidad_requerida,
                validacion.cantidad_cubierta,
            )
        elif decision_operativa in {
            D.COMPRAR_SOLICITADO,
            D.ENVIAR_A_COMPRAS,
            D.RECHAZAR_ALTERNATIVA,
        }:
            validacion.producto_preparar_ui = validacion.producto_exacto
            validacion.cantidad_preparar_ui = validacion.cantidad_requerida
            validacion.cantidad_compra_ui = validacion.cantidad_requerida
        elif decision_operativa == D.CONTINUAR_CON_DISPONIBLE:
            validacion.producto_preparar_ui = (
                validacion.producto_exacto or validacion.producto_alternativo
            )
            validacion.cantidad_preparar_ui = validacion.cantidad_cubierta

        # ========================================================
        # AGRUPAR PARA LA INTERFAZ
        # ========================================================

        if validacion.esta_pendiente_proyectos:

            validaciones_pendientes.append(validacion)

            resumen["pendientes"] += 1

        elif validacion.es_disponible_automatico:

            validaciones_disponibles.append(validacion)

            resumen["disponibles"] += 1
            resumen["resueltas"] += 1
            resumen["preparables"] += 1

        else:

            validaciones_resueltas.append(validacion)

            resumen["resueltas"] += 1

            if validacion.decision_proyectos in decisiones_compra:
                resumen["comprar"] += 1

            if validacion.decision_proyectos in decisiones_preparables:
                resumen["preparables"] += 1

        # ========================================================
        # INFORMACIÓN DEL RESULTADO ORIGINAL DE ALMACÉN
        # ========================================================

        if validacion.cantidad_a_comprar > 0:
            resumen["faltantes_almacen"] += 1

        if validacion.estado == E.ALTERNATIVA_PROPUESTA:
            resumen["alternativas"] += 1

        if validacion.estado == E.NO_REGISTRADO:
            resumen["no_registradas"] += 1

    origen = request.GET.get("origen", "").strip()

    preparacion_actual = (
        PreparacionServicioAlmacen.objects
        .filter(
            requisicion=requisicion,
        )
        .prefetch_related(
            "instaladores_programados",
        )
        .order_by(
            "-numero_visita",
            "-pk",
        )
        .first()
    )
    context = {
        "requisicion": requisicion,
        "preparacion_actual": preparacion_actual,
        # Temporalmente lo conservamos para que la pantalla
        # vieja siga funcionando mientras hacemos el rediseño.
        "validaciones": validaciones,
        "decisiones_proyectos": ValidacionRequisicionAlmacen.DecisionProyectos.choices,
        # Nueva interfaz
        "validaciones_pendientes": validaciones_pendientes,
        "validaciones_resueltas": validaciones_resueltas,
        "validaciones_disponibles": validaciones_disponibles,
        "resumen": resumen,
        "origen": origen,
    }

    return render(request, "proyectos/requisiciones/resultado_almacen.html", context)


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@transaction.atomic
def requisicion_material_decidir_validacion_proyectos(request, pk, validacion_pk):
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
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )
    if requisicion.proyectos_reviso_resultado_almacen:

        messages.warning(
            request,
            (
                "Las decisiones de esta requisición ya fueron confirmadas "
                "y no pueden modificarse desde esta pantalla."
            ),
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    decision = request.POST.get("decision_proyectos", "").strip()
    observaciones = request.POST.get("observaciones_proyectos", "").strip()

    decision = normalizar_decision_proyectos_anterior(
        validacion,
        decision,
    )

    decisiones_permitidas = obtener_decisiones_proyectos_permitidas(validacion)

    if decision not in decisiones_permitidas:

        messages.error(
            request,
            "La decisión seleccionada no corresponde con la situación actual del material.",
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    validacion.decision_proyectos = decision
    validacion.decision_proyectos_por = request.user
    validacion.fecha_decision_proyectos = timezone.now()
    validacion.observaciones_proyectos = observaciones or None

    validacion.requiere_decision_proyectos = False

    validacion.save()

    revision_completa = actualizar_estado_requisicion_por_decisiones_proyectos(
        requisicion
    )

    # ============================================================
    # GUARDAR UNA DECISIÓN NO CIERRA TODAVÍA LA REVISIÓN DE PROYECTOS
    # El cierre ocurrirá con "Confirmar decisiones".
    # ============================================================

    requisicion.proyectos_reviso_resultado_almacen = False
    requisicion.fecha_revision_resultado_proyectos = None
    requisicion.resultado_proyectos_revisado_por = None

    requisicion.save(
        update_fields=[
            "proyectos_reviso_resultado_almacen",
            "fecha_revision_resultado_proyectos",
            "resultado_proyectos_revisado_por",
            "actualizado_en",
        ]
    )

    if revision_completa:

        messages.success(
            request,
            (
                f"Se guardó la decisión de la partida "
                f"{validacion.detalle_requisicion.partida}. "
                "Todas las partidas ya están resueltas; revisa el resultado "
                "antes de confirmar las decisiones."
            ),
        )

    else:

        messages.success(
            request,
            (
                f"Se guardó la decisión de la partida "
                f"{validacion.detalle_requisicion.partida}."
            ),
        )

    return redirect(
        f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@transaction.atomic
def requisicion_material_confirmar_decisiones_proyectos(request, pk):

    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_for_update(),
        pk=pk,
        activo=True,
    )

    if request.method != "POST":
        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    # ============================================================
    # ALMACÉN DEBE HABER ENVIADO PRIMERO SU RESULTADO
    # ============================================================

    if not requisicion.resultado_almacen_enviado:

        messages.error(
            request,
            "Almacén todavía no ha enviado el resultado de esta requisición.",
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    # ============================================================
    # EVITAR CONFIRMAR DOS VECES
    # ============================================================

    if requisicion.proyectos_reviso_resultado_almacen:

        messages.info(
            request,
            "Las decisiones de esta requisición ya fueron confirmadas.",
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    validaciones = list(
        ValidacionRequisicionAlmacen.objects.select_for_update()
        .select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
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

    if not validaciones:

        messages.error(
            request,
            "La requisición no tiene validaciones de Almacén.",
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    D = ValidacionRequisicionAlmacen.DecisionProyectos
    E = ValidacionRequisicionAlmacen.EstadoValidacion

    pendientes = []

    # ============================================================
    # VALIDAR Y NORMALIZAR TODAS LAS PARTIDAS
    # ============================================================

    for validacion in validaciones:

        decision = normalizar_decision_proyectos_anterior(
            validacion,
            validacion.decision_proyectos,
        )

        # --------------------------------------------------------
        # MATERIAL EXACTO Y SUFICIENTE
        #
        # Si Proyectos no cambió nada, la acción natural es utilizar
        # la existencia reportada por Almacén.
        # --------------------------------------------------------

        if validacion.estado == E.DISPONIBLE_EXACTO and decision == D.PENDIENTE:

            decision = D.USAR_EXISTENCIA

        # --------------------------------------------------------
        # CUALQUIER OTRO PENDIENTE IMPIDE CONFIRMAR
        # --------------------------------------------------------

        elif decision == D.PENDIENTE:

            pendientes.append(str(validacion.detalle_requisicion.partida))

            continue

        # --------------------------------------------------------
        # LA DECISIÓN DEBE SER VÁLIDA PARA ESA SITUACIÓN
        # --------------------------------------------------------

        decisiones_permitidas = obtener_decisiones_proyectos_permitidas(validacion)

        if decision not in decisiones_permitidas:

            messages.error(
                request,
                (
                    f"La decisión de la partida "
                    f"{validacion.detalle_requisicion.partida} "
                    "ya no corresponde con el resultado actual de Almacén."
                ),
            )

            return redirect(
                f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
            )

        # --------------------------------------------------------
        # GUARDAR LA DECISIÓN NORMALIZADA / AUTOMÁTICA
        # --------------------------------------------------------

        ValidacionRequisicionAlmacen.objects.filter(pk=validacion.pk).update(
            decision_proyectos=decision,
            decision_proyectos_por=request.user,
            fecha_decision_proyectos=timezone.now(),
            requiere_decision_proyectos=False,
        )

    # ============================================================
    # SI FALTA ALGO, NO CERRAMOS PROYECTOS
    # ============================================================

    if pendientes:

        messages.error(
            request,
            (
                "No puedes confirmar todavía. "
                "Falta decidir la"
                + ("s" if len(pendientes) != 1 else "")
                + " partida"
                + ("s" if len(pendientes) != 1 else "")
                + f": {', '.join(pendientes)}."
            ),
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    # ============================================================
    # RECALCULAR ESTADO FINAL DE LA REQUISICIÓN
    # ============================================================

    revision_completa = actualizar_estado_requisicion_por_decisiones_proyectos(
        requisicion
    )

    if not revision_completa:

        messages.error(
            request,
            "Todavía existen partidas pendientes de resolver.",
        )

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    # ============================================================
    # CIERRE FORMAL DE PROYECTOS
    # ============================================================

    requisicion.proyectos_reviso_resultado_almacen = True
    requisicion.fecha_revision_resultado_proyectos = timezone.now()
    requisicion.resultado_proyectos_revisado_por = request.user

    requisicion.save(
        update_fields=[
            "proyectos_reviso_resultado_almacen",
            "fecha_revision_resultado_proyectos",
            "resultado_proyectos_revisado_por",
            "actualizado_en",
        ]
    )
    try:
        preparacion, preparacion_creada = solicitar_visita_inicial(
            requisicion_id=requisicion.pk,
            usuario=request.user,
        )
    except ErrorSolicitudPreparacion as exc:
        messages.error(
            request,
            str(exc),
        )
        transaction.set_rollback(True)

        return redirect(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
        )

    resolver_evento_flujo(
        evento="RESULTADO_ALMACEN_ENVIADO",
        referencia_id=requisicion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
    )
    notificar_evento_flujo(
        evento="DECISION_PROYECTOS_CONFIRMADA",
        referencia_id=requisicion.pk,
        titulo="Decisión técnica confirmada",
        mensaje=(
            f"La visita {preparacion.numero_visita} de "
            f"{requisicion.folio} fue solicitada y está lista para preparación."
        ),
        modulo_origen="PROYECTOS",
        modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        url_destino=f"/almacen/requisiciones/{requisicion.pk}/orden-preparacion/?embed=1",
        tab_id=f"almacen-preparacion-{requisicion.pk}",
        tab_title="Almacén - Preparar servicio",
        tab_icon="bi-box-arrow-in-down",
    )

    messages.success(
        request,
        (
            "Las decisiones fueron confirmadas correctamente. "
            "La visita 1 conservó su programación y quedó lista para preparación."
        ),
    )

    return redirect(
        f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
def proyectos_programar_visita(request, requisicion_pk, pk):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects
        .select_related(
            "requisicion",
            "requisicion__cliente",
            "requisicion__cotizacion",
            "requisicion__expediente",
            "programada_por",
        )
        .prefetch_related(
            "instaladores_programados",
        ),
        pk=pk,
        requisicion_id=requisicion_pk,
        requisicion__activo=True,
    )

    requisicion = preparacion.requisicion

    tecnicos = tecnicos_instaladores_activos().select_related(
        "area",
        "puesto",
    ).order_by(
        "nombre",
        "apellido_paterno",
        "apellido_materno",
    )

    site_surveys_relacionados = SiteSurveyEntrada.objects.filter(
        activo=True,
        cotizacion=requisicion.cotizacion,
    )
    if not site_surveys_relacionados.exists():
        site_surveys_relacionados = SiteSurveyEntrada.objects.filter(
            activo=True,
            expediente=requisicion.expediente,
        )
    instaladores_sugeridos_ids = set(
        SiteSurveyInstaladorAsignado.objects.filter(
            site_survey__in=site_surveys_relacionados,
            activo=True,
            trabajador__isnull=False,
        ).values_list("trabajador_id", flat=True)
    )

    if request.method == "POST":
        fecha_programada = parse_date(
            request.POST.get("fecha_programada", "").strip()
        )

        hora_texto = request.POST.get("hora_programada", "").strip()
        hora_programada = parse_time(hora_texto) if hora_texto else None

        instaladores_ids = request.POST.getlist(
            "instaladores"
        )

        observaciones = request.POST.get(
            "observaciones_programacion",
            "",
        )

        try:
            programar_visita_servicio(
                preparacion_id=preparacion.pk,
                usuario=request.user,
                fecha_programada=fecha_programada,
                hora_programada=hora_programada,
                instaladores_ids=instaladores_ids,
                observaciones=observaciones,
            )

            messages.success(
                request,
                (
                    f"La visita {preparacion.numero_visita} "
                    "fue programada correctamente."
                ),
            )

            if (
                requisicion.estado
                == RequisicionMaterialVenta.EstadoRequisicion.GENERADA
            ):
                return redirect(
                    f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
                    "?embed=1&origen=proyectos_aprobadas"
                )

            if preparacion.numero_visita > 1 and not preparacion.fecha_solicitud:
                return redirect(
                    f"{reverse('proyectos:programar_visita', args=[requisicion.pk, preparacion.pk])}"
                    "?embed=1"
                )

            return redirect(
                f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}"
                "?embed=1"
            )

        except ErrorProgramacionVisita as exc:
            messages.error(
                request,
                str(exc),
            )

    instaladores_seleccionados = set(
        preparacion.instaladores_programados.values_list(
            "pk",
            flat=True,
        )
    )

    context = {
        "preparacion": preparacion,
        "requisicion": requisicion,
        "tecnicos": tecnicos,
        "instaladores_seleccionados": instaladores_seleccionados,
        "instaladores_sugeridos_ids": instaladores_sugeridos_ids,
        "pendiente_envio_almacen": not preparacion_enviada_almacen(preparacion),
    }

    return render(
        request,
        "proyectos/visitas/programar.html",
        context,
    )


def _render_conciliacion_visita(request, pk, modo):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cliente", "requisicion__cotizacion", "requisicion__expediente"
        ),
        pk=pk,
    )
    return render(
        request,
        "proyectos/visitas/conciliacion.html",
        {
            "conciliacion": consultar_conciliacion_visita(preparacion),
            "preparacion": preparacion,
            "modo": modo,
        },
    )


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_conciliacion_visita(request, pk):
    return _render_conciliacion_visita(request, pk, "PROYECTOS")


def _render_conciliacion_servicio(request, pk, modo):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cliente", "cotizacion", "expediente"
        ),
        pk=pk,
        activo=True,
    )
    return render(
        request,
        "proyectos/servicios/conciliacion.html",
        {"acumulado": consultar_conciliacion_servicio(requisicion), "requisicion": requisicion, "modo": modo},
    )


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_conciliacion_servicio(request, pk):
    return _render_conciliacion_servicio(request, pk, "PROYECTOS")


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_resultados_almacen_index(request):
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
            "resultado_proyectos_revisado_por",
        )
        .prefetch_related(
            validaciones_prefetch,
            "preparaciones_almacen__vales_salida__conclusion_visita",
        )
        .filter(
            activo=True,
            resultado_almacen_enviado=True,
        )
        .order_by(
            "proyectos_reviso_resultado_almacen",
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
        requisiciones = requisiciones.filter(proyectos_reviso_resultado_almacen=False)

    elif seguimiento == "revisado":
        requisiciones = requisiciones.filter(proyectos_reviso_resultado_almacen=True)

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
                validacion.decision_proyectos
                == ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE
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
        requisicion.servicio_finalizado = bool(
            requisicion.expediente
            and requisicion.expediente.estado
            == ExpedienteServicio.EstadoExpediente.CERRADO
        )

        ultima_preparacion = requisicion.preparaciones_almacen.order_by(
            "-numero_visita", "-pk"
        ).first()
        requisicion.ultima_preparacion = ultima_preparacion
        requisicion.visita_borrador_proyectos = (
            ultima_preparacion
            if ultima_preparacion and not preparacion_enviada_almacen(ultima_preparacion)
            else None
        )
        ultimo_vale = (
            vale_operativo_preparacion(ultima_preparacion)
            if ultima_preparacion
            else None
        )
        requisicion.vale_operativo = ultimo_vale
        ultima_conclusion = (
            ConclusionVisitaAlmacen.objects.filter(
                vale__preparacion=ultima_preparacion,
            )
            .order_by("-pk")
            .first()
            if ultima_preparacion
            else None
        )
        requisicion.puede_definir_resultado_visita = bool(
            ultimo_vale
            and vales_preparacion_terminados(ultima_preparacion)
            and not ultima_conclusion
        )
        requisicion.puede_preparar_siguiente_visita = bool(
            ultima_conclusion
            and ultima_conclusion.resultado
            == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA
        )
        requisicion.numero_siguiente_visita = (
            ultima_preparacion.numero_visita + 1 if ultima_preparacion else 1
        )

        requisiciones_lista.append(requisicion)

    context = {
        "requisiciones": requisiciones_lista,
        "q": q,
        "seguimiento": seguimiento,
        "incidencia": incidencia,
    }

    return render(request, "proyectos/resultados_almacen/index.html", context)


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
def conclusion_visita(request, vale_id):
    vale = get_object_or_404(
        ValeSalidaAlmacen.objects.select_related(
            "preparacion__requisicion__expediente",
            "preparacion__requisicion__cliente",
            "conclusion_visita__registrada_por",
        ),
        pk=vale_id,
    )
    alerta_pago_pendiente = request.GET.get("pago_pendiente") == "1"
    if request.method == "POST":
        try:
            with transaction.atomic():
                conclusion = registrar_conclusion_visita(
                    vale.pk,
                    request.user,
                    request.POST.get("resultado"),
                    request.POST.get("observaciones"),
                    request.POST.get("pendientes"),
                    None,
                )
                resolver_evento_flujo(
                    evento="DEVOLUCION_VISITA_COMPLETA",
                    referencia_id=vale.pk,
                    modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
                )
                if conclusion.resultado == ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
                    expediente = cerrar_servicio_desde_visita(vale.pk, request.user)
                    notificar_evento_flujo(
                        evento="SERVICIO_CONCLUIDO",
                        referencia_id=expediente.pk,
                        titulo="Servicio concluido",
                        mensaje=(
                            f"{expediente.folio} terminó su ejecución y quedó cerrado."
                        ),
                        modulo_origen="PROYECTOS",
                        modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
                        tipo=NotificacionSistema.TipoNotificacion.INFO,
                        url_destino=(
                            f"{reverse('ventas:expediente_detail', args=[expediente.pk])}"
                            "?embed=1"
                        ),
                        tab_id=f"ventas-expediente-{expediente.pk}",
                        tab_title="Ventas - Servicio concluido",
                        tab_icon="bi-check2-circle",
                    )
                    messages.success(
                        request,
                        f"La visita terminó y el servicio {expediente.folio} quedó cerrado.",
                    )
                else:
                    messages.success(
                        request,
                        "La visita terminó y ya puedes preparar la siguiente visita.",
                    )
            return redirect(f"{reverse('proyectos:resultados_almacen')}?embed=1")
        except ErrorPagoPendienteServicio as error:
            alerta_pago_pendiente = True
            messages.error(request, str(error))
        except ErrorConclusionVisita as error:
            messages.error(request, str(error))
    return render(
        request,
        "proyectos/visitas/conclusion.html",
        {
            "vale": vale,
            "resultados": ConclusionVisitaAlmacen.Resultado.choices,
            "alerta_pago_pendiente": alerta_pago_pendiente,
        },
    )


@login_required
@permiso_modulo_required("PROYECTOS", "crear")
def preparar_siguiente_visita(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "expediente", "cliente", "cotizacion"
        ),
        pk=pk,
        activo=True,
    )
    if request.method == "POST":
        productos_ids = request.POST.getlist("producto_id")
        cantidades = request.POST.getlist("cantidad")
        notas = request.POST.getlist("observaciones_partida")
        partidas = [
            {
                "producto_id": producto_id,
                "cantidad": cantidades[indice] if indice < len(cantidades) else "",
                "observaciones": notas[indice] if indice < len(notas) else "",
            }
            for indice, producto_id in enumerate(productos_ids)
            if producto_id
        ]
        try:
            preparacion = crear_preparacion_siguiente_visita(
                requisicion.pk,
                request.user,
                partidas,
                request.POST.get("observaciones"),
            )
            messages.success(
                request,
                f"La visita {preparacion.numero_visita} fue creada. Ahora programa fecha y técnicos.",
            )
            return redirect(
                f"{reverse('proyectos:programar_visita', args=[requisicion.pk, preparacion.pk])}?embed=1"
            )
        except ErrorConclusionVisita as error:
            messages.error(request, str(error))

    productos = ProductoAlmacen.objects.select_related("unidad", "categoria").filter(
        activo=True
    ).exclude(tipo_control=ProductoAlmacen.TipoControl.SIN_CLASIFICAR).order_by(
        "tipo_control", "nombre"
    )
    ultima_preparacion = requisicion.preparaciones_almacen.order_by(
        "-numero_visita", "-pk"
    ).first()
    return render(
        request,
        "proyectos/visitas/preparar_siguiente.html",
        {
            "requisicion": requisicion,
            "productos": productos,
            "siguiente_numero": (ultima_preparacion.numero_visita + 1)
            if ultima_preparacion
            else 1,
        },
    )


@login_required
@permiso_modulo_required("PROYECTOS", "crear")
@require_POST
def enviar_siguiente_visita_almacen(request, pk):
    try:
        preparacion, enviada = enviar_visita_sucesiva_almacen(pk, request.user)
        if enviada:
            notificar_evento_flujo(
                evento="VISITA_ADICIONAL_SOLICITADA",
                referencia_id=preparacion.pk,
                titulo="Nueva visita enviada a Almacén",
                mensaje=(
                    f"La visita {preparacion.numero_visita} de "
                    f"{preparacion.requisicion.folio} requiere preparación de material."
                ),
                modulo_origen="PROYECTOS",
                modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
                tipo=NotificacionSistema.TipoNotificacion.ALERTA,
                url_destino=(
                    f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}"
                    "?embed=1"
                ),
                tab_id=f"almacen-visita-{preparacion.pk}",
                tab_title="Almacén - Preparar siguiente visita",
                tab_icon="bi-arrow-repeat",
            )
            messages.success(request, f"La visita {preparacion.numero_visita} fue enviada a Almacén.")
        else:
            messages.info(request, "La visita ya había sido enviada; no se duplicó la notificación.")
        return redirect(f"{reverse('proyectos:resultados_almacen')}?embed=1")
    except (ErrorSolicitudPreparacion, PreparacionServicioAlmacen.DoesNotExist) as error:
        messages.error(request, str(error))
        preparacion = get_object_or_404(PreparacionServicioAlmacen, pk=pk)
        return redirect(
            f"{reverse('proyectos:programar_visita', args=[preparacion.requisicion_id, preparacion.pk])}?embed=1"
        )


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@require_POST
def cerrar_servicio(request, vale_id):
    try:
        expediente = cerrar_servicio_desde_visita(vale_id, request.user)
        messages.success(request, f"El servicio {expediente.folio} fue cerrado correctamente.")
    except ErrorPagoPendienteServicio as error:
        messages.error(request, str(error))
        return redirect(
            f"{reverse('proyectos:conclusion_visita', args=[vale_id])}"
            "?embed=1&pago_pendiente=1"
        )
    except ErrorConclusionVisita as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('proyectos:conclusion_visita', args=[vale_id])}?embed=1")
