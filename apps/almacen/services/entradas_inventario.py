from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import uuid

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario
from apps.core.validadores_archivos import validar_archivo_privado

from ..models import (
    AlmacenFisico,
    ExistenciaAlmacen,
    MovimientoInventarioAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
)


class ErrorEntradaInventario(Exception):
    pass


@dataclass(frozen=True)
class ResultadoEntradaInventario:
    movimiento: MovimientoInventarioAlmacen
    existencia: ExistenciaAlmacen
    creada_posicion: bool
    operacion_nueva: bool


def usuario_puede_registrar_entrada_manual(usuario):
    """La captura manual exige jefatura de Almacén y facultad efectiva."""
    if not usuario or not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    return usuario_tiene_permiso(
        usuario, "ALMACEN", "registrar_entrada_manual"
    )


def _decimal_positivo(valor):
    try:
        cantidad = Decimal(str(valor)).quantize(Decimal("0.001"))
    except (InvalidOperation, TypeError, ValueError):
        raise ErrorEntradaInventario("La cantidad indicada no es válida.")
    if cantidad <= Decimal("0.00"):
        raise ErrorEntradaInventario("La cantidad debe ser mayor que cero.")
    return cantidad


def _uuid(valor):
    try:
        return valor if isinstance(valor, uuid.UUID) else uuid.UUID(str(valor))
    except (TypeError, ValueError, AttributeError):
        raise ErrorEntradaInventario("La clave de la operación no es válida.")


def _validar_reintento(
    movimiento, *, producto_id, ubicacion_id, cantidad, motivo, referencia_origen
):
    if (
        movimiento.existencia.producto_id != producto_id
        or movimiento.existencia.ubicacion_id != ubicacion_id
        or movimiento.cantidad != cantidad
        or movimiento.motivo != motivo
        or movimiento.referencia_origen != referencia_origen
    ):
        raise ErrorEntradaInventario(
            "La clave de esta operación ya fue utilizada con otros datos."
        )


@transaction.atomic
def registrar_entrada_manual(
    *,
    producto_id,
    ubicacion_id,
    cantidad,
    motivo,
    usuario,
    clave_idempotencia,
    evidencia=None,
    referencia_origen="Entrada manual",
    referencias_auditoria=None,
):
    """Suma una entrada sin alterar reservas y deja un movimiento inmutable."""
    if not usuario_puede_registrar_entrada_manual(usuario):
        raise PermissionDenied("No tienes facultad para registrar entradas manuales.")
    try:
        validar_archivo_privado(evidencia, permitir_pdf=True)
    except ValidationError as error:
        raise ErrorEntradaInventario(" ".join(error.messages)) from error

    cantidad = _decimal_positivo(cantidad)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorEntradaInventario("El motivo de la entrada es obligatorio.")
    clave = _uuid(clave_idempotencia)
    referencia_origen = (referencia_origen or "Entrada manual").strip()[:180]
    referencias_auditoria = referencias_auditoria or {}

    movimiento_existente = (
        MovimientoInventarioAlmacen.objects.select_for_update()
        .select_related("existencia")
        .filter(clave_idempotencia=clave)
        .first()
    )
    if movimiento_existente:
        _validar_reintento(
            movimiento_existente,
            producto_id=producto_id,
            ubicacion_id=ubicacion_id,
            cantidad=cantidad,
            motivo=motivo,
            referencia_origen=referencia_origen,
        )
        return ResultadoEntradaInventario(
            movimiento_existente,
            movimiento_existente.existencia,
            False,
            False,
        )

    # Bloquear padres serializa también la creación de una posición que aún
    # no existe; bloquear solamente ExistenciaAlmacen no cubriría ese caso.
    producto = ProductoAlmacen.objects.select_for_update().get(pk=producto_id)
    ubicacion = (
        UbicacionAlmacen.objects.select_for_update()
        .select_related("almacen")
        .get(pk=ubicacion_id)
    )

    # Otra transacción pudo completar la misma clave mientras esta esperaba
    # el bloqueo del producto. Revalidar aquí evita sumar dos veces antes de
    # chocar contra la unicidad del movimiento.
    movimiento_existente = (
        MovimientoInventarioAlmacen.objects.select_for_update()
        .select_related("existencia")
        .filter(clave_idempotencia=clave)
        .first()
    )
    if movimiento_existente:
        _validar_reintento(
            movimiento_existente,
            producto_id=producto_id,
            ubicacion_id=ubicacion_id,
            cantidad=cantidad,
            motivo=motivo,
            referencia_origen=referencia_origen,
        )
        return ResultadoEntradaInventario(
            movimiento_existente,
            movimiento_existente.existencia,
            False,
            False,
        )
    if not producto.activo:
        raise ErrorEntradaInventario("El producto está inactivo.")
    if producto.es_longitudinal:
        raise ErrorEntradaInventario(
            "La entrada convencional no aplica a un producto longitudinal; "
            "registra sus unidades físicas."
        )
    if not ubicacion.es_operativa:
        raise ErrorEntradaInventario("La ubicación o su almacén no está operativo.")
    if ubicacion.almacen.empresa not in AlmacenFisico.Empresa.values:
        raise ErrorEntradaInventario("La ubicación no pertenece a un almacén permitido.")

    existencia = (
        ExistenciaAlmacen.objects.select_for_update()
        .filter(producto=producto, ubicacion=ubicacion)
        .first()
    )
    creada_posicion = False
    if existencia is None:
        try:
            with transaction.atomic():
                existencia = ExistenciaAlmacen.objects.create(
                    producto=producto,
                    ubicacion=ubicacion,
                    cantidad_total=Decimal("0.000"),
                    cantidad_reservada=Decimal("0.000"),
                    activo=True,
                )
            creada_posicion = True
        except IntegrityError:
            # Barrera adicional para escritores que no respeten los bloqueos de
            # este servicio. La restricción producto+ubicación sigue mandando.
            existencia = ExistenciaAlmacen.objects.select_for_update().get(
                producto=producto,
                ubicacion=ubicacion,
            )

    if not existencia.activo:
        raise ErrorEntradaInventario(
            "La posición de inventario está inactiva; reactívala formalmente antes de ingresar material."
        )

    saldo_anterior = existencia.cantidad_total
    existencia.cantidad_total = saldo_anterior + cantidad
    existencia.save(
        update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"]
    )
    producto.fecha_ultimo_movimiento = timezone.now()
    producto.save(update_fields=["fecha_ultimo_movimiento", "actualizado_en"])

    movimiento = MovimientoInventarioAlmacen.objects.create(
        unidad_historica=existencia.producto.unidad.nombre,
        existencia=existencia,
        tipo=MovimientoInventarioAlmacen.Tipo.ENTRADA_MANUAL,
        origen=MovimientoInventarioAlmacen.Origen.MANUAL,
        cantidad=cantidad,
        saldo_total_anterior=saldo_anterior,
        saldo_total_posterior=existencia.cantidad_total,
        saldo_reservado=existencia.cantidad_reservada,
        saldo_disponible_posterior=existencia.cantidad_disponible,
        motivo=motivo,
        referencia_origen=referencia_origen,
        evidencia=evidencia,
        clave_idempotencia=clave,
        registrado_por=usuario,
    )
    registrar_evento_inventario(
        accion="ENTRADA_MANUAL_INVENTARIO",
        descripcion="Se registró una entrada manual de inventario.",
        entidad_tipo="ExistenciaAlmacen", entidad_id=existencia.pk,
        entidad_etiqueta=str(producto), actor=usuario,
        antes={"saldos": {"total": saldo_anterior, "reservado": existencia.cantidad_reservada}},
        despues={"saldos": {"total": existencia.cantidad_total, "reservado": existencia.cantidad_reservada}},
        referencias={"producto_id": producto.pk, "existencia_id": existencia.pk,
                     "ubicacion_id": ubicacion.pk, "movimiento_id": movimiento.pk,
                     **referencias_auditoria},
        metadatos={"cantidad": cantidad, "origen": "MANUAL",
                   "posicion_creada": creada_posicion, "motivo_registrado": True},
        clave_deduplicacion=f"almacen:entrada-manual:{movimiento.pk}",
    )
    return ResultadoEntradaInventario(movimiento, existencia, creada_posicion, True)
