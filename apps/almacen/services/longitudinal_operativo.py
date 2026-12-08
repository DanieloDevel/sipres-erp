from dataclasses import dataclass
from decimal import Decimal
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.almacen.models import (
    DevolucionAlmacen,
    DevolucionLongitudinalAlmacenDetalle,
    CuarentenaAlmacen,
    ExistenciaAlmacen,
    MovimientoLongitudinalAlmacen,
    PlanInventarioLongitudinal,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaLongitudinalAlmacen,
    ReservaMaterialAlmacen,
    UnidadLongitudinalAlmacen,
    UnidadMedidaAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenDetalle,
    ValeSalidaLongitudinalDetalle,
)
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario
from apps.sistema.services.auditoria_operativa import registrar_politica_evento

# Contratos específicos, sin relajar la lista de campos permitidos global.
registrar_politica_evento(
    "CONTROL_LONGITUDINAL_ACTIVADO",
    despues=("control_longitudinal",),
    referencias=("producto_id", "plan_id"),
    metadatos=(
        "total_unidades", "saldo_convencional_anterior",
        "metraje_activado", "unidad_anterior",
    ),
)
registrar_politica_evento(
    "RESERVA_LONGITUDINAL_REGISTRADA",
    antes=("metraje_aplicado",), despues=("metraje_aplicado",),
    referencias=("detalle_preparacion_id", "preparacion_id", "requisicion_id", "unidad_ids"),
    metadatos=("metraje_fisico", "metraje_aplicado"),
)

from .precision_cantidades import metraje_decimal
from .saldos_longitudinales import sincronizar_existencias_longitudinales


CERO = Decimal("0.000")
NAMESPACE_MOVIMIENTO = uuid.UUID("8f5b84c6-b56f-4ff9-9286-935a76c4b8d8")


class ErrorOperacionLongitudinal(ValueError):
    """Una regla física longitudinal impidió completar la operación."""


@dataclass(frozen=True)
class ResultadoReservaLongitudinal:
    metraje_fisico: Decimal
    metraje_aplicado: Decimal
    metraje_reservado_aplicado: Decimal
    metraje_pendiente: Decimal
    total_unidades: int
    completa: bool
    sin_cambios: bool = False


def _uuid_movimiento(*partes):
    return uuid.uuid5(NAMESPACE_MOVIMIENTO, ":".join(str(p) for p in partes))


def _fotografia_convencional_vigente(plan, producto, existencias):
    """Comprueba que el saldo medido no cambió antes de la activación."""
    fotografia = plan.fotografia if isinstance(plan.fotografia, dict) else {}
    if (fotografia.get("unidad_id") != producto.unidad_id
            or fotografia.get("unidad") != producto.unidad.nombre):
        raise ErrorOperacionLongitudinal(
            "La unidad de medida cambió después de la medición. Revisa el plan antes de activar."
        )
    posiciones = fotografia.get("posiciones")
    if not isinstance(posiciones, list):
        raise ErrorOperacionLongitudinal(
            "El plan no conserva una fotografía válida del inventario convencional."
        )
    actual = {
        item.pk: (
            item.ubicacion_id,
            str(item.cantidad_total),
            str(item.cantidad_reservada),
            str(item.cantidad_disponible),
            bool(item.activo),
        )
        for item in existencias
    }
    esperado = {
        int(item["id"]): (
            int(item["ubicacion_id"]),
            str(Decimal(item["total"])),
            str(Decimal(item["reservado"])),
            str(Decimal(item["disponible"])),
            bool(item["activo"]),
        )
        for item in posiciones
    }
    if actual != esperado:
        raise ErrorOperacionLongitudinal(
            "El inventario convencional cambió después de la medición. "
            "Registra una nueva medición antes de activar."
        )
    return fotografia


def _validar_sin_obligaciones_convencionales(producto, existencias):
    if any(item.cantidad_reservada != CERO for item in existencias):
        raise ErrorOperacionLongitudinal(
            "No puede activarse mientras existan cantidades convencionales reservadas."
        )
    if ReservaMaterialAlmacen.objects.select_for_update().filter(
        existencia__producto=producto,
        estado=ReservaMaterialAlmacen.Estado.ACTIVA,
    ).exists():
        raise ErrorOperacionLongitudinal(
            "No puede activarse mientras existan reservas convencionales activas."
        )
    if ValeSalidaAlmacenDetalle.objects.select_for_update().filter(
        producto=producto,
        vale__estado=ValeSalidaAlmacen.Estado.ENTREGADO,
    ).exists():
        raise ErrorOperacionLongitudinal(
            "No puede activarse mientras exista material entregado pendiente de conciliación."
        )
    if CuarentenaAlmacen.objects.select_for_update().filter(
        producto=producto,
        estado__in=[
            CuarentenaAlmacen.Estado.PENDIENTE_REVISION,
            CuarentenaAlmacen.Estado.REPARACION,
        ],
    ).exists():
        raise ErrorOperacionLongitudinal(
            "No puede activarse mientras exista material convencional en cuarentena."
        )


def _validar_detalle_longitudinal(detalle):
    from .reservas import _validar_preparacion_modificable

    _validar_preparacion_modificable(detalle, permitir_longitudinal=True)
    producto = detalle.producto
    if not producto.es_longitudinal or not producto.control_longitudinal:
        raise ErrorOperacionLongitudinal(
            "La partida no tiene habilitado el control longitudinal operativo."
        )
    if producto.unidad.clave != "M":
        raise ErrorOperacionLongitudinal(
            "El producto longitudinal debe utilizar la unidad M (Metro)."
        )


def _estado_detalle(detalle, reservado):
    objetivo = detalle.cantidad_objetivo or CERO
    if objetivo > CERO and reservado >= objetivo:
        estado = PreparacionServicioDetalle.Estado.APARTADO
    elif reservado > CERO:
        estado = PreparacionServicioDetalle.Estado.PARCIAL
    else:
        estado = PreparacionServicioDetalle.Estado.PENDIENTE
    if detalle.estado != estado:
        detalle.estado = estado
        detalle.save(update_fields=["estado", "actualizado_en"])
    return estado


def _resultado_reserva(detalle, reservas, metraje_fisico=CERO, metraje_aplicado=CERO, **extra):
    reservado = sum((item.metraje_aplicado for item in reservas), CERO)
    objetivo = detalle.cantidad_objetivo or CERO
    pendiente = max(objetivo - reservado, CERO)
    return ResultadoReservaLongitudinal(
        metraje_fisico=metraje_fisico,
        metraje_aplicado=metraje_aplicado,
        metraje_reservado_aplicado=reservado,
        metraje_pendiente=pendiente,
        total_unidades=len(reservas),
        completa=objetivo > CERO and pendiente == CERO,
        **extra,
    )


def activar_catalogo_longitudinal_vacio(producto, usuario):
    """Alta inicial: el producto está bloqueado por registrar_unidad.

    No transforma un saldo, un plan ni un compromiso histórico.
    Los catálogos con antecedentes conservan su regularización explícita.
    """
    from .entradas_inventario import usuario_puede_registrar_entrada_manual
    from ..models import MovimientoInventarioAlmacen, RegularizacionLongitudinalAlmacen
    if not usuario_puede_registrar_entrada_manual(usuario):
        raise PermissionDenied
    if producto.control_longitudinal or not producto.es_longitudinal or not producto.activo:
        return False
    if (ExistenciaAlmacen.objects.filter(producto=producto).exclude(cantidad_total=CERO, cantidad_reservada=CERO, cantidad_disponible=CERO).exists()
        or PlanInventarioLongitudinal.objects.filter(producto=producto).exists()
        or RegularizacionLongitudinalAlmacen.objects.filter(producto=producto).exists()
        or UnidadLongitudinalAlmacen.objects.filter(existencia__producto=producto).exists()
        or MovimientoInventarioAlmacen.objects.filter(existencia__producto=producto).exists()
        or PreparacionServicioDetalle.objects.filter(producto=producto).exists()
        or ValeSalidaAlmacenDetalle.objects.filter(producto=producto).exists()
        or CuarentenaAlmacen.objects.filter(producto=producto).exists()
        or ReservaMaterialAlmacen.objects.filter(existencia__producto=producto).exists()):
        return False
    metro = UnidadMedidaAlmacen.objects.select_for_update().filter(clave="M", activo=True).first()
    if metro is None:
        raise ValidationError("Se requiere la unidad M (Metro) activa.")
    unidad_anterior = producto.unidad.nombre
    producto.unidad = metro
    producto.control_longitudinal = True
    producto.activacion_longitudinal_en = timezone.now()
    producto._activar_longitudinal_autorizado = True
    try:
        producto.save(update_fields=["unidad", "control_longitudinal", "activacion_longitudinal_en", "actualizado_en"])
    finally:
        producto._activar_longitudinal_autorizado = False
    registrar_evento_inventario(
        accion="CONTROL_LONGITUDINAL_ACTIVADO",
        descripcion="Inicio del inventario longitudinal de un catálogo vacío y sin antecedentes.",
        entidad_tipo="ProductoAlmacen", entidad_id=producto.pk, entidad_etiqueta=str(producto),
        actor=usuario, despues={"control_longitudinal": True},
        referencias={"producto_id": producto.pk},
        metadatos={"total_unidades": 0, "saldo_convencional_anterior": "0.000", "metraje_activado": "0.000", "unidad_anterior": unidad_anterior},
        clave_deduplicacion=f"almacen:longitudinal:activacion:{producto.pk}",
    )
    return True


@transaction.atomic
def activar_control_longitudinal(producto_id, usuario):
    """Convierte explícitamente el saldo agregado a metraje físico verificado."""

    if not usuario or not getattr(usuario, "is_active", False) or not getattr(usuario, "is_superuser", False):
        raise PermissionDenied("La activación requiere autorización administrativa.")
    producto = (
        ProductoAlmacen.objects.select_for_update()
        .select_related("unidad")
        .get(pk=producto_id)
    )
    if producto.control_longitudinal:
        return producto, False
    if not producto.es_longitudinal:
        raise ErrorOperacionLongitudinal(
            "Primero confirma explícitamente la modalidad longitudinal."
        )
    if not producto.activo:
        raise ErrorOperacionLongitudinal("El producto está inactivo.")
    metro = UnidadMedidaAlmacen.objects.select_for_update().filter(clave="M", activo=True).first()
    if metro is None or metro.clave != "M":
        raise ErrorOperacionLongitudinal("Se requiere una unidad M (Metro) activa en el catálogo.")

    try:
        plan = PlanInventarioLongitudinal.objects.select_for_update().get(
            producto=producto
        )
    except PlanInventarioLongitudinal.DoesNotExist as exc:
        raise ErrorOperacionLongitudinal(
            "El producto no tiene un plan longitudinal capturado."
        ) from exc

    unidades = list(
        UnidadLongitudinalAlmacen.objects.select_for_update()
        .select_related("ubicacion_preparatoria")
        .filter(plan_preparatorio=plan)
        .order_by("pk")
    )
    if not unidades:
        raise ErrorOperacionLongitudinal(
            "El plan no contiene unidades físicas verificadas."
        )

    existencias = list(
        ExistenciaAlmacen.objects.select_for_update()
        .filter(producto=producto)
        .order_by("pk")
    )
    fotografia = _fotografia_convencional_vigente(plan, producto, existencias)
    _validar_sin_obligaciones_convencionales(producto, existencias)
    if producto.unidad_id != metro.pk and PreparacionServicioDetalle.objects.select_for_update().filter(
        producto=producto,
        preparacion__estado__in=[
            PreparacionServicioAlmacen.Estado.PENDIENTE,
            PreparacionServicioAlmacen.Estado.EN_PREPARACION,
            PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL,
            PreparacionServicioAlmacen.Estado.LISTA_ENTREGA,
        ],
    ).exists():
        raise ErrorOperacionLongitudinal("Hay preparaciones pendientes en la unidad anterior.")
    if UnidadLongitudinalAlmacen.objects.select_for_update().filter(existencia__producto=producto).exists():
        raise ErrorOperacionLongitudinal("Existen unidades fuera del plan; requiere revisión previa.")
    por_ubicacion = {x.ubicacion_id: x for x in existencias}
    for unidad in unidades:
        posicion = por_ubicacion.get(unidad.ubicacion_preparatoria_id)
        if not unidad.ubicacion_preparatoria.es_operativa or (posicion and not posicion.activo):
            raise ErrorOperacionLongitudinal("Existe una unidad medida en una posición inactiva.")
    saldo_anterior = sum((item.cantidad_total for item in existencias), CERO)
    metraje_activado = sum((item.metraje_actual for item in unidades), CERO)

    producto.unidad = metro
    producto.control_longitudinal = True
    producto.activacion_longitudinal_en = timezone.now()
    producto._activar_longitudinal_autorizado = True
    try:
        producto.save(update_fields=["unidad", "control_longitudinal", "activacion_longitudinal_en", "actualizado_en"])
    finally:
        producto._activar_longitudinal_autorizado = False

    existencias_por_ubicacion = {item.ubicacion_id: item for item in existencias}
    for unidad in unidades:
        existencia = existencias_por_ubicacion.get(unidad.ubicacion_preparatoria_id)
        if existencia is None:
            existencia = ExistenciaAlmacen(
                producto=producto,
                ubicacion=unidad.ubicacion_preparatoria,
                cantidad_total=CERO,
                cantidad_reservada=CERO,
                cantidad_disponible=CERO,
            )
            existencia._sincronizacion_longitudinal_autorizada = True
            existencia.save()
            existencias_por_ubicacion[existencia.ubicacion_id] = existencia
        unidad.existencia = existencia
        unidad.plan_preparatorio = None
        unidad.ubicacion_preparatoria = None
        unidad._permitir_activacion_operativa = True
        unidad.save(
            update_fields=[
                "existencia",
                "plan_preparatorio",
                "ubicacion_preparatoria",
                "actualizado_en",
            ]
        )
        MovimientoLongitudinalAlmacen.objects.get_or_create(
            clave_idempotencia=_uuid_movimiento("ACTIVACION", producto.pk, unidad.pk),
            defaults={
                "unidad": unidad,
                "tipo": "ENTRADA",
                "metraje_anterior": CERO,
                "metraje_posterior": unidad.metraje_actual,
                "referencia": f"Activación longitudinal producto {producto.codigo}",
                "detalle_preparatorio": {
                    "plan_id": plan.pk,
                    "producto_id": producto.pk,
                },
                "registrado_por": usuario,
            },
        )

    sincronizar_existencias_longitudinales(producto.pk)

    registrar_evento_inventario(
        accion="CONTROL_LONGITUDINAL_ACTIVADO",
        descripcion="Se activó el control por unidad física longitudinal.",
        entidad_tipo="ProductoAlmacen",
        entidad_id=producto.pk,
        entidad_etiqueta=str(producto),
        actor=usuario,
        despues={"control_longitudinal": True},
        referencias={"producto_id": producto.pk, "plan_id": plan.pk},
        metadatos={
            "total_unidades": len(unidades),
            "saldo_convencional_anterior": str(saldo_anterior),
            "metraje_activado": str(metraje_activado),
            "unidad_anterior": fotografia.get("unidad", ""),
        },
        clave_deduplicacion=f"almacen:longitudinal:activacion:{producto.pk}",
    )
    return producto, True


def unidades_disponibles_detalle(detalle):
    if not isinstance(detalle, PreparacionServicioDetalle):
        detalle = PreparacionServicioDetalle.objects.select_related("producto").get(
            pk=detalle
        )
    if not detalle.producto_id or not detalle.producto.control_longitudinal:
        return UnidadLongitudinalAlmacen.objects.none()
    from .requisiciones_longitudinales import unidades_disponibles_producto
    return unidades_disponibles_producto(detalle.producto).order_by("metraje_actual", "identificador")


@transaction.atomic
def reservar_unidades_longitudinales(
    detalle_id, unidades_ids, usuario, clave_idempotencia
):
    try:
        clave = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ErrorOperacionLongitudinal("Clave de operación inválida.") from exc

    detalle = (
        PreparacionServicioDetalle.objects.select_for_update()
        .select_related("preparacion__requisicion__expediente", "producto__unidad")
        .get(pk=detalle_id)
    )
    _validar_detalle_longitudinal(detalle)
    objetivo = metraje_decimal(detalle.cantidad_objetivo)

    existentes = list(
        ReservaLongitudinalAlmacen.objects.select_for_update()
        .filter(detalle_preparacion=detalle, estado=ReservaLongitudinalAlmacen.Estado.ACTIVA)
        .select_related("unidad")
        .order_by("pk")
    )
    repetida = ReservaLongitudinalAlmacen.objects.filter(
        clave_idempotencia=clave
    ).first()
    if repetida:
        if repetida.detalle_preparacion_id != detalle.pk:
            raise ErrorOperacionLongitudinal(
                "La clave de operación ya pertenece a otra partida."
            )
        _estado_detalle(detalle, sum((r.metraje_aplicado for r in existentes), CERO))
        return _resultado_reserva(detalle, existentes, sin_cambios=True)

    reservado = sum((item.metraje_aplicado for item in existentes), CERO)
    pendiente = max(objetivo - reservado, CERO)
    if objetivo <= CERO or reservado > objetivo:
        raise ErrorOperacionLongitudinal("La partida no conserva un requerimiento válido.")

    try:
        ids = [int(item) for item in unidades_ids]
    except (TypeError, ValueError) as exc:
        raise ErrorOperacionLongitudinal("Selección de unidades inválida.") from exc
    if not ids or len(ids) != len(set(ids)):
        raise ErrorOperacionLongitudinal(
            "Selecciona al menos una unidad física, sin duplicados."
        )

    unidades = list(
        UnidadLongitudinalAlmacen.objects.select_for_update()
        .select_related("existencia__ubicacion")
        .filter(pk__in=ids)
        .order_by("pk")
    )
    if len(unidades) != len(ids):
        raise ErrorOperacionLongitudinal("Una unidad seleccionada ya no existe.")

    creadas = []
    fisico = CERO
    aplicado = CERO
    # Bloquear en orden de PK; aplicar en el orden explícito del formulario.
    por_id = {unidad.pk: unidad for unidad in unidades}
    for indice, unidad_id in enumerate(ids):
        unidad = por_id[unidad_id]
        if (
            not unidad.existencia_id
            or not unidad.existencia.es_operativa
            or unidad.existencia.producto_id != detalle.producto_id
            or unidad.estado_operativo
            != UnidadLongitudinalAlmacen.EstadoOperativo.DISPONIBLE
            or unidad.metraje_actual <= CERO
        ):
            raise ErrorOperacionLongitudinal(
                f"La unidad {unidad.identificador} ya no está disponible."
            )
        asignado = min(unidad.metraje_actual, pendiente)
        clave_reserva = clave if not creadas else _uuid_movimiento(clave, indice)
        try:
            reserva = ReservaLongitudinalAlmacen.objects.create(
                detalle_preparacion=detalle,
                unidad=unidad,
                metraje_fisico=unidad.metraje_actual,
                metraje_aplicado=asignado,
                clave_idempotencia=clave_reserva,
                reservada_por=usuario,
            )
        except IntegrityError as exc:
            raise ErrorOperacionLongitudinal(
                f"La unidad {unidad.identificador} fue reservada por otra operación."
            ) from exc
        unidad.estado_operativo = UnidadLongitudinalAlmacen.EstadoOperativo.RESERVADO
        unidad.save(update_fields=["estado_operativo", "actualizado_en"])
        MovimientoLongitudinalAlmacen.objects.create(
            unidad=unidad,
            tipo="RESERVA",
            metraje_anterior=unidad.metraje_actual,
            metraje_posterior=unidad.metraje_actual,
            clave_idempotencia=_uuid_movimiento("RESERVA", reserva.pk),
            referencia=detalle.preparacion.requisicion.folio,
            detalle_preparatorio={
                "reserva_id": reserva.pk,
                "detalle_preparacion_id": detalle.pk,
                "metraje_aplicado": str(asignado),
            },
            registrado_por=usuario,
        )
        creadas.append(reserva)
        fisico += unidad.metraje_actual
        aplicado += asignado
        pendiente -= asignado

    sincronizar_existencias_longitudinales(detalle.producto_id)

    existentes.extend(creadas)
    reservado += aplicado
    _estado_detalle(detalle, reservado)
    registrar_evento_inventario(
        accion="RESERVA_LONGITUDINAL_REGISTRADA",
        descripcion="Se reservaron unidades físicas longitudinales para un servicio.",
        entidad_tipo="PreparacionServicioDetalle",
        entidad_id=detalle.pk,
        entidad_etiqueta=str(detalle.producto),
        actor=usuario,
        antes={"metraje_aplicado": str(reservado - aplicado)},
        despues={"metraje_aplicado": str(reservado)},
        referencias={
            "detalle_preparacion_id": detalle.pk,
            "preparacion_id": detalle.preparacion_id,
            "requisicion_id": detalle.preparacion.requisicion_id,
            "unidad_ids": [item.unidad_id for item in creadas],
        },
        metadatos={
            "metraje_fisico": str(fisico),
            "metraje_aplicado": str(aplicado),
        },
        documento_referencia=detalle.preparacion.requisicion.folio,
        expediente_id=detalle.preparacion.requisicion.expediente_id,
        clave_deduplicacion=f"almacen:longitudinal:reserva:{clave}",
    )
    return _resultado_reserva(detalle, existentes, fisico, aplicado)


@transaction.atomic
def liberar_reservas_longitudinales(detalle_id, usuario):
    detalle = (
        PreparacionServicioDetalle.objects.select_for_update()
        .select_related("preparacion", "producto__unidad")
        .get(pk=detalle_id)
    )
    _validar_detalle_longitudinal(detalle)
    reservas = list(
        ReservaLongitudinalAlmacen.objects.select_for_update()
        .select_related("unidad")
        .filter(detalle_preparacion=detalle, estado=ReservaLongitudinalAlmacen.Estado.ACTIVA)
        .order_by("unidad_id", "pk")
    )
    if not reservas:
        _estado_detalle(detalle, CERO)
        return _resultado_reserva(detalle, [], sin_cambios=True)
    if any(hasattr(item, "detalle_vale") for item in reservas):
        raise ErrorOperacionLongitudinal(
            "Las unidades ya forman parte de un vale y no pueden liberarse."
        )
    ahora = timezone.now()
    for reserva in reservas:
        unidad = UnidadLongitudinalAlmacen.objects.select_for_update().get(
            pk=reserva.unidad_id
        )
        if unidad.estado_operativo != UnidadLongitudinalAlmacen.EstadoOperativo.RESERVADO:
            raise ErrorOperacionLongitudinal(
                f"La unidad {unidad.identificador} no conserva el estado reservado."
            )
        unidad.estado_operativo = UnidadLongitudinalAlmacen.EstadoOperativo.DISPONIBLE
        unidad.save(update_fields=["estado_operativo", "actualizado_en"])
        reserva.estado = ReservaLongitudinalAlmacen.Estado.LIBERADA
        reserva.liberada_por = usuario
        reserva.fecha_liberacion = ahora
        reserva.save(
            update_fields=["estado", "liberada_por", "fecha_liberacion", "actualizado_en"]
        )
        MovimientoLongitudinalAlmacen.objects.create(
            unidad=unidad,
            tipo="LIBERACION",
            metraje_anterior=unidad.metraje_actual,
            metraje_posterior=unidad.metraje_actual,
            clave_idempotencia=_uuid_movimiento("LIBERACION", reserva.pk),
            referencia=str(detalle.preparacion),
            detalle_preparatorio={"reserva_id": reserva.pk},
            registrado_por=usuario,
        )
    sincronizar_existencias_longitudinales(detalle.producto_id)
    _estado_detalle(detalle, CERO)
    return _resultado_reserva(
        detalle,
        [],
        metraje_fisico=sum((item.metraje_fisico for item in reservas), CERO),
        metraje_aplicado=sum((item.metraje_aplicado for item in reservas), CERO),
    )


def metraje_pendiente_devolucion_longitudinal(detalle_vale):
    try:
        devolucion = detalle_vale.detalle_devolucion
    except DevolucionLongitudinalAlmacenDetalle.DoesNotExist:
        return detalle_vale.metraje_fisico or CERO
    if devolucion.conciliada:
        return CERO
    return devolucion.metraje_diferencia or CERO


@transaction.atomic
def registrar_devolucion_longitudinal(
    vale_id, usuario, clave_idempotencia, partidas, observaciones="", finalizar_si_completa=True,
    foto_general=None, exigir_evidencia=False,
):
    try:
        clave = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ErrorOperacionLongitudinal("Clave de devolución inválida.") from exc

    vale = ValeSalidaAlmacen.objects.select_for_update().get(pk=vale_id)
    existente = DevolucionAlmacen.objects.filter(clave_idempotencia=clave).first()
    if existente:
        if existente.vale_id != vale.pk:
            raise ErrorOperacionLongitudinal(
                "La clave de devolución ya pertenece a otro vale."
            )
        return existente, True
    if vale.estado != ValeSalidaAlmacen.Estado.ENTREGADO:
        raise ErrorOperacionLongitudinal(
            "Solo se concilian unidades de un vale entregado."
        )
    if not partidas:
        raise ErrorOperacionLongitudinal(
            "Captura al menos una unidad longitudinal para conciliar."
        )

    ids = {int(item) for item in partidas}
    detalles = {
        item.pk: item
        for item in ValeSalidaLongitudinalDetalle.objects.select_for_update()
        .select_related("unidad", "producto")
        .filter(vale=vale, pk__in=ids)
        .order_by("pk")
    }
    if len(detalles) != len(ids):
        raise ErrorOperacionLongitudinal(
            "Una unidad longitudinal no pertenece al vale indicado."
        )
    if DevolucionLongitudinalAlmacenDetalle.objects.filter(
        detalle_vale_id__in=ids
    ).exists():
        raise ErrorOperacionLongitudinal(
            "Una unidad seleccionada ya tiene devolución registrada."
        )

    devolucion = DevolucionAlmacen.objects.create(
        vale=vale,
        clave_idempotencia=clave,
        recibida_por=usuario,
        observaciones=(observaciones or "").strip() or None,
    )
    hay_regreso_fisico = False
    for detalle_id, datos in partidas.items():
        detalle = detalles[int(detalle_id)]
        unidad = UnidadLongitudinalAlmacen.objects.select_for_update().get(
            pk=detalle.unidad_id
        )
        if unidad.estado_operativo != UnidadLongitudinalAlmacen.EstadoOperativo.ENTREGADO:
            raise ErrorOperacionLongitudinal(
                f"La unidad {unidad.identificador} no está marcada como entregada."
            )
        principal = metraje_decimal(datos.get("metraje_recuperado", "0"), permite_cero=True)
        tramos = datos.get("tramos_recuperados", [])
        if not isinstance(tramos, (list, tuple)) or len(tramos) > 100:
            raise ErrorOperacionLongitudinal("Captura hasta 100 pedacerías individuales por presentación.")
        tramos = [metraje_decimal(valor) for valor in tramos]
        # Compatibilidad con el formulario anterior: un único tramo derivado.
        if datos.get("crear_tramo_recuperado") and principal > CERO:
            tramos.insert(0, principal)
            principal = CERO
        recuperado = principal + sum(tramos, CERO)
        hay_regreso_fisico = hay_regreso_fisico or recuperado > CERO
        if recuperado > detalle.metraje_fisico:
            raise ErrorOperacionLongitudinal(
                f"La suma recuperada de {detalle.identificador} supera lo entregado."
            )
        diferencia = detalle.metraje_fisico - recuperado
        destino = datos.get("destino_diferencia", "PENDIENTE")
        if destino not in DevolucionLongitudinalAlmacenDetalle.DestinoDiferencia.values:
            raise ErrorOperacionLongitudinal("Destino de diferencia inválido.")
        if diferencia == CERO:
            destino = "PENDIENTE"
        nota = (datos.get("observaciones") or "").strip()
        if diferencia > CERO and destino != "PENDIENTE" and not nota:
            raise ErrorOperacionLongitudinal("Explica el destino de la diferencia longitudinal.")

        existencia = None
        if recuperado > CERO:
            try:
                existencia = ExistenciaAlmacen.objects.select_for_update().select_related("ubicacion__almacen").get(
                    pk=int(datos.get("existencia_destino_id")), producto_id=detalle.producto_id, activo=True,
                )
                if not existencia.ubicacion.es_operativa:
                    raise ErrorOperacionLongitudinal("La ubicación de regreso no está operativa.")
            except (ExistenciaAlmacen.DoesNotExist, TypeError, ValueError) as exc:
                raise ErrorOperacionLongitudinal(
                    f"Selecciona una ubicación válida para {detalle.identificador}."
                ) from exc

        anterior = unidad.metraje_actual
        estado_anterior = unidad.estado_uso
        unidad.existencia = existencia if principal > CERO else unidad.existencia
        unidad.metraje_actual = principal
        if unidad.presentacion == "TRAMO":
            unidad.estado_uso = "PEDACERIA"
        elif principal != detalle.metraje_fisico or tramos:
            unidad.estado_uso = "USADO"
        unidad.estado_operativo = "DISPONIBLE" if principal > CERO else "AGOTADO"
        unidad.save(update_fields=["existencia", "metraje_actual", "estado_uso", "estado_operativo", "actualizado_en"])
        recuperadas = []
        if principal > CERO:
            recuperadas.append(unidad)
        for indice, metraje_tramo in enumerate(tramos):
            tramo = UnidadLongitudinalAlmacen.objects.create(
                existencia=existencia,
                presentacion="TRAMO", estado_uso="PEDACERIA", estado_operativo="DISPONIBLE",
                metraje_inicial=metraje_tramo, metraje_actual=metraje_tramo,
                unidad_origen=unidad, observaciones=nota, creado_por=usuario,
            )
            recuperadas.append(tramo)
            MovimientoLongitudinalAlmacen.objects.create(
                unidad=tramo, tipo="DERIVACION", metraje_anterior=CERO, metraje_posterior=metraje_tramo,
                clave_idempotencia=_uuid_movimiento("DERIVACION", clave, detalle.pk, indice),
                referencia=vale.folio,
                detalle_preparatorio={"unidad_origen_id": unidad.pk, "detalle_vale_id": detalle.pk},
                registrado_por=usuario,
            )
        fotografia = [{"unidad_id": item.pk, "identificador": item.identificador,
                        "estado_uso": item.estado_uso, "metraje": str(item.metraje_actual),
                        "ubicacion_id": item.existencia.ubicacion_id}
                       for item in recuperadas]
        unidad_recuperada = recuperadas[0] if recuperadas else None
        registro = DevolucionLongitudinalAlmacenDetalle.objects.create(
            devolucion=devolucion,
            detalle_vale=detalle,
            unidad_salida=unidad,
            unidad_recuperada=unidad_recuperada,
            existencia_destino=existencia,
            metraje_recuperado=recuperado,
            presentaciones_recuperadas=fotografia,
            metraje_diferencia=diferencia,
            destino_diferencia=destino,
            observaciones=(datos.get("observaciones") or "").strip(),
        )
        MovimientoLongitudinalAlmacen.objects.create(
            unidad=unidad,
            tipo="DEVOLUCION",
            metraje_anterior=anterior,
            metraje_posterior=unidad.metraje_actual,
            clave_idempotencia=_uuid_movimiento("DEVOLUCION", clave, detalle.pk),
            referencia=vale.folio,
            detalle_preparatorio={
                "devolucion_longitudinal_id": registro.pk,
                "estado_anterior": estado_anterior,
                "estado_posterior": unidad.estado_uso,
                "presentaciones_recuperadas": fotografia,
                "destino_diferencia": destino,
            },
            registrado_por=usuario,
        )

    from .devoluciones import obtener_evidencia_general_regreso, _validar_archivo_evidencia
    from ..models import EvidenciaDevolucionAlmacen
    evidencia = obtener_evidencia_general_regreso(vale)
    if exigir_evidencia and hay_regreso_fisico and not evidencia and not foto_general:
        raise ErrorOperacionLongitudinal("Adjunta la fotografía general del material recuperado.")
    if foto_general and not evidencia:
        _validar_archivo_evidencia(foto_general, "material longitudinal recuperado")
        EvidenciaDevolucionAlmacen.objects.create(
            devolucion=devolucion, detalle_vale=None,
            tipo=EvidenciaDevolucionAlmacen.Tipo.GENERAL_REGRESO,
            archivo=foto_general, cargada_por=usuario,
        )
    for producto_id in {item.producto_id for item in detalles.values()}:
        sincronizar_existencias_longitudinales(producto_id)

    from .devoluciones import cantidad_disponible_devolucion_detalle, finalizar_vale_conciliado

    pendientes_convencionales = any(
        cantidad_disponible_devolucion_detalle(item) > CERO
        for item in vale.detalles.prefetch_related(
            "detalles_devolucion", "incidencias_devolucion"
        ).all()
    )
    pendientes_longitudinales = any(
        metraje_pendiente_devolucion_longitudinal(item) > CERO
        for item in vale.detalles_longitudinales.select_related(
            "detalle_devolucion"
        ).all()
    )
    if finalizar_si_completa and not pendientes_convencionales and not pendientes_longitudinales:
        finalizar_vale_conciliado(vale.pk, usuario)
    return devolucion, False


registrar_politica_evento(
    "DIFERENCIA_LONGITUDINAL_CONCILIADA",
    antes=("destino_diferencia",), despues=("destino_diferencia",),
    referencias=("vale_id", "detalle_vale_id"),
    metadatos=("metraje_diferencia", "motivo"),
)


@transaction.atomic
def resolver_diferencias_longitudinales(vale_id, usuario, partidas):
    vale = ValeSalidaAlmacen.objects.select_for_update().get(pk=vale_id)
    if vale.estado != ValeSalidaAlmacen.Estado.ENTREGADO:
        raise ErrorOperacionLongitudinal("Solo se concilian diferencias de un vale entregado.")
    for detalle_id, datos in partidas.items():
        registro = DevolucionLongitudinalAlmacenDetalle.objects.select_for_update().filter(
            detalle_vale_id=detalle_id, detalle_vale__vale=vale
        ).first()
        if registro is None or registro.conciliada:
            raise ErrorOperacionLongitudinal("La diferencia no está pendiente de conciliación.")
        destino = datos.get("destino_diferencia")
        nota = (datos.get("observaciones") or "").strip()
        if destino not in ("CONSUMIDO", "DANADO", "PERDIDO") or not nota:
            raise ErrorOperacionLongitudinal("Clasifica la diferencia e indica su justificación.")
        registro.destino_diferencia = destino
        registro.observaciones = (registro.observaciones + "\nConciliación posterior: " + nota).strip()
        registro.save(update_fields=["destino_diferencia", "observaciones"])
        registrar_evento_inventario(
            accion="DIFERENCIA_LONGITUDINAL_CONCILIADA",
            descripcion="Se justificó la diferencia sin modificar el inventario físico.",
            entidad_tipo="DevolucionLongitudinalAlmacenDetalle", entidad_id=registro.pk,
            entidad_etiqueta=vale.folio, actor=usuario,
            antes={"destino_diferencia": "PENDIENTE"}, despues={"destino_diferencia": destino},
            referencias={"vale_id": vale.pk, "detalle_vale_id": registro.detalle_vale_id},
            metadatos={"metraje_diferencia": str(registro.metraje_diferencia), "motivo": nota},
            clave_deduplicacion=f"almacen:longitudinal:diferencia:{registro.pk}",
        )
