from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    CuarentenaAlmacen,
    IncidenciaDevolucionAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ValeSalidaAlmacen,
)
from apps.ventas.models import ExpedienteServicio

from .devoluciones import cantidad_disponible_devolucion_detalle


class ErrorConclusionVisita(ValueError):
    pass


@transaction.atomic
def crear_preparacion_siguiente_visita(requisicion_id, usuario, partidas, observaciones=None):
    """Crea otra visita dentro de la misma requisición y expediente."""
    from apps.ventas.models import RequisicionMaterialVenta

    requisicion = RequisicionMaterialVenta.objects.select_for_update().select_related(
        "expediente"
    ).get(pk=requisicion_id, activo=True)
    if requisicion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        raise ErrorConclusionVisita("El servicio ya está cerrado.")

    preparaciones = list(
        PreparacionServicioAlmacen.objects.select_for_update()
        .filter(requisicion=requisicion)
        .select_related("vale_salida__conclusion_visita")
        .order_by("numero_visita", "pk")
    )
    if not preparaciones:
        raise ErrorConclusionVisita("La requisición todavía no tiene una primera visita.")
    ultima = preparaciones[-1]
    vale = getattr(ultima, "vale_salida", None)
    conclusion = getattr(vale, "conclusion_visita", None) if vale else None
    if not conclusion or conclusion.resultado != ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
        raise ErrorConclusionVisita(
            "La visita anterior debe estar concluida como 'Requiere otra visita'."
        )

    partidas_limpias = []
    for partida in partidas:
        try:
            producto_id = int(partida.get("producto_id"))
            cantidad = Decimal(str(partida.get("cantidad", "0")))
        except (TypeError, ValueError, ArithmeticError):
            raise ErrorConclusionVisita("Revisa el producto y la cantidad solicitada.")
        if cantidad <= Decimal("0.00"):
            raise ErrorConclusionVisita("Todas las cantidades deben ser mayores a cero.")
        partidas_limpias.append(
            (producto_id, cantidad, (partida.get("observaciones") or "").strip())
        )
    if not partidas_limpias:
        raise ErrorConclusionVisita("Agrega al menos un material o herramienta.")

    productos = {
        producto.pk: producto
        for producto in ProductoAlmacen.objects.filter(
            pk__in={item[0] for item in partidas_limpias}, activo=True
        )
    }
    if len(productos) != len({item[0] for item in partidas_limpias}):
        raise ErrorConclusionVisita("Uno de los productos no existe o está inactivo.")
    if any(
        producto.tipo_control == ProductoAlmacen.TipoControl.SIN_CLASIFICAR
        for producto in productos.values()
    ):
        raise ErrorConclusionVisita("Todos los productos deben estar clasificados.")

    siguiente_numero = (
        PreparacionServicioAlmacen.objects.filter(requisicion=requisicion).aggregate(
            numero=Max("numero_visita")
        )["numero"]
        or 0
    ) + 1
    preparacion = PreparacionServicioAlmacen.objects.create(
        requisicion=requisicion,
        numero_visita=siguiente_numero,
        estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        solicitada_por=usuario,
        fecha_solicitud=timezone.now(),
        observaciones=(observaciones or "").strip() or None,
    )
    for producto_id, cantidad, nota in partidas_limpias:
        producto = productos[producto_id]
        origen = (
            PreparacionServicioDetalle.Origen.HERRAMIENTA
            if producto.tipo_control == ProductoAlmacen.TipoControl.RETORNABLE
            else PreparacionServicioDetalle.Origen.EXTRA
        )
        PreparacionServicioDetalle.objects.create(
            preparacion=preparacion,
            producto=producto,
            origen=origen,
            cantidad_cotizada=Decimal("0.00"),
            cantidad_objetivo=cantidad,
            estado=PreparacionServicioDetalle.Estado.PENDIENTE,
            observaciones=nota or None,
            agregado_por=usuario,
        )
    return preparacion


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
        resumen = "Definición operativa registrada por Proyectos."
    if resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
        if not pendientes:
            raise ErrorConclusionVisita("Describe qué queda pendiente para la siguiente visita.")
    elif resultado == ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
        pass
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
