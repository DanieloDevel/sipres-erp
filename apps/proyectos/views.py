import logging
from decimal import Decimal
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.http import require_GET, require_POST

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    PreparacionServicioAlmacen,
    ProductoAlmacen,
    ValidacionRequisicionAlmacen,
    ValeSalidaAlmacen,
    SolicitudReprogramacionAlmacen,
)
from apps.almacen.services import (
    ErrorProgramacionVisita,
    ErrorConclusionVisita,
    ErrorPagoPendienteServicio,
    ErrorSolicitudPreparacion,
    crear_borrador_visita_inicial,
    crear_preparacion_siguiente_visita,
    cerrar_servicio_desde_visita,
    evaluar_reprogramacion_visita,
    enviar_visita_sucesiva_almacen,
    preparacion_enviada_almacen,
    programar_visita_servicio,
    registrar_conclusion_visita,
    solicitar_visita_inicial,
    vale_operativo_preparacion,
    vales_preparacion_terminados,
)
from apps.almacen.services.disponibilidad_personal import (
    estados_disponibilidad,
    estados_disponibilidad_personas,
    serializar_estado,
)
from apps.recursos_humanos.services.instaladores_service import (
    persona_puede_ser_responsable_tecnico,
    personas_activas_para_servicio,
    personas_responsables_tecnicos_activas,
    responsables_tecnicos_servicio_activos,
    trabajadores_activos_para_servicio,
)
from apps.recursos_humanos.models import PersonaOperativa, Trabajador
from apps.sistema.decorators import permiso_cualquier_modulo_required, permiso_modulo_required
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.auditoria_servicios import (
    registrar_evento_servicio,
    registrar_rechazo_servicio,
)
from apps.sistema.services.auditoria_ventas import estado_expediente, registrar_evento_ventas
from apps.ventas.models import (
    ControlAnticipoCotizacion,
    Cotizacion,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
    RevisionCotizacion,
    ConceptoAdicionalServicio,
)
from apps.ventas.services.adicionales import (
    registrar_servicio_adicional,
    revisar_concepto_proyectos,
    sincronizar_adicionales_conciliados,
)
from apps.ventas.services.autorizaciones import (
    aprobar_revision,
    notificar_correccion,
    notificar_revision_pendiente,
    solicitar_correccion,
)
from apps.ventas.services.activacion_operativa import operacion_habilitada
from apps.ventas.services.promocion_clientes import promover_cliente_si_corresponde

from .services import (
    actualizar_estado_requisicion_por_decisiones_proyectos,
    generar_requisicion_material_desde_cotizacion,
    normalizar_decision_proyectos_anterior,
    obtener_decisiones_proyectos_permitidas,
)
from .services.consultas_operativas import consultar_conciliacion_servicio, consultar_conciliacion_visita
from .services.cierre_postoperativo import (
    candidatos_revision_proyectos,
    decidir_revision_proyectos,
    obtener_candidato,
)


def _retorno_requisicion(request, origen, *, resultado=False):
    """Resuelve un regreso interno que el usuario realmente puede consultar."""
    destinos = {
        "almacen": (
            "ALMACEN",
            "almacen:requisiciones_pendientes",
            "Volver a requisiciones",
        ),
        "proyectos_aprobadas": (
            "PROYECTOS",
            "proyectos:cotizaciones_aprobadas",
            "Volver a cotizaciones aprobadas",
        ),
        "resultados_almacen": (
            "PROYECTOS",
            "proyectos:resultados_almacen",
            "Volver a resultados",
        ),
        "aceptadas": (
            "VENTAS",
            "ventas:cotizaciones_aceptadas",
            "Volver a cotizaciones aceptadas",
        ),
        "direccion_programacion": (
            "DIRECCION",
            "direccion:programacion_servicios",
            "Volver a programación",
        ),
    }
    destino = destinos.get(origen)
    if destino and usuario_tiene_permiso(request.user, destino[0], "ver"):
        return f"{reverse(destino[1])}?embed=1", destino[2]

    if usuario_tiene_permiso(request.user, "PROYECTOS", "ver"):
        nombre = "proyectos:resultados_almacen" if resultado else "proyectos:cotizaciones_aprobadas"
        etiqueta = "Volver a resultados" if resultado else "Volver a cotizaciones aprobadas"
        return f"{reverse(nombre)}?embed=1", etiqueta

    if usuario_tiene_permiso(request.user, "DIRECCION", "ver"):
        return (
            f"{reverse('direccion:programacion_servicios')}?embed=1",
            "Volver a programación",
        )

    # Esta vista también admite lectores de Ventas. Su regreso seguro permanece
    # dentro de ese módulo cuando no cuentan con acceso a Proyectos.
    return (
        f"{reverse('ventas:cotizaciones_aceptadas')}?embed=1",
        "Volver a cotizaciones aceptadas",
    )


# La comparación del piloto no registra eventos operativos ni datos personales.
logger_rbac_piloto = logging.getLogger(__name__)


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def proyectos_index(request):
    # El permiso heredado sigue protegiendo la vista en ambos modos.
    # El piloto está apagado por defecto incluso sin declarar la opción en settings.
    if getattr(settings, "RBAC_PILOTO_PROYECTOS_INDEX", False):
        # Importación diferida: sin bandera, ni siquiera se ejecuta el comparador.
        from apps.sistema.services.rbac_sombra import (
            EstadoComparacion,
            comparar_autorizacion,
        )

        try:
            comparacion = comparar_autorizacion(
                usuario=request.user,
                accion="PROYECTOS.MODULO.VER",
            )
            equivalente_y_permitido = (
                comparacion.estado is EstadoComparacion.EQUIVALENTE
                and comparacion.heredada.completa
                and comparacion.heredada.permitido is True
                and comparacion.nueva.completa
                and comparacion.nueva.permitido is True
            )
        except Exception:
            # Un error del comparador jamás abre una ruta alternativa de acceso.
            logger_rbac_piloto.exception(
                "RBAC piloto Proyectos: error de evaluación; acceso denegado"
            )
            return render(request, "sistema/acceso_denegado.html", status=403)

        if not equivalente_y_permitido:
            logger_rbac_piloto.warning(
                "RBAC piloto Proyectos: acceso denegado por comparación %s (%s)",
                comparacion.estado.value,
                comparacion.motivo,
            )
            return render(request, "sistema/acceso_denegado.html", status=403)

    hoy = timezone.localdate()
    autoriza = usuario_tiene_permiso(request.user, "PROYECTOS", "autorizar")
    cot = Cotizacion.objects.filter(activo=True)
    req = RequisicionMaterialVenta.objects.filter(activo=True, resultado_almacen_enviado=True)
    visitas = PreparacionServicioAlmacen.objects.filter(
        requisicion__activo=True, requisicion__cotizacion__fecha_envio_proyectos__isnull=False,
        fecha_programada__isnull=False,
    ).exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA)
    abiertas = visitas.exclude(requisicion__expediente__estado=ExpedienteServicio.EstadoExpediente.CERRADO)
    proximas = abiertas.filter(fecha_programada__gte=hoy).exclude(estado=PreparacionServicioAlmacen.Estado.ENTREGADA).exclude(vales_salida__conclusion_visita__isnull=False)
    pendientes = req.filter(proyectos_reviso_resultado_almacen=False).count()
    revisados = req.filter(proyectos_reviso_resultado_almacen=True).count()
    total = pendientes + revisados
    kpis = []
    def indicador(titulo, valor, ruta, icono, tab):
        kpis.append(dict(titulo=titulo, valor=valor, url=reverse("proyectos:" + ruta)+"?embed=1", icono=icono, tab=tab))
    if autoriza:
        indicador("Revisiones pendientes", cot.filter(estado=Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS).count(), "cotizaciones_revision", "clipboard-check", "proyectos-revision-cotizaciones")
    indicador("Cotizaciones recibidas", cot.filter(estado=Cotizacion.EstadoCotizacion.ACEPTADA, fecha_envio_proyectos__isnull=False).count(), "cotizaciones_aprobadas", "file-check", "proyectos-cotizaciones-aprobadas")
    indicador("Próximas visitas", proximas.count(), "servicios_programados", "calendar-check", "proyectos-servicios-programados")
    indicador("Resultados por revisar", pendientes, "resultados_almacen", "boxes", "proyectos-resultados-almacen")
    indicador("Adicionales pendientes", ConceptoAdicionalServicio.objects.filter(estado_proyectos=ConceptoAdicionalServicio.EstadoProyecto.PENDIENTE).count(), "adicionales_servicio", "plus-square", "proyectos-adicionales")
    return render(request, "proyectos/index.html", {"kpis": kpis, "pendientes": pendientes, "revisados": revisados, "total_resultados": total, "porcentaje": round(100*revisados/total) if total else 0, "proximas": proximas.select_related("requisicion__cliente", "requisicion__cotizacion").order_by("fecha_programada", "hora_programada", "pk")[:8]})


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
def cierres_postoperativos_index(request):
    return render(
        request,
        "proyectos/facturacion_postoperativa/index.html",
        {"candidatos": candidatos_revision_proyectos()},
    )


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
def cierre_postoperativo_detail(request, pk):
    try:
        candidato = obtener_candidato(pk)
    except Cotizacion.DoesNotExist:
        candidato = None
    if candidato is None:
        return render(request, "sistema/acceso_denegado.html", status=404)
    return render(
        request,
        "proyectos/facturacion_postoperativa/detalle.html",
        {"candidato": candidato, "es_direccion": False},
    )


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
@require_POST
def cierre_postoperativo_decidir(request, pk):
    try:
        autorizacion = decidir_revision_proyectos(
            actor=request.user,
            cotizacion_id=pk,
            decision=request.POST.get("decision"),
            observaciones=request.POST.get("observaciones", ""),
        )
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        messages.success(
            request,
            f"La revisión de Proyectos quedó {autorizacion.get_estado_proyectos_display().lower()}.",
        )
    return redirect("proyectos:cierre_postoperativo_detail", pk=pk)


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
def adicionales_servicio_index(request):
    conceptos = ConceptoAdicionalServicio.objects.select_related(
        "expediente", "cotizacion_original", "preparacion", "revisado_por"
    ).order_by("estado_proyectos", "-creado_en")
    return render(request, "proyectos/adicionales_index.html", {"conceptos": conceptos})


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@require_POST
def adicionales_sincronizar(request, preparacion_pk):
    try:
        sincronizar_adicionales_conciliados(preparacion_pk)
        messages.success(request, "Adicionales físicos conciliados y disponibles para revisión.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    return redirect("proyectos:adicionales_servicio")


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@require_POST
def servicio_adicional_registrar(request, preparacion_pk):
    try:
        registrar_servicio_adicional(
            preparacion_id=preparacion_pk, descripcion=request.POST.get("descripcion"),
            cantidad=request.POST.get("cantidad"), unidad=request.POST.get("unidad"),
            usuario=request.user,
        )
        messages.success(request, "Servicio adicional registrado para revisión de Proyectos.")
    except (ValidationError, ValueError) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    return redirect("proyectos:adicionales_servicio")


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@require_POST
def adicional_decidir(request, pk):
    revisar_concepto_proyectos(
        concepto_id=pk, enviar_ventas=request.POST.get("decision") == "ENVIAR_VENTAS",
        justificacion=request.POST.get("justificacion"), usuario=request.user,
    )
    messages.success(request, "Decisión comercial registrada sin alterar la conciliación física.")
    return redirect("proyectos:adicionales_servicio")


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
def cotizaciones_revision_index(request):
    cotizaciones = Cotizacion.objects.select_related("cliente", "expediente").filter(
        activo=True, estado=Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS
    ).order_by("-actualizado_en")
    return render(request, "ventas/cotizaciones/revision_index.html", {"cotizaciones": cotizaciones, "etapa": "Proyectos"})


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
def cotizacion_revision_detail(request, pk):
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
        "etapa": "PROYECTOS",
        "titulo_autorizacion": "Autorización de Proyectos",
        "subtitulo_autorizacion": "Revisión técnica de la cotización",
        "titulo_comentarios": "Comentarios de Proyectos",
        "texto_accion_principal": "Enviar a autorización/revisión",
        "estado_revision": Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
        "url_volver": reverse("proyectos:cotizaciones_revision"),
        "url_aprobar": reverse("proyectos:cotizacion_revision_aprobar", args=[pk]),
        "url_corregir": reverse("proyectos:cotizacion_revision_corregir", args=[pk]),
        "campo_observaciones": "observaciones",
    })


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
@require_POST
def cotizacion_revision_aprobar(request, pk):
    try:
        cotizacion = aprobar_revision(pk, RevisionCotizacion.Etapa.PROYECTOS, request.user, request.POST.get("observaciones", ""))
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        resolver_evento_flujo(evento="COTIZACION_REVISION_PROYECTOS", referencia_id=pk, modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS)
        notificar_revision_pendiente(cotizacion, RevisionCotizacion.Etapa.DIRECCION)
        messages.success(request, "Proyectos aprobó la cotización; ahora está pendiente de Dirección.")
    return redirect("proyectos:cotizacion_revision_detail", pk=pk)


@login_required
@permiso_modulo_required("PROYECTOS", "autorizar")
@require_POST
def cotizacion_revision_corregir(request, pk):
    try:
        _, correccion = solicitar_correccion(pk, RevisionCotizacion.Etapa.PROYECTOS, request.user, request.POST.get("observaciones", ""))
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        resolver_evento_flujo(evento="COTIZACION_REVISION_PROYECTOS", referencia_id=pk, modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS)
        notificar_correccion(correccion)
        messages.warning(request, "Se solicitó la corrección al cotizador responsable.")
    return redirect("proyectos:cotizacion_revision_detail", pk=pk)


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
        if not operacion_habilitada(cotizacion):
            messages.error(
                request,
                "La operación no está habilitada por anticipo o excepción de Dirección.",
            )
            return redirect("proyectos:cotizaciones_aprobadas")

        requisicion, creada = generar_requisicion_material_desde_cotizacion(
            cotizacion, usuario=request.user
        )
        preparacion, _ = crear_borrador_visita_inicial(
            requisicion_id=requisicion.pk,
            usuario=request.user,
        )
        notificar_evento_flujo(
            evento="VISITA_PENDIENTE_PROGRAMACION_DIRECCION",
            referencia_id=preparacion.pk,
            titulo="Servicio listo para programar",
            mensaje=f"Dirección debe programar la visita {preparacion.numero_visita} de {requisicion.folio}.",
            modulo_origen="PROYECTOS",
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            url_destino=reverse("direccion:programar_servicio", args=[requisicion.pk, preparacion.pk]) + "?embed=1",
            tab_id=f"direccion-programar-servicio-{preparacion.pk}",
            tab_title="Dirección - Programar servicio",
            tab_icon="bi-calendar-check",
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
                    "Dirección debe programar el servicio antes del envío a Almacén."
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
        .prefetch_related("instaladores_programados", "instaladores_operativos")
        .filter(requisicion=requisicion, numero_visita=1)
        .first()
    )
    if not preparacion or not preparacion.fecha_programada:
        messages.error(request, "Dirección debe programar la fecha del servicio antes del envío a Almacén.")
        return redirect(
            f"{reverse('proyectos:requisicion_detail', args=[requisicion.pk])}"
            "?embed=1&origen=proyectos_aprobadas"
        )

    personas_programadas = list(preparacion.instaladores_operativos.all())
    ids_programados = set(
        preparacion.instaladores_programados.filter(
            identidad_operativa__isnull=True
        ).values_list("pk", flat=True)
    )
    ids_vigentes = set(
        responsables_tecnicos_servicio_activos()
        .filter(pk__in=ids_programados)
        .values_list("pk", flat=True)
    )
    if (
        not personas_programadas and not ids_programados
    ) or ids_programados != ids_vigentes or any(
        not persona_puede_ser_responsable_tecnico(persona)
        for persona in personas_programadas
    ):
        messages.error(
            request,
            "El servicio debe conservar al menos un técnico activo válido antes del envío.",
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
@permiso_cualquier_modulo_required(
    [("PROYECTOS", "ver"), ("VENTAS", "ver")], denegar_con_403=True
)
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
    url_volver, etiqueta_volver = _retorno_requisicion(request, origen)
    preparaciones = list(
        requisicion.preparaciones_almacen.prefetch_related(
            Prefetch(
                "instaladores_programados",
                queryset=Trabajador.objects.select_related("area", "puesto").order_by(
                    "apellido_paterno", "apellido_materno", "nombre"
                ),
                to_attr="responsables_vigentes",
            ),
            Prefetch(
                "participantes_adicionales",
                queryset=Trabajador.objects.select_related("area", "puesto").order_by(
                    "apellido_paterno", "apellido_materno", "nombre"
                ),
                to_attr="participantes_vigentes",
            ),
            "instaladores_operativos__trabajador",
            "instaladores_operativos__personal_externo",
            "participantes_operativos__trabajador",
            "participantes_operativos__personal_externo",
        ).order_by("numero_visita", "pk")
    )
    for preparacion_item in preparaciones:
        personas_responsables = list(preparacion_item.instaladores_operativos.all())
        personas_acompanantes = list(preparacion_item.participantes_operativos.all())
        responsables_ids = {
            item.trabajador_id for item in personas_responsables if item.trabajador_id
        }
        acompanantes_ids = {
            item.trabajador_id for item in personas_acompanantes if item.trabajador_id
        }
        preparacion_item.responsables_vigentes = personas_responsables + [
            item for item in preparacion_item.responsables_vigentes
            if item.pk not in responsables_ids
        ]
        preparacion_item.participantes_vigentes = personas_acompanantes + [
            item for item in preparacion_item.participantes_vigentes
            if item.pk not in acompanantes_ids
        ]
    preparacion_inicial = next(
        (item for item in preparaciones if item.numero_visita == 1), None
    )
    for preparacion in preparaciones:
        if not preparacion.fecha_programada:
            preparacion.estado_programacion_visual = "PENDIENTE"
            preparacion.estado_programacion_etiqueta = "Pendiente de programación por Dirección"
        elif not preparacion.responsables_vigentes and not preparacion.participantes_vigentes:
            preparacion.estado_programacion_visual = "INCOMPLETA"
            preparacion.estado_programacion_etiqueta = "Programación sin personal asignado"
        else:
            preparacion.estado_programacion_visual = "PROGRAMADA"
            preparacion.estado_programacion_etiqueta = "Programada por Dirección"

    context = {
        "requisicion": requisicion,
        "detalles": detalles,
        "origen": origen,
        "url_volver": url_volver,
        "etiqueta_volver": etiqueta_volver,
        "preparacion_inicial": preparacion_inicial,
        "preparaciones": preparaciones,
        "puede_crear_proyectos": usuario_tiene_permiso(
            request.user, "PROYECTOS", "crear"
        ),
    }

    return render(request, "proyectos/requisiciones/detail.html", context)


@login_required
@permiso_cualquier_modulo_required(
    [("PROYECTOS", "ver"), ("DIRECCION", "ver")],
    denegar_con_403=True,
)
@require_GET
def proyectos_resultado_almacen(request, pk):
    consulta_direccion = (
        usuario_tiene_permiso(request.user, "DIRECCION", "ver")
        and not usuario_tiene_permiso(request.user, "PROYECTOS", "ver")
    )
    requisiciones = RequisicionMaterialVenta.objects.select_related(
        "cotizacion",
        "cliente",
        "expediente",
        "generada_por",
    ).filter(activo=True)
    if consulta_direccion:
        # Dirección consulta resultados ya emitidos por Almacén; conocer un ID
        # no habilita la lectura de una validación todavía interna.
        requisiciones = requisiciones.filter(resultado_almacen_enviado=True)
    requisicion = get_object_or_404(
        requisiciones,
        pk=pk,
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
    url_volver, etiqueta_volver = _retorno_requisicion(
        request, origen, resultado=True
    )

    preparacion_actual = (
        PreparacionServicioAlmacen.objects
        .filter(
            requisicion=requisicion,
        )
        .prefetch_related(
            "instaladores_programados",
            "participantes_adicionales",
            "instaladores_operativos__trabajador",
            "instaladores_operativos__personal_externo",
            "participantes_operativos__trabajador",
            "participantes_operativos__personal_externo",
            "vales_salida__conclusion_visita",
        )
        .order_by(
            "-numero_visita",
            "-pk",
        )
        .first()
    )
    if preparacion_actual:
        vales_actuales = list(preparacion_actual.vales_salida.all())
        conclusion_actual = next(
            (
                getattr(vale, "conclusion_visita", None)
                for vale in reversed(vales_actuales)
                if hasattr(vale, "conclusion_visita")
            ),
            None,
        )
        visita_terminada = any(
            vale.estado == ValeSalidaAlmacen.Estado.VISITA_TERMINADA
            for vale in vales_actuales
        )
        expediente_cerrado = (
            requisicion.expediente.estado
            == ExpedienteServicio.EstadoExpediente.CERRADO
        )
        preparacion_actual.conclusion_proyectos = conclusion_actual
        if expediente_cerrado:
            preparacion_actual.estado_programacion_etiqueta = "Servicio cerrado"
            preparacion_actual.estado_programacion_clase = "success"
        elif conclusion_actual:
            preparacion_actual.estado_programacion_etiqueta = conclusion_actual.get_resultado_display()
            preparacion_actual.estado_programacion_clase = (
                "warning"
                if conclusion_actual.resultado
                == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA
                else "success"
            )
        elif visita_terminada:
            preparacion_actual.estado_programacion_etiqueta = "Visita terminada · resultado pendiente"
            preparacion_actual.estado_programacion_clase = "warning"
        elif not preparacion_actual.fecha_programada:
            preparacion_actual.estado_programacion_etiqueta = "Pendiente de programación por Dirección"
            preparacion_actual.estado_programacion_clase = "warning"
        else:
            preparacion_actual.estado_programacion_etiqueta = "Programada por Dirección"
            preparacion_actual.estado_programacion_clase = "primary"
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
        "url_volver": url_volver,
        "etiqueta_volver": etiqueta_volver,
        "puede_editar_proyectos": usuario_tiene_permiso(
            request.user, "PROYECTOS", "editar"
        ),
        "consulta_direccion": consulta_direccion,
    }

    return render(request, "proyectos/requisiciones/resultado_almacen.html", context)


@login_required
@permiso_modulo_required("PROYECTOS", "ver")
@require_GET
def proyectos_consultar_programacion(request, requisicion_pk, pk):
    """Consulta histórica para Proyectos; nunca habilita programación."""
    request.puede_editar_programacion = False
    return _programar_servicio_direccion(
        request, requisicion_pk, pk, retorno_proyectos=True
    )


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

    decision_anterior = validacion.decision_proyectos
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
    registrar_evento_servicio(
        modulo="PROYECTOS", accion="DECISION_TECNICA_PROYECTOS",
        descripcion=f"Proyectos registró una decisión técnica en {requisicion.folio}.",
        entidad_tipo="almacen.ValidacionRequisicionAlmacen", entidad_id=validacion.pk,
        entidad_etiqueta=requisicion.folio, actor=request.user,
        expediente=requisicion.expediente,
        antes={"estado": {"decision": decision_anterior}},
        despues={"estado": {"decision": decision}},
        referencias={"validacion_id": validacion.pk, "requisicion_id": requisicion.pk},
        metadatos={"decision": decision},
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
    if requisicion.estado == RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS:
        # Dependencia explícita Proyectos → Compras; Compras no se aloja en Almacén.
        from apps.compras.services import crear_solicitud_desde_requisicion

        crear_solicitud_desde_requisicion(
            requisicion_id=requisicion.pk,
            usuario=request.user,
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

    registrar_evento_servicio(
        modulo="PROYECTOS", accion="DECISIONES_PROYECTOS_CONFIRMADAS",
        descripcion=f"Proyectos confirmó las decisiones de {requisicion.folio}.",
        entidad_tipo="ventas.RequisicionMaterialVenta", entidad_id=requisicion.pk,
        entidad_etiqueta=requisicion.folio, actor=request.user,
        expediente=requisicion.expediente,
        despues={"estado": {"revision_confirmada": True}},
        referencias={"requisicion_id": requisicion.pk, "preparacion_id": preparacion.pk},
        metadatos={"numero_visita": preparacion.numero_visita},
        clave_deduplicacion=f"servicio:proyectos-decisiones:{requisicion.pk}",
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


def _programar_servicio_direccion(request, requisicion_pk, pk, *, retorno_proyectos=False):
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
            "participantes_adicionales",
            "instaladores_operativos",
            "participantes_operativos",
            "participaciones_personal__trabajador__area",
            "participaciones_personal__persona_operativa__trabajador__area",
            "participaciones_personal__persona_operativa__personal_externo__area",
            "participaciones_personal__trabajador__puesto",
            "participaciones_personal__liberada_por",
            "vales_salida__conclusion_visita__registrada_por",
        ),
        pk=pk,
        requisicion_id=requisicion_pk,
        requisicion__activo=True,
        requisicion__cotizacion__fecha_envio_proyectos__isnull=False,
    )

    requisicion = preparacion.requisicion
    solicitud_reprogramacion = (
        SolicitudReprogramacionAlmacen.objects.filter(
            preparacion=preparacion,
            estado=SolicitudReprogramacionAlmacen.Estado.PENDIENTE,
        ).select_related("solicitada_por").order_by("-creada_en", "-pk").first()
    )
    horario_sugerido = None
    if solicitud_reprogramacion:
        horario_sugerido = timezone.now()
        if horario_sugerido.second or horario_sugerido.microsecond:
            horario_sugerido = (horario_sugerido + timedelta(minutes=1)).replace(
                second=0, microsecond=0
            )
    expediente_cerrado = (
        requisicion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO
    )
    _, motivo_bloqueo_operativo = evaluar_reprogramacion_visita(preparacion)
    puede_editar = bool(getattr(request, "puede_editar_programacion", True))
    solo_lectura = expediente_cerrado or bool(motivo_bloqueo_operativo) or not puede_editar
    motivo_solo_lectura = (
        "El expediente está cerrado. La programación se conserva como historial."
        if expediente_cerrado
        else motivo_bloqueo_operativo
        or "Tu permiso permite consultar la programación, pero no modificarla."
    )

    tecnicos = personas_responsables_tecnicos_activas()
    # Compatibilidad temporal con fixtures/históricos anteriores al backfill.
    tecnicos += list(
        responsables_tecnicos_servicio_activos()
        .filter(identidad_operativa__isnull=True)
        .select_related("area", "puesto")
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
    instaladores_sugeridos_ids = {
        f"persona:{pk}" for pk in
        SiteSurveyInstaladorAsignado.objects.filter(
            site_survey__in=site_surveys_relacionados,
            activo=True,
            persona_operativa__isnull=False,
        ).values_list("persona_operativa_id", flat=True)
    }
    instaladores_sugeridos_ids.update(
        str(pk) for pk in SiteSurveyInstaladorAsignado.objects.filter(
            site_survey__in=site_surveys_relacionados,
            activo=True,
            persona_operativa__isnull=True,
            trabajador__isnull=False,
        ).values_list("trabajador_id", flat=True)
    )

    hubo_error_programacion = False
    instaladores_post = None
    participantes_adicionales_post = None
    if request.method == "POST":
        if solo_lectura:
            messages.error(request, motivo_solo_lectura)
            return redirect(
                f"{reverse('direccion:programar_servicio', args=[requisicion.pk, preparacion.pk])}?embed=1"
            )
        fecha_programada = parse_date(
            request.POST.get("fecha_programada", "").strip()
        )

        hora_texto = request.POST.get("hora_programada", "").strip()
        hora_programada = parse_time(hora_texto) if hora_texto else None

        instaladores_ids = request.POST.getlist(
            "instaladores"
        )
        participantes_adicionales_ids = request.POST.getlist(
            "participantes_adicionales"
        )
        instaladores_post = instaladores_ids
        participantes_adicionales_post = participantes_adicionales_ids

        observaciones = request.POST.get(
            "observaciones_programacion",
            "",
        )
        iniciar_ahora = request.POST.get("iniciar_ahora") == "1"

        try:
            preparacion_programada = programar_visita_servicio(
                preparacion_id=preparacion.pk,
                usuario=request.user,
                fecha_programada=fecha_programada,
                hora_programada=hora_programada,
                instaladores_ids=instaladores_ids,
                observaciones=observaciones,
                participantes_adicionales_ids=participantes_adicionales_ids,
                iniciar_ahora=iniciar_ahora,
            )
            solicitud_atendida = getattr(
                preparacion_programada, "solicitud_reprogramacion_atendida", None
            )
            if solicitud_atendida:
                resolver_evento_flujo(
                    evento="REPROGRAMACION_SOLICITADA_ALMACEN",
                    referencia_id=solicitud_atendida.pk,
                    modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
                )
                for modulo_destino, url_destino in (
                    (
                        NotificacionSistema.ModuloDestino.ALMACEN,
                        reverse("almacen:preparacion_servicio", args=[preparacion.pk]) + "?embed=1",
                    ),
                    (
                        NotificacionSistema.ModuloDestino.PROYECTOS,
                        reverse("proyectos:resultado_almacen", args=[requisicion.pk]) + "?embed=1",
                    ),
                ):
                    notificar_evento_flujo(
                        evento="SERVICIO_REPROGRAMADO_POR_DIRECCION",
                        referencia_id=solicitud_atendida.pk,
                        titulo="Dirección reprogramó el servicio",
                        mensaje=f"La visita {preparacion.numero_visita} de {requisicion.folio} tiene un nuevo horario.",
                        modulo_origen="DIRECCION",
                        modulo_destino=modulo_destino,
                        url_destino=url_destino,
                        tab_id=f"servicio-reprogramado-{preparacion.pk}",
                        tab_title="Servicio reprogramado",
                        tab_icon="bi-calendar-check",
                    )
                personas_notificables = list(
                    preparacion_programada.instaladores_operativos.select_related("usuario")
                ) + list(
                    preparacion_programada.participantes_operativos.select_related("usuario")
                )
                usuarios_notificados = set()
                for persona in personas_notificables:
                    if persona.usuario_id and persona.usuario_id not in usuarios_notificados:
                        usuarios_notificados.add(persona.usuario_id)
                        notificar_evento_flujo(
                            evento=f"SERVICIO_REPROGRAMADO_PERSONA_{persona.pk}",
                            referencia_id=solicitud_atendida.pk,
                            titulo="Tu servicio fue reprogramado",
                            mensaje=f"La visita {preparacion.numero_visita} de {requisicion.folio} tiene un nuevo horario.",
                            modulo_origen="DIRECCION",
                            modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
                            usuario_destino=persona.usuario,
                            url_destino="/mi-espacio/?embed=1",
                        )
                trabajadores_legacy = list(
                    preparacion_programada.instaladores_programados.filter(
                        identidad_operativa__isnull=True
                    ).select_related("usuario")
                ) + list(
                    preparacion_programada.participantes_adicionales.filter(
                        identidad_operativa__isnull=True
                    ).select_related("usuario")
                )
                for trabajador in trabajadores_legacy:
                    if trabajador.usuario_id and trabajador.usuario_id not in usuarios_notificados:
                        usuarios_notificados.add(trabajador.usuario_id)
                        notificar_evento_flujo(
                            evento=f"SERVICIO_REPROGRAMADO_TRABAJADOR_{trabajador.pk}",
                            referencia_id=solicitud_atendida.pk,
                            titulo="Tu servicio fue reprogramado",
                            mensaje=f"La visita {preparacion.numero_visita} de {requisicion.folio} tiene un nuevo horario.",
                            modulo_origen="DIRECCION",
                            modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
                            usuario_destino=trabajador.usuario,
                            url_destino="/mi-espacio/?embed=1",
                        )
            resolver_evento_flujo(
                evento="VISITA_PENDIENTE_PROGRAMACION_DIRECCION",
                referencia_id=preparacion.pk,
                modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            )
            notificar_evento_flujo(
                evento="VISITA_PROGRAMADA_DIRECCION",
                referencia_id=preparacion.pk,
                titulo="Servicio programado por Dirección",
                mensaje=f"La visita {preparacion.numero_visita} de {requisicion.folio} ya tiene fecha y personal.",
                modulo_origen="DIRECCION",
                modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
                url_destino=(
                    f"{reverse('proyectos:servicios_programados')}"
                    f"?embed=1&visita={preparacion.pk}"
                ),
                tab_id="proyectos-servicios-programados",
                tab_title="Proyectos - Servicios programados",
                tab_icon="bi-calendar-check",
                reactivar_si_resuelta=True,
            )

            messages.success(
                request,
                (
                    f"El servicio correspondiente a la visita {preparacion.numero_visita} "
                    "fue programado correctamente."
                ),
            )

            return redirect(f"{reverse('direccion:programacion_servicios')}?embed=1")

        except ErrorProgramacionVisita as exc:
            hubo_error_programacion = True
            messages.error(
                request,
                str(exc),
            )

    instaladores_seleccionados = {
        f"persona:{pk}" for pk in preparacion.instaladores_operativos.values_list("pk", flat=True)
    } | {
        str(pk) for pk in preparacion.instaladores_programados.filter(
            identidad_operativa__isnull=True
        ).values_list("pk", flat=True)
    }
    participantes_adicionales_seleccionados = {
        f"persona:{pk}" for pk in preparacion.participantes_operativos.values_list("pk", flat=True)
    } | {
        str(pk) for pk in preparacion.participantes_adicionales.filter(
            identidad_operativa__isnull=True
        ).values_list("pk", flat=True)
    }
    if hubo_error_programacion:
        instaladores_seleccionados = set(instaladores_post or [])
        participantes_adicionales_seleccionados = set(participantes_adicionales_post or [])
    responsables_persona_ids = {
        item.pk for item in tecnicos if isinstance(item, PersonaOperativa)
    }
    participantes_adicionales = [
        item for item in personas_activas_para_servicio()
        if item.pk not in responsables_persona_ids
        or f"persona:{item.pk}" in participantes_adicionales_seleccionados
    ]
    participantes_adicionales += list(
        trabajadores_activos_para_servicio().filter(identidad_operativa__isnull=True)
    )

    trabajadores_estado = list(tecnicos) + list(participantes_adicionales)
    personas_estado = [item for item in trabajadores_estado if isinstance(item, PersonaOperativa)]
    trabajadores_legacy = [item for item in trabajadores_estado if not isinstance(item, PersonaOperativa)]
    disponibilidad_personas = estados_disponibilidad_personas(personas_estado, preparacion_excluida=preparacion)
    disponibilidad_trabajadores = estados_disponibilidad(trabajadores_legacy, preparacion_excluida=preparacion)
    for trabajador in trabajadores_estado:
        trabajador.disponibilidad_servicio = (
            disponibilidad_personas if isinstance(trabajador, PersonaOperativa)
            else disponibilidad_trabajadores
        )[trabajador.pk]
        token = (
            trabajador.selector_operativo
            if isinstance(trabajador, PersonaOperativa)
            else str(trabajador.pk)
        )
        trabajador.selector_formulario = token
        trabajador.seleccionado_como_responsable = token in instaladores_seleccionados
        trabajador.seleccionado_como_acompanante = token in participantes_adicionales_seleccionados
        trabajador.sugerido_site_survey = token in instaladores_sugeridos_ids

    participaciones = list(
        preparacion.participaciones_personal.all().order_by(
            "fecha_asignacion", "pk"
        )
    )
    context = {
        "preparacion": preparacion,
        "requisicion": requisicion,
        "tecnicos": tecnicos,
        "instaladores_seleccionados": instaladores_seleccionados,
        "instaladores_sugeridos_ids": instaladores_sugeridos_ids,
        "participantes_adicionales": participantes_adicionales,
        "participantes_adicionales_seleccionados": participantes_adicionales_seleccionados,
        "expandir_participantes_adicionales": bool(
            participantes_adicionales_seleccionados
        ),
        "pendiente_envio_almacen": not preparacion_enviada_almacen(preparacion),
        "disponibilidad_url": "" if solo_lectura else reverse(
            "direccion:disponibilidad_personal", args=[preparacion.pk]
        ),
        "solo_lectura": solo_lectura,
        "motivo_solo_lectura": motivo_solo_lectura,
        "url_volver_programacion": (
            f"{reverse('proyectos:servicios_programados')}?embed=1"
            if retorno_proyectos
            else f"{reverse('direccion:programacion_servicios')}?embed=1"
        ),
        "solicitud_reprogramacion": solicitud_reprogramacion,
        "fecha_formulario": (
            horario_sugerido.date() if horario_sugerido else preparacion.fecha_programada
        ),
        "hora_formulario": (
            horario_sugerido.time() if horario_sugerido else preparacion.hora_programada
        ),
        "participaciones_historicas": participaciones,
        "participaciones_vigentes": [
            item for item in participaciones
            if item.estado == item.Estado.ASIGNADA
        ],
        "participaciones_cerradas": [
            item for item in participaciones
            if item.estado != item.Estado.ASIGNADA
        ],
        "conclusion_visita": next(
            (
                getattr(vale, "conclusion_visita", None)
                for vale in reversed(list(preparacion.vales_salida.all()))
                if hasattr(vale, "conclusion_visita")
            ),
            None,
        ),
    }

    return render(
        request,
        "proyectos/visitas/programar.html",
        context,
    )


def _disponibilidad_personal_direccion(request, pk):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related("requisicion"),
        pk=pk,
    )
    personas = personas_activas_para_servicio()
    estados_personas = estados_disponibilidad_personas(
        personas,
        preparacion_excluida=preparacion,
    )
    trabajadores_legacy = list(
        trabajadores_activos_para_servicio().filter(identidad_operativa__isnull=True)
    )
    estados_legacy = estados_disponibilidad(
        trabajadores_legacy, preparacion_excluida=preparacion
    )
    return JsonResponse({
        "trabajadores": {
            **{
                f"persona:{persona_id}": serializar_estado(estado)
                for persona_id, estado in estados_personas.items()
            },
            **{
                str(trabajador_id): serializar_estado(estado)
                for trabajador_id, estado in estados_legacy.items()
            },
        }
    })


@login_required
@permiso_modulo_required("DIRECCION", "editar")
def proyectos_programar_visita(request, requisicion_pk, pk):
    """Compatibilidad de URL histórica; la operación pertenece a Dirección."""
    return redirect(
        f"{reverse('direccion:programar_servicio', args=[requisicion_pk, pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("DIRECCION", "editar")
@require_POST
def proyectos_disponibilidad_personal(request, pk):
    return _disponibilidad_personal_direccion(request, pk)


def _render_conciliacion_visita(request, pk, modo):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cliente", "requisicion__cotizacion", "requisicion__expediente"
        ),
        pk=pk,
    )
    expediente = preparacion.requisicion.expediente
    permite_registrar_adicionales = (
        expediente.estado != ExpedienteServicio.EstadoExpediente.CERRADO
    )
    return render(
        request,
        "proyectos/visitas/conciliacion.html",
        {
            "conciliacion": consultar_conciliacion_visita(preparacion),
            "preparacion": preparacion,
            "modo": modo,
            "permite_registrar_adicionales": permite_registrar_adicionales,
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
@require_GET
def servicios_programados_index(request):
    """Bandeja de visitas programadas; no ejecuta cambios operativos."""
    from django.core.paginator import Paginator

    q = request.GET.get("q", "").strip()[:120]
    visita = request.GET.get("visita", "").strip()
    preparaciones = (
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cotizacion", "requisicion__cliente",
            "requisicion__expediente",
        )
        .prefetch_related(
            "instaladores_operativos__trabajador",
            "instaladores_operativos__personal_externo",
            "instaladores_programados",
            "participantes_operativos",
            "participantes_adicionales",
            "vales_salida__conclusion_visita",
            "vales_salida__devoluciones",
            "vales_salida__incidencias_devolucion",
        )
        .filter(
            requisicion__activo=True,
            requisicion__cotizacion__fecha_envio_proyectos__isnull=False,
            fecha_programada__isnull=False,
        )
        .exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA)
        .order_by("-fecha_programada", "-hora_programada", "-pk")
    )
    if q:
        preparaciones = preparaciones.filter(
            Q(requisicion__folio__icontains=q)
            | Q(requisicion__cotizacion__folio__icontains=q)
            | Q(requisicion__expediente__folio__icontains=q)
            | Q(requisicion__cliente__nombre_comercial__icontains=q)
        )
    # La campanita enlaza a una visita concreta, sin permitir URLs arbitrarias.
    if visita:
        if not visita.isascii() or not visita.isdecimal() or len(visita) > 18:
            preparaciones = preparaciones.none()
        else:
            preparaciones = preparaciones.filter(pk=int(visita))

    pagina = Paginator(preparaciones, 25).get_page(request.GET.get("pagina"))
    for item in pagina.object_list:
        canonicos = list(item.instaladores_operativos.all())
        ids_trabajadores = {p.trabajador_id for p in canonicos if p.trabajador_id}
        item.responsables_visibles = canonicos + [
            t for t in item.instaladores_programados.all()
            if t.pk not in ids_trabajadores
        ]
        acompanantes = list(item.participantes_operativos.all())
        ids_acompanantes = {p.trabajador_id for p in acompanantes if p.trabajador_id}
        item.total_acompanantes = len(acompanantes) + sum(
            1 for t in item.participantes_adicionales.all()
            if t.pk not in ids_acompanantes
        )
        vales = list(item.vales_salida.all())
        conclusion = next(
            (getattr(vale, "conclusion_visita", None)
             for vale in reversed(vales) if hasattr(vale, "conclusion_visita")),
            None,
        )
        if (item.requisicion.expediente
                and item.requisicion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO):
            item.estado_vista, item.clase_estado = "Servicio cerrado", "success"
        elif conclusion and conclusion.resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
            item.estado_vista, item.clase_estado = "Requiere otra visita", "warning"
        elif conclusion:
            item.estado_vista, item.clase_estado = "Trabajo concluido", "success"
        elif (item.estado == PreparacionServicioAlmacen.Estado.ENTREGADA
                or any(vale.fecha_entrega is not None or
                       vale.estado in {"ENTREGADO", "VISITA_TERMINADA"} or
                       bool(vale.devoluciones.all()) or
                       bool(vale.incidencias_devolucion.all()) for vale in vales)):
            item.estado_vista, item.clase_estado = "En ejecución o conciliación", "warning"
        else:
            item.estado_vista, item.clase_estado = "Programado", "info"

    return render(request, "proyectos/servicios/programados.html", {
        "pagina": pagina,
        "q": q,
        "visita": visita,
        "puede_editar_proyectos": usuario_tiene_permiso(request.user, "PROYECTOS", "editar"),
    })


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
            "preparaciones_almacen__instaladores_programados",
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
    responsables_tecnicos_activos_ids = set(
        responsables_tecnicos_servicio_activos().values_list("pk", flat=True)
    )
    responsables_operativos_activos_ids = {
        persona.pk for persona in personas_responsables_tecnicos_activas()
    }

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
        requisicion.estado_envio_visita = None
        requisicion.puede_enviar_visita_almacen = False
        if ultima_preparacion and ultima_preparacion.numero_visita > 1:
            personas_ids = set(
                ultima_preparacion.instaladores_operativos.values_list("pk", flat=True)
            )
            instaladores_legacy_ids = set(
                ultima_preparacion.instaladores_programados.filter(
                    identidad_operativa__isnull=True
                ).values_list("pk", flat=True)
            )
            personal_tecnico_valido = bool(
                personas_ids or instaladores_legacy_ids
            ) and personas_ids.issubset(
                responsables_operativos_activos_ids
            ) and instaladores_legacy_ids.issubset(
                responsables_tecnicos_activos_ids
            )
            programacion_completa = bool(
                ultima_preparacion.fecha_programada and personal_tecnico_valido
            )
            if preparacion_enviada_almacen(ultima_preparacion):
                requisicion.estado_envio_visita = "ENVIADA_ALMACEN"
            elif programacion_completa:
                requisicion.estado_envio_visita = "LISTA_ENVIAR"
                requisicion.puede_enviar_visita_almacen = bool(
                    ultima_preparacion.estado
                    == PreparacionServicioAlmacen.Estado.PENDIENTE
                    and requisicion.expediente.estado
                    != ExpedienteServicio.EstadoExpediente.CERRADO
                )
            else:
                requisicion.estado_envio_visita = "PENDIENTE_PROGRAMACION"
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
        requisicion.ultima_conclusion = ultima_conclusion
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
        "puede_crear_proyectos": usuario_tiene_permiso(
            request.user, "PROYECTOS", "crear"
        ),
        "puede_editar_proyectos": usuario_tiene_permiso(
            request.user, "PROYECTOS", "editar"
        ),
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
                    # El resultado técnico ya fue registrado. El cierre
                    # administrativo se intenta en un savepoint independiente:
                    # falta de pago NO debe revertir la conclusión válida.
                    try:
                        with transaction.atomic():
                            expediente = cerrar_servicio_desde_visita(
                                vale.pk, request.user
                            )
                    except ErrorPagoPendienteServicio as error:
                        alerta_pago_pendiente = True
                        registrar_rechazo_servicio(
                            modulo="PROYECTOS", operacion="CERRAR_SERVICIO",
                            motivo=error,
                            entidad_tipo="almacen.ValeSalidaAlmacen",
                            entidad_id=vale.pk,
                            entidad_etiqueta=vale.folio,
                            actor=request.user,
                            expediente=vale.preparacion.requisicion.expediente,
                            referencias={
                                "vale_id": vale.pk,
                                "preparacion_id": vale.preparacion_id,
                                "requisicion_id": vale.preparacion.requisicion_id,
                            },
                        )
                        messages.warning(
                            request,
                            "La conclusión técnica de la visita se registró. "
                            "El expediente sigue abierto porque tiene saldo "
                            "pendiente; aún no está autorizado para facturar.",
                        )
                    else:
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
                    # La fidelización es posterior al commit: nunca revierte
                    # una conclusión técnica por un fallo de promoción/auditoría.
                    cliente_id_promocion = vale.preparacion.requisicion.cliente_id
                    actor_promocion = request.user
                    transaction.on_commit(
                        lambda: promover_cliente_si_corresponde(
                            cliente_id_promocion, actor=actor_promocion,
                        ),
                        robust=True,
                    )
                else:
                    messages.success(
                        request,
                        "La visita terminó y ya puedes preparar la siguiente visita.",
                    )
            return redirect(f"{reverse('proyectos:resultados_almacen')}?embed=1")
        except ErrorPagoPendienteServicio as error:
            alerta_pago_pendiente = True
            registrar_rechazo_servicio(
                modulo="PROYECTOS", operacion="CERRAR_SERVICIO", motivo=error,
                entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
                entidad_etiqueta=vale.folio, actor=request.user,
                expediente=vale.preparacion.requisicion.expediente,
                referencias={"vale_id": vale.pk, "preparacion_id": vale.preparacion_id,
                             "requisicion_id": vale.preparacion.requisicion_id},
            )
            messages.error(request, str(error))
        except ErrorConclusionVisita as error:
            registrar_rechazo_servicio(
                modulo="PROYECTOS", operacion="CONCLUIR_O_CERRAR_SERVICIO", motivo=error,
                entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
                entidad_etiqueta=vale.folio, actor=request.user,
                expediente=vale.preparacion.requisicion.expediente,
                referencias={"vale_id": vale.pk, "preparacion_id": vale.preparacion_id,
                             "requisicion_id": vale.preparacion.requisicion_id},
            )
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
                f"La visita {preparacion.numero_visita} fue creada y se notificó a Dirección para programarla.",
            )
            notificar_evento_flujo(
                evento="VISITA_PENDIENTE_PROGRAMACION_DIRECCION",
                referencia_id=preparacion.pk,
                titulo="Visita sucesiva lista para programar",
                mensaje=f"Dirección debe programar la visita {preparacion.numero_visita} de {requisicion.folio}.",
                modulo_origen="PROYECTOS",
                modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
                url_destino=reverse("direccion:programar_servicio", args=[requisicion.pk, preparacion.pk]) + "?embed=1",
                tab_id=f"direccion-programar-servicio-{preparacion.pk}",
                tab_title="Dirección - Programar visita sucesiva",
                tab_icon="bi-calendar-plus",
            )
            return redirect(
                f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}?embed=1"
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
            f"{reverse('proyectos:resultado_almacen', args=[preparacion.requisicion_id])}?embed=1"
        )


@login_required
@permiso_modulo_required("PROYECTOS", "editar")
@require_POST
def cerrar_servicio(request, vale_id):
    try:
        expediente = cerrar_servicio_desde_visita(vale_id, request.user)
        messages.success(request, f"El servicio {expediente.folio} fue cerrado correctamente.")
    except ErrorPagoPendienteServicio as error:
        vale = get_object_or_404(ValeSalidaAlmacen.objects.select_related(
            "preparacion__requisicion__expediente"), pk=vale_id)
        registrar_rechazo_servicio(
            modulo="PROYECTOS", operacion="CERRAR_SERVICIO", motivo=error,
            entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
            entidad_etiqueta=vale.folio, actor=request.user,
            expediente=vale.preparacion.requisicion.expediente,
            referencias={"vale_id": vale.pk, "preparacion_id": vale.preparacion_id,
                         "requisicion_id": vale.preparacion.requisicion_id},
        )
        messages.error(request, str(error))
        return redirect(
            f"{reverse('proyectos:conclusion_visita', args=[vale_id])}"
            "?embed=1&pago_pendiente=1"
        )
    except ErrorConclusionVisita as error:
        vale = get_object_or_404(ValeSalidaAlmacen.objects.select_related(
            "preparacion__requisicion__expediente"), pk=vale_id)
        registrar_rechazo_servicio(
            modulo="PROYECTOS", operacion="CERRAR_SERVICIO", motivo=error,
            entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
            entidad_etiqueta=vale.folio, actor=request.user,
            expediente=vale.preparacion.requisicion.expediente,
            referencias={"vale_id": vale.pk, "preparacion_id": vale.preparacion_id,
                         "requisicion_id": vale.preparacion.requisicion_id},
        )
        messages.error(request, str(error))
    return redirect(f"{reverse('proyectos:conclusion_visita', args=[vale_id])}?embed=1")
