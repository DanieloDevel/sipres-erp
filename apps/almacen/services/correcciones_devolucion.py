from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    CorreccionDevolucionAlmacen, CuarentenaAlmacen, DevolucionAlmacenDetalle,
    ExistenciaAlmacen, IncidenciaDevolucionAlmacen,
    PrestamoHerramientaAlmacen, ValeSalidaAlmacen,
)


class ErrorCorreccionDevolucion(ValueError):
    pass


@transaction.atomic
def solicitar_correccion_devolucion(usuario, motivo, detalle_id=None, incidencia_id=None):
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorCorreccionDevolucion("Describe el error que debe corregirse.")
    if bool(detalle_id) == bool(incidencia_id):
        raise ErrorCorreccionDevolucion("Selecciona un solo registro para corregir.")
    datos = {"motivo": motivo, "solicitada_por": usuario}
    if detalle_id:
        detalle = DevolucionAlmacenDetalle.objects.select_for_update().select_related("devolucion__vale").get(pk=detalle_id)
        if detalle.anulada:
            raise ErrorCorreccionDevolucion("Este registro ya fue anulado.")
        if hasattr(detalle.devolucion.vale, "conclusion_visita"):
            raise ErrorCorreccionDevolucion("La visita ya tiene conclusión y no admite una corrección ordinaria.")
        datos["detalle_devolucion"] = detalle
    else:
        incidencia = IncidenciaDevolucionAlmacen.objects.select_for_update().select_related("vale").get(pk=incidencia_id)
        if incidencia.tipo != IncidenciaDevolucionAlmacen.Tipo.PERDIDA:
            raise ErrorCorreccionDevolucion("Esta vía sólo corrige reportes de pérdida.")
        if incidencia.estado == IncidenciaDevolucionAlmacen.Estado.CANCELADA:
            raise ErrorCorreccionDevolucion("El reporte ya fue cancelado.")
        if hasattr(incidencia.vale, "conclusion_visita"):
            raise ErrorCorreccionDevolucion("La visita ya tiene conclusión y no admite una corrección ordinaria.")
        datos["incidencia_perdida"] = incidencia
    return CorreccionDevolucionAlmacen.objects.create(**datos)


@transaction.atomic
def resolver_correccion_devolucion(correccion_id, usuario, decision, resolucion):
    resolucion = (resolucion or "").strip()
    if not resolucion:
        raise ErrorCorreccionDevolucion("Escribe el dictamen de autorización o rechazo.")
    correccion = CorreccionDevolucionAlmacen.objects.select_for_update().select_related(
        "detalle_devolucion__devolucion__vale", "incidencia_perdida__vale"
    ).get(pk=correccion_id)
    if correccion.estado != CorreccionDevolucionAlmacen.Estado.SOLICITADA:
        raise ErrorCorreccionDevolucion("La solicitud ya fue resuelta.")
    if correccion.solicitada_por_id == usuario.pk:
        raise ErrorCorreccionDevolucion("Debe autorizar una persona distinta de quien solicitó.")
    if decision == "RECHAZAR":
        correccion.estado = CorreccionDevolucionAlmacen.Estado.RECHAZADA
    elif decision == "AUTORIZAR":
        if correccion.detalle_devolucion_id:
            _anular_detalle(correccion.detalle_devolucion, usuario, resolucion)
            vale = correccion.detalle_devolucion.devolucion.vale
        else:
            incidencia = IncidenciaDevolucionAlmacen.objects.select_for_update().get(pk=correccion.incidencia_perdida_id)
            incidencia.estado = IncidenciaDevolucionAlmacen.Estado.CANCELADA
            incidencia.resolucion = f"Captura anulada por corrección autorizada: {resolucion}"
            incidencia.resuelta_por = usuario
            incidencia.fecha_resolucion = timezone.now()
            incidencia.save()
            vale = incidencia.vale
        vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO
        vale.fecha_visita_terminada = None
        vale.visita_terminada_por = None
        vale.save(update_fields=["estado", "fecha_visita_terminada", "visita_terminada_por", "actualizado_en"])
        correccion.estado = CorreccionDevolucionAlmacen.Estado.AUTORIZADA
    else:
        raise ErrorCorreccionDevolucion("La decisión no es válida.")
    correccion.resolucion = resolucion
    correccion.autorizada_por = usuario
    correccion.fecha_resolucion = timezone.now()
    correccion.save()
    return correccion


def _anular_detalle(detalle, usuario, resolucion):
    detalle = DevolucionAlmacenDetalle.objects.select_for_update().select_related("existencia_destino", "detalle_vale", "devolucion").get(pk=detalle.pk)
    cuarentena = getattr(detalle, "cuarentena", None)
    if cuarentena:
        if cuarentena.estado in {CuarentenaAlmacen.Estado.REINTEGRADA, CuarentenaAlmacen.Estado.BAJA}:
            raise ErrorCorreccionDevolucion("La cuarentena ya fue reintegrada o dada de baja.")
        cuarentena.estado = CuarentenaAlmacen.Estado.ANULADA
        cuarentena.resolucion = f"Captura anulada por corrección: {resolucion}"
        cuarentena.resuelta_por = usuario
        cuarentena.fecha_resolucion = timezone.now()
        cuarentena.save()
        IncidenciaDevolucionAlmacen.objects.filter(devolucion=detalle.devolucion, detalle_vale=detalle.detalle_vale).update(estado=IncidenciaDevolucionAlmacen.Estado.CANCELADA, resolucion=f"Captura anulada: {resolucion}", resuelta_por=usuario, fecha_resolucion=timezone.now())
    if detalle.condicion == DevolucionAlmacenDetalle.Condicion.BUENO:
        existencia = ExistenciaAlmacen.objects.select_for_update().get(pk=detalle.existencia_destino_id)
        if existencia.cantidad_disponible < detalle.cantidad:
            raise ErrorCorreccionDevolucion("La cantidad recibida ya fue reservada o utilizada.")
        existencia.cantidad_total -= detalle.cantidad
        existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
    prestamo = PrestamoHerramientaAlmacen.objects.select_for_update().filter(detalle_vale=detalle.detalle_vale).first()
    if prestamo and detalle.condicion != DevolucionAlmacenDetalle.Condicion.CONSUMIDO:
        prestamo.cantidad_devuelta -= detalle.cantidad
        prestamo.estado = PrestamoHerramientaAlmacen.Estado.PRESTADO if prestamo.cantidad_devuelta == 0 else PrestamoHerramientaAlmacen.Estado.DEVOLUCION_PARCIAL
        prestamo.save(update_fields=["cantidad_devuelta", "estado", "actualizado_en"])
    detalle.anulada = True
    detalle.anulada_en = timezone.now()
    detalle.save(update_fields=["anulada", "anulada_en"])
