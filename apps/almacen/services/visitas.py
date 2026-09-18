from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    CuarentenaAlmacen,
    IncidenciaDevolucionAlmacen,
    ValeSalidaAlmacen,
)
from apps.ventas.models import ExpedienteServicio

from .devoluciones import cantidad_disponible_devolucion_detalle


class ErrorConclusionVisita(ValueError):
    pass


def visita_logisticamente_terminada(vale):
    detalles = list(vale.detalles.all())
    return bool(detalles) and all(
        cantidad_disponible_devolucion_detalle(detalle) <= Decimal("0.00")
        for detalle in detalles
    )


@transaction.atomic
def registrar_conclusion_visita(vale_id, usuario, resultado, resumen, pendientes, evidencia):
    vale = ValeSalidaAlmacen.objects.select_for_update().select_related(
        "preparacion__requisicion__expediente"
    ).get(pk=vale_id)
    if hasattr(vale, "conclusion_visita"):
        return vale.conclusion_visita
    if not visita_logisticamente_terminada(vale):
        raise ErrorConclusionVisita("Primero deben resolverse todas las partidas de la visita.")
    resumen = (resumen or "").strip()
    pendientes = (pendientes or "").strip()
    if not resumen:
        raise ErrorConclusionVisita("Describe el trabajo realizado durante la visita.")
    if resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
        if not pendientes:
            raise ErrorConclusionVisita("Describe qué queda pendiente para la siguiente visita.")
    elif resultado == ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
        if not evidencia:
            raise ErrorConclusionVisita("Adjunta evidencia final del trabajo concluido.")
    else:
        raise ErrorConclusionVisita("Selecciona un resultado válido para la visita.")
    if evidencia and (
        evidencia.size > 15 * 1024 * 1024
        or evidencia.content_type not in {"image/jpeg", "image/png", "image/webp", "application/pdf"}
    ):
        raise ErrorConclusionVisita("La evidencia debe ser JPG, PNG, WEBP o PDF, máximo 15 MB.")
    return ConclusionVisitaAlmacen.objects.create(
        vale=vale,
        resultado=resultado,
        resumen_trabajo=resumen,
        pendientes=pendientes or None,
        evidencia_final=evidencia,
        registrada_por=usuario,
    )


@transaction.atomic
def cerrar_servicio_desde_visita(vale_id, usuario):
    vale = ValeSalidaAlmacen.objects.select_for_update().select_related(
        "preparacion__requisicion__expediente", "conclusion_visita"
    ).get(pk=vale_id)
    conclusion = getattr(vale, "conclusion_visita", None)
    if not conclusion or conclusion.resultado != ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
        raise ErrorConclusionVisita("La visita debe estar marcada como trabajo concluido.")
    expediente = ExpedienteServicio.objects.select_for_update().get(
        pk=vale.preparacion.requisicion.expediente_id
    )
    vales = ValeSalidaAlmacen.objects.filter(
        preparacion__requisicion__expediente=expediente
    ).prefetch_related("detalles")
    if any(not visita_logisticamente_terminada(item) for item in vales):
        raise ErrorConclusionVisita("El servicio todavía tiene visitas con materiales pendientes.")
    if vales.exclude(conclusion_visita__isnull=False).exists():
        raise ErrorConclusionVisita("Todas las visitas deben tener una conclusión registrada.")
    if CuarentenaAlmacen.objects.filter(
        detalle_devolucion__devolucion__vale__preparacion__requisicion__expediente=expediente,
        estado__in=[CuarentenaAlmacen.Estado.PENDIENTE_REVISION, CuarentenaAlmacen.Estado.REPARACION],
    ).exists():
        raise ErrorConclusionVisita("Existen herramientas en cuarentena pendientes de resolver.")
    if IncidenciaDevolucionAlmacen.objects.filter(
        vale__preparacion__requisicion__expediente=expediente,
        estado=IncidenciaDevolucionAlmacen.Estado.ABIERTA,
    ).exists():
        raise ErrorConclusionVisita("Existen incidencias abiertas asociadas al servicio.")
    expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
    expediente.save(update_fields=["estado", "actualizado_en"])
    return expediente
