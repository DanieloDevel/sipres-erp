from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    CuarentenaAlmacen,
    ExistenciaAlmacen,
    IncidenciaDevolucionAlmacen,
)
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario


class ErrorResolucionAlmacen(ValueError):
    pass


ESTADOS_CUARENTENA_BLOQUEANTES = (
    CuarentenaAlmacen.Estado.PENDIENTE_REVISION,
    CuarentenaAlmacen.Estado.REPARACION,
)


def cuarentenas_bloqueantes_visita(preparacion):
    return CuarentenaAlmacen.objects.filter(
        detalle_devolucion__devolucion__vale__preparacion=preparacion,
        estado__in=ESTADOS_CUARENTENA_BLOQUEANTES,
    )


def cuarentenas_bloqueantes_servicio(expediente):
    return CuarentenaAlmacen.objects.filter(
        detalle_devolucion__devolucion__vale__preparacion__requisicion__expediente=expediente,
        estado__in=ESTADOS_CUARENTENA_BLOQUEANTES,
    )


@transaction.atomic
def resolver_cuarentena(cuarentena_id, accion, usuario, resolucion):
    texto = (resolucion or "").strip()
    if not texto:
        raise ErrorResolucionAlmacen("Describe la revisión y el motivo de la decisión.")

    cuarentena = CuarentenaAlmacen.objects.select_for_update().select_related(
        "existencia_origen", "detalle_devolucion"
    ).get(pk=cuarentena_id)
    estado_anterior = cuarentena.estado

    if cuarentena.estado in {CuarentenaAlmacen.Estado.REINTEGRADA, CuarentenaAlmacen.Estado.BAJA}:
        raise ErrorResolucionAlmacen("Esta cuarentena ya tiene una resolución definitiva.")

    solicitud_baja = getattr(cuarentena, "solicitud_baja", None)
    if solicitud_baja and solicitud_baja.baja.estado != solicitud_baja.baja.Estado.CANCELADA:
        raise ErrorResolucionAlmacen(
            "Este material ya forma parte de una relación de baja y debe resolverse desde ese expediente."
        )

    if accion == "REPARACION":
        cuarentena.estado = CuarentenaAlmacen.Estado.REPARACION
        cuarentena.fecha_resolucion = None
    elif accion == "REINTEGRAR":
        existencia = ExistenciaAlmacen.objects.select_for_update().get(pk=cuarentena.existencia_origen_id)
        if not existencia.activo:
            raise ErrorResolucionAlmacen("La existencia de origen está inactiva.")
        existencia.cantidad_total += cuarentena.cantidad
        existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
        cuarentena.estado = CuarentenaAlmacen.Estado.REINTEGRADA
        cuarentena.fecha_resolucion = timezone.now()
    elif accion == "BAJA":
        raise ErrorResolucionAlmacen(
            "La baja requiere generar la relación y cargar el formato firmado por Dirección."
        )
    else:
        raise ErrorResolucionAlmacen("La acción de cuarentena no es válida.")

    cuarentena.resolucion = texto
    cuarentena.resuelta_por = usuario
    cuarentena.save(update_fields=["estado", "resolucion", "resuelta_por", "fecha_resolucion", "actualizado_en"])

    if accion == "REINTEGRAR":
        IncidenciaDevolucionAlmacen.objects.filter(
            detalle_vale=cuarentena.detalle_devolucion.detalle_vale,
            devolucion=cuarentena.detalle_devolucion.devolucion,
            estado=IncidenciaDevolucionAlmacen.Estado.ABIERTA,
        ).update(
            estado=IncidenciaDevolucionAlmacen.Estado.RESUELTA,
            resolucion=texto,
            resuelta_por=usuario,
            fecha_resolucion=cuarentena.fecha_resolucion,
            actualizado_en=timezone.now(),
        )
    registrar_evento_inventario(
        accion="CUARENTENA_RESUELTA",
        descripcion="Se registró una resolución de cuarentena de inventario.",
        entidad_tipo="CuarentenaAlmacen", entidad_id=cuarentena.pk,
        entidad_etiqueta=f"Cuarentena {cuarentena.pk}", actor=usuario,
        antes={"estado": estado_anterior}, despues={"estado": cuarentena.estado},
        referencias={"cuarentena_id": cuarentena.pk,
                     "existencia_id": cuarentena.existencia_origen_id},
        metadatos={"cantidad": cuarentena.cantidad,
                   "accion_resolucion": accion, "motivo_registrado": True},
        clave_deduplicacion=(f"almacen:cuarentena:{cuarentena.pk}:{cuarentena.estado}"
                             if cuarentena.estado in {CuarentenaAlmacen.Estado.REINTEGRADA,
                                                      CuarentenaAlmacen.Estado.BAJA} else None),
    )
    return cuarentena


@transaction.atomic
def resolver_incidencia(incidencia_id, accion, usuario, resolucion):
    texto = (resolucion or "").strip()
    if not texto:
        raise ErrorResolucionAlmacen("Describe el motivo de la resolución.")
    incidencia = IncidenciaDevolucionAlmacen.objects.select_for_update().get(pk=incidencia_id)
    estado_anterior = incidencia.estado
    if incidencia.estado != IncidenciaDevolucionAlmacen.Estado.ABIERTA:
        raise ErrorResolucionAlmacen("Esta incidencia ya no está abierta.")
    if accion == "RESOLVER":
        incidencia.estado = IncidenciaDevolucionAlmacen.Estado.RESUELTA
    elif accion == "CANCELAR":
        raise ErrorResolucionAlmacen(
            "Una captura incorrecta debe tramitarse desde Correcciones de devoluciones."
        )
    else:
        raise ErrorResolucionAlmacen("La acción de incidencia no es válida.")
    incidencia.resolucion = texto
    incidencia.resuelta_por = usuario
    incidencia.fecha_resolucion = timezone.now()
    incidencia.save(update_fields=["estado", "resolucion", "resuelta_por", "fecha_resolucion", "actualizado_en"])
    registrar_evento_inventario(
        accion="INCIDENCIA_INVENTARIO_RESUELTA",
        descripcion="Se resolvió una incidencia de inventario.",
        entidad_tipo="IncidenciaDevolucionAlmacen", entidad_id=incidencia.pk,
        entidad_etiqueta=f"Incidencia {incidencia.pk}", actor=usuario,
        antes={"estado": estado_anterior}, despues={"estado": incidencia.estado},
        referencias={"incidencia_id": incidencia.pk},
        metadatos={"accion_resolucion": accion, "motivo_registrado": True},
        clave_deduplicacion=f"almacen:incidencia:resuelta:{incidencia.pk}",
    )
    return incidencia
