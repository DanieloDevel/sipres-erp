"""Diagnóstico postoperativo de solo lectura; no autoriza facturar.

La conclusión técnica, la liquidación administrativa y la autorización final
son actos distintos. Este evaluador NO consulta el saldo ni genera registros.
No sustituye la futura autorización auditable de Proyectos y Dirección.
"""
from dataclasses import dataclass

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services.conciliacion_materiales import obtener_conciliacion_servicio
from apps.ventas.models import (
    ConceptoAdicionalServicio,
    Cotizacion,
    RequisicionMaterialVenta,
    RevisionCotizacion,
)
from apps.ventas.services.adicionales import saldo_concepto


@dataclass(frozen=True)
class EvaluacionPreparacionAutorizacion:
    cotizacion_id: int
    expediente_id: int
    requisicion_id: int | None
    preparada_para_revision: bool
    bloqueos: tuple[str, ...]
    evidencias: dict
    autorizada_para_facturar: bool = False


def evaluar_preparacion_autorizacion(cotizacion_id: int):
    """Evalúa una cadena concreta sin conceder autorización ni efectuar escrituras.

    Ante historial incompleto o varios vales contradictorios, bloquea de forma
    conservadora la revisión. Aún no es elegibilidad fiscal definitiva.
    """
    cotizacion = Cotizacion.objects.select_related("expediente").get(pk=cotizacion_id)
    return _evaluar(cotizacion)


def evaluar_preparacion_autorizacion_selector(cotizacion):
    """Solo para la lectura del selector con relaciones precargadas en esta solicitud."""
    return _evaluar(cotizacion, precargada=True)


def _evaluar(cotizacion, *, precargada=False):
    bloqueos = []
    evidencias = {
        "cotizacion_id": cotizacion.pk,
        "expediente_id": cotizacion.expediente_id,
        "version": cotizacion.version,
        "preparaciones_ids": [],
        "vales_ids": [],
        "conclusiones_ids": [],
        "participaciones_liberadas": 0,
    }
    if cotizacion.consecutivo is None:
        bloqueos.append("La cotización no tiene consecutivo comercial estable.")
    else:
        ultima_id = (
            Cotizacion.objects.filter(consecutivo=cotizacion.consecutivo)
            .order_by("-version", "-pk")
            .values_list("pk", flat=True)
            .first()
        )
        if ultima_id != cotizacion.pk:
            bloqueos.append("Existe una versión comercial posterior; esta no es facturable.")

    if not cotizacion.activo or cotizacion.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        bloqueos.append("La versión comercial no está activa y aceptada por el cliente.")

    revisiones = list(cotizacion.revisiones_autorizacion.all())
    if not revisiones:
        bloqueos.append("Faltan las aprobaciones comerciales originales.")
    else:
        ciclo = max(revision.ciclo for revision in revisiones)
        aprobadas = {
            revision.etapa for revision in revisiones
            if revision.ciclo == ciclo
            and revision.decision == RevisionCotizacion.Decision.APROBADA
        }
        if not {
            RevisionCotizacion.Etapa.PROYECTOS,
            RevisionCotizacion.Etapa.DIRECCION,
        }.issubset(aprobadas):
            bloqueos.append("Las aprobaciones comerciales vigentes están incompletas.")

    requisicion = getattr(cotizacion, "requisicion_material", None) if precargada else (
        RequisicionMaterialVenta.objects.filter(cotizacion=cotizacion)
        .select_related("expediente")
        .first()
    )
    if not requisicion:
        bloqueos.append("No existe requisición operativa asociada a esta versión.")
    else:
        if requisicion.expediente_id != cotizacion.expediente_id:
            bloqueos.append("La requisición pertenece a otro expediente comercial.")
        preparaciones = list(requisicion.preparaciones_almacen.all()) if precargada else list(
            PreparacionServicioAlmacen.objects.filter(requisicion=requisicion)
            .order_by("numero_visita", "pk")
        )
        evidencias["preparaciones_ids"] = [p.pk for p in preparaciones]
        if not preparaciones:
            bloqueos.append("Todavía no hay visitas operativas registradas.")
        else:
            resultados_ultima = []
            for preparacion in preparaciones:
                vales = sorted(
                    (v for v in preparacion.vales_salida.all()
                     if v.estado != ValeSalidaAlmacen.Estado.CANCELADO),
                    key=lambda v: (v.numero_salida, v.pk),
                ) if precargada else list(
                    ValeSalidaAlmacen.objects.filter(preparacion=preparacion)
                    .exclude(estado=ValeSalidaAlmacen.Estado.CANCELADO)
                    .order_by("numero_salida", "pk")
                )
                evidencias["vales_ids"].extend(v.pk for v in vales)
                if not vales:
                    bloqueos.append(f"Visita {preparacion.numero_visita}: sin vales válidos.")
                    continue
                conclusiones = sorted(
                    (v.conclusion_visita for v in vales if hasattr(v, "conclusion_visita")),
                    key=lambda c: (c.fecha_conclusion, c.pk),
                ) if precargada else list(
                    ConclusionVisitaAlmacen.objects.filter(vale__in=vales)
                    .order_by("fecha_conclusion", "pk")
                )
                evidencias["conclusiones_ids"].extend(c.pk for c in conclusiones)
                if len(conclusiones) != len(vales):
                    bloqueos.append(
                        f"Visita {preparacion.numero_visita}: existen vales sin conclusión "
                        "o la conclusión está incompleta."
                    )
                if any(
                    c.resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA
                    for c in conclusiones
                ) and any(
                    c.resultado == ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO
                    for c in conclusiones
                ):
                    bloqueos.append(
                        f"Visita {preparacion.numero_visita}: hay conclusiones contradictorias."
                    )
                if preparacion is preparaciones[-1]:
                    resultados_ultima = conclusiones

            if not resultados_ultima or any(
                c.resultado != ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO
                or bool(c.pendientes and c.pendientes.strip())
                for c in resultados_ultima
            ):
                bloqueos.append("La última visita no acredita conclusión total sin pendientes.")

            participaciones = [p for prep in preparaciones for p in prep.participaciones_personal.all()] if precargada else list(
                ParticipacionServicioAlmacen.objects.filter(
                    preparacion__in=preparaciones
                ).only("pk", "estado")
            )
            if not participaciones:
                bloqueos.append("No hay trazabilidad suficiente de liberación de instaladores.")
            else:
                if any(
                    p.estado == ParticipacionServicioAlmacen.Estado.ASIGNADA
                    for p in participaciones
                ):
                    bloqueos.append("Todavía hay instaladores asignados sin liberar.")
                evidencias["participaciones_liberadas"] = sum(
                    p.estado == ParticipacionServicioAlmacen.Estado.LIBERADA
                    for p in participaciones
                )
                if not evidencias["participaciones_liberadas"]:
                    bloqueos.append("No hay ninguna liberación efectiva de instaladores.")

            conciliacion = obtener_conciliacion_servicio(requisicion)
            evidencias["conciliacion_completa"] = bool(conciliacion["conciliado"])
            if not conciliacion["conciliado"]:
                bloqueos.append("La conciliación logística del servicio está incompleta.")

    adicionales_pendientes = list(
        ConceptoAdicionalServicio.objects.filter(
            expediente_id=cotizacion.expediente_id,
            estado_proyectos__in=(
                ConceptoAdicionalServicio.EstadoProyecto.PENDIENTE,
                ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS,
            ),
        )
    )
    if any(
        adicional.estado_proyectos == ConceptoAdicionalServicio.EstadoProyecto.PENDIENTE
        for adicional in adicionales_pendientes
    ):
        bloqueos.append("Hay conceptos adicionales pendientes de decisión por Proyectos.")
    if any(
        adicional.estado_proyectos == ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS
        and saldo_concepto(adicional) > 0
        for adicional in adicionales_pendientes
    ):
        bloqueos.append("Hay conceptos adicionales remitidos a Ventas aún sin integrar.")

    return EvaluacionPreparacionAutorizacion(
        cotizacion_id=cotizacion.pk,
        expediente_id=cotizacion.expediente_id,
        requisicion_id=requisicion.pk if requisicion else None,
        preparada_para_revision=not bloqueos,
        bloqueos=tuple(bloqueos),
        evidencias=evidencias,
    )
