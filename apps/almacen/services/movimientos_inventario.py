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
    ExistenciaAlmacen,
    MovimientoInventarioAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
)


class ErrorMovimientoInventario(Exception):
    pass


@dataclass(frozen=True)
class ResultadoAjusteInventario:
    movimiento: MovimientoInventarioAlmacen
    existencia: ExistenciaAlmacen
    operacion_nueva: bool


@dataclass(frozen=True)
class ResultadoTrasladoInventario:
    movimiento_origen: MovimientoInventarioAlmacen
    movimiento_destino: MovimientoInventarioAlmacen
    existencia_origen: ExistenciaAlmacen
    existencia_destino: ExistenciaAlmacen
    operacion_nueva: bool


def usuario_puede_editar_inventario(usuario):
    if not usuario or not usuario.is_authenticated:
        return False
    return bool(
        usuario.is_superuser
        or usuario_tiene_permiso(usuario, "ALMACEN", "editar")
    )


def _decimal_no_negativo(valor, etiqueta):
    try:
        cantidad = Decimal(str(valor)).quantize(Decimal("0.001"))
    except (InvalidOperation, TypeError, ValueError):
        raise ErrorMovimientoInventario(f"{etiqueta} no es válido.")
    if cantidad < Decimal("0.00"):
        raise ErrorMovimientoInventario(f"{etiqueta} no puede ser negativo.")
    return cantidad


def _decimal_positivo(valor, etiqueta="La cantidad"):
    cantidad = _decimal_no_negativo(valor, etiqueta)
    if cantidad <= Decimal("0.00"):
        raise ErrorMovimientoInventario(f"{etiqueta} debe ser mayor que cero.")
    return cantidad


def _uuid(valor):
    try:
        return valor if isinstance(valor, uuid.UUID) else uuid.UUID(str(valor))
    except (TypeError, ValueError, AttributeError):
        raise ErrorMovimientoInventario("La clave de la operación no es válida.")


def _motivo(valor):
    motivo = (valor or "").strip()
    if not motivo:
        raise ErrorMovimientoInventario("El motivo es obligatorio.")
    return motivo


def _actualizar_fecha_producto(producto):
    producto.fecha_ultimo_movimiento = timezone.now()
    producto.save(update_fields=["fecha_ultimo_movimiento", "actualizado_en"])


@transaction.atomic
def ajustar_inventario(
    *, existencia_id, conteo_fisico, saldo_esperado, motivo, usuario,
    clave_idempotencia, evidencia=None,
):
    if not usuario_puede_editar_inventario(usuario):
        raise PermissionDenied("No tienes permiso para ajustar inventario.")
    try:
        validar_archivo_privado(evidencia, permitir_pdf=True)
    except ValidationError as error:
        raise ErrorMovimientoInventario(" ".join(error.messages)) from error

    conteo = _decimal_no_negativo(conteo_fisico, "El conteo físico")
    esperado = _decimal_no_negativo(saldo_esperado, "El saldo esperado")
    motivo = _motivo(motivo)
    clave = _uuid(clave_idempotencia)

    existente = MovimientoInventarioAlmacen.objects.select_for_update().filter(
        clave_idempotencia=clave
    ).first()
    if existente:
        if (
            existente.existencia_id != existencia_id
            or existente.saldo_total_posterior != conteo
            or existente.motivo != motivo
            or existente.origen != MovimientoInventarioAlmacen.Origen.AJUSTE
        ):
            raise ErrorMovimientoInventario(
                "La clave de operación ya fue utilizada con otros datos."
            )
        return ResultadoAjusteInventario(existente, existente.existencia, False)

    existencia = (
        ExistenciaAlmacen.objects.select_for_update()
        .select_related("producto", "ubicacion__almacen")
        .get(pk=existencia_id)
    )
    if existencia.producto.control_longitudinal:
        raise ErrorMovimientoInventario(
            "El ajuste convencional no aplica a un producto longitudinal activo."
        )
    if not existencia.es_operativa:
        raise ErrorMovimientoInventario("La posición de inventario no está operativa.")
    if existencia.cantidad_total != esperado:
        raise ErrorMovimientoInventario(
            "El saldo cambió desde que abriste el formulario. Recarga y vuelve a verificar el conteo."
        )
    if conteo < existencia.cantidad_reservada:
        raise ErrorMovimientoInventario(
            "El conteo físico no puede ser inferior a la cantidad reservada."
        )
    diferencia = conteo - existencia.cantidad_total
    if diferencia == Decimal("0.00"):
        raise ErrorMovimientoInventario("El conteo coincide con el saldo actual; no hay ajuste que registrar.")

    anterior = existencia.cantidad_total
    existencia.cantidad_total = conteo
    existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
    _actualizar_fecha_producto(existencia.producto)
    movimiento = MovimientoInventarioAlmacen.objects.create(
        unidad_historica=existencia.producto.unidad.nombre,
        existencia=existencia,
        tipo=(MovimientoInventarioAlmacen.Tipo.AJUSTE_POSITIVO
              if diferencia > 0 else MovimientoInventarioAlmacen.Tipo.AJUSTE_NEGATIVO),
        origen=MovimientoInventarioAlmacen.Origen.AJUSTE,
        cantidad=abs(diferencia),
        saldo_total_anterior=anterior,
        saldo_total_posterior=conteo,
        saldo_reservado=existencia.cantidad_reservada,
        saldo_disponible_posterior=existencia.cantidad_disponible,
        motivo=motivo,
        referencia_origen="Conteo físico",
        evidencia=evidencia,
        clave_idempotencia=clave,
        operacion_vinculada=clave,
        registrado_por=usuario,
    )
    registrar_evento_inventario(
        accion="AJUSTE_INVENTARIO", descripcion="Se registró un ajuste de inventario.",
        entidad_tipo="ExistenciaAlmacen", entidad_id=existencia.pk,
        entidad_etiqueta=str(existencia.producto), actor=usuario,
        antes={"saldos": {"total": anterior, "reservado": existencia.cantidad_reservada}},
        despues={"saldos": {"total": conteo, "reservado": existencia.cantidad_reservada}},
        referencias={"producto_id": existencia.producto_id, "existencia_id": existencia.pk,
                     "ubicacion_id": existencia.ubicacion_id, "movimiento_id": movimiento.pk},
        metadatos={"cantidad": abs(diferencia), "delta": diferencia,
                   "tipo": movimiento.tipo, "motivo_registrado": True},
        clave_deduplicacion=f"almacen:ajuste:{movimiento.pk}",
    )
    return ResultadoAjusteInventario(movimiento, existencia, True)


def _clave_par(operacion, parte):
    return uuid.uuid5(operacion, parte)


@transaction.atomic
def trasladar_inventario(
    *, existencia_origen_id, ubicacion_destino_id, cantidad, saldo_esperado,
    motivo, usuario, clave_idempotencia, evidencia=None,
    ocultar_origen_vacio=False,
):
    if not usuario_puede_editar_inventario(usuario):
        raise PermissionDenied("No tienes permiso para trasladar inventario.")
    try:
        validar_archivo_privado(evidencia, permitir_pdf=True)
    except ValidationError as error:
        raise ErrorMovimientoInventario(" ".join(error.messages)) from error
    cantidad = _decimal_positivo(cantidad)
    esperado = _decimal_no_negativo(saldo_esperado, "El saldo esperado")
    motivo = _motivo(motivo)
    operacion = _uuid(clave_idempotencia)
    clave_salida = _clave_par(operacion, "salida")
    clave_entrada = _clave_par(operacion, "entrada")
    ocultar_origen_vacio = bool(ocultar_origen_vacio)

    salida_existente = MovimientoInventarioAlmacen.objects.select_for_update().filter(
        clave_idempotencia=clave_salida
    ).first()
    if salida_existente:
        entrada_existente = MovimientoInventarioAlmacen.objects.get(
            clave_idempotencia=clave_entrada
        )
        if (
            salida_existente.existencia_id != existencia_origen_id
            or entrada_existente.existencia.ubicacion_id != ubicacion_destino_id
            or salida_existente.cantidad != cantidad
            or salida_existente.motivo != motivo
            or bool(salida_existente.ocultar_origen_vacio) != ocultar_origen_vacio
        ):
            raise ErrorMovimientoInventario(
                "La clave de operación ya fue utilizada con otros datos."
            )
        return ResultadoTrasladoInventario(
            salida_existente, entrada_existente, salida_existente.existencia,
            entrada_existente.existencia, False,
        )

    origen_base = ExistenciaAlmacen.objects.select_related("producto").get(
        pk=existencia_origen_id
    )
    producto = ProductoAlmacen.objects.select_for_update().get(pk=origen_base.producto_id)
    if producto.control_longitudinal:
        raise ErrorMovimientoInventario(
            "El traslado convencional no aplica a un producto longitudinal activo."
        )
    ubicaciones = {
        ubicacion.pk: ubicacion
        for ubicacion in UbicacionAlmacen.objects.select_for_update()
        .select_related("almacen")
        .filter(pk__in=[origen_base.ubicacion_id, ubicacion_destino_id])
        .order_by("pk")
    }
    if len(ubicaciones) != 2 or origen_base.ubicacion_id == ubicacion_destino_id:
        raise ErrorMovimientoInventario("Selecciona una ubicación de destino diferente.")
    destino_ubicacion = ubicaciones.get(ubicacion_destino_id)
    if not destino_ubicacion or not destino_ubicacion.es_operativa:
        raise ErrorMovimientoInventario("La ubicación de destino no está operativa.")

    origen = ExistenciaAlmacen.objects.select_for_update().select_related(
        "ubicacion__almacen"
    ).get(pk=existencia_origen_id)
    # Una petición concurrente con la misma clave pudo completarse mientras
    # esperábamos los bloqueos del producto/ubicaciones. Revalidar aquí evita
    # tratar el reintento idempotente como un formulario con saldo obsoleto.
    salida_concurrente = MovimientoInventarioAlmacen.objects.select_for_update().filter(
        clave_idempotencia=clave_salida
    ).first()
    if salida_concurrente:
        entrada_concurrente = MovimientoInventarioAlmacen.objects.get(
            clave_idempotencia=clave_entrada
        )
        if (
            salida_concurrente.existencia_id != existencia_origen_id
            or entrada_concurrente.existencia.ubicacion_id != ubicacion_destino_id
            or salida_concurrente.cantidad != cantidad
            or salida_concurrente.motivo != motivo
            or bool(salida_concurrente.ocultar_origen_vacio) != ocultar_origen_vacio
        ):
            raise ErrorMovimientoInventario(
                "La clave de operación ya fue utilizada con otros datos."
            )
        return ResultadoTrasladoInventario(
            salida_concurrente, entrada_concurrente, salida_concurrente.existencia,
            entrada_concurrente.existencia, False,
        )
    if not origen.es_operativa:
        raise ErrorMovimientoInventario("La posición de origen no está operativa.")
    if origen.cantidad_total != esperado:
        raise ErrorMovimientoInventario(
            "El saldo cambió desde que abriste el formulario. Recarga antes de trasladar."
        )
    if cantidad > origen.cantidad_disponible:
        raise ErrorMovimientoInventario("Solo puede trasladarse la cantidad disponible no reservada.")
    traslado_total_sin_reserva = (
        cantidad == origen.cantidad_total
        and origen.cantidad_reservada == Decimal("0.00")
    )
    if ocultar_origen_vacio and not traslado_total_sin_reserva:
        raise ErrorMovimientoInventario(
            "Solo puede ocultarse la posición cuando el traslado deja total y reservado en cero."
        )

    destino = ExistenciaAlmacen.objects.select_for_update().filter(
        producto=producto, ubicacion=destino_ubicacion
    ).first()
    if destino is None:
        try:
            with transaction.atomic():
                destino = ExistenciaAlmacen.objects.create(
                    producto=producto, ubicacion=destino_ubicacion,
                    cantidad_total=Decimal("0.00"), cantidad_reservada=Decimal("0.00"),
                    activo=True,
                )
        except IntegrityError:
            destino = ExistenciaAlmacen.objects.select_for_update().get(
                producto=producto, ubicacion=destino_ubicacion
            )
    if not destino.es_operativa:
        raise ErrorMovimientoInventario("La posición de destino está inactiva.")

    origen_anterior = origen.cantidad_total
    destino_anterior = destino.cantidad_total
    origen_estaba_oculto = origen.oculta_en_listado
    origen.cantidad_total -= cantidad
    destino.cantidad_total += cantidad
    if traslado_total_sin_reserva:
        origen.oculta_en_listado = ocultar_origen_vacio
        if ocultar_origen_vacio:
            origen.ocultada_en = timezone.now()
            origen.ocultada_por = usuario
            origen.restaurada_en = None
            origen.restaurada_por = None
        else:
            origen.restaurada_en = timezone.now() if origen_estaba_oculto else origen.restaurada_en
            origen.restaurada_por = usuario if origen_estaba_oculto else origen.restaurada_por
    origen.save(update_fields=[
        "cantidad_total", "cantidad_disponible", "oculta_en_listado",
        "ocultada_en", "ocultada_por", "restaurada_en", "restaurada_por", "actualizado_en",
    ])
    destino.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
    _actualizar_fecha_producto(producto)

    salida = MovimientoInventarioAlmacen.objects.create(
        unidad_historica=origen.producto.unidad.nombre,
        existencia=origen, tipo=MovimientoInventarioAlmacen.Tipo.TRASLADO_SALIDA,
        origen=MovimientoInventarioAlmacen.Origen.TRASLADO, cantidad=cantidad,
        saldo_total_anterior=origen_anterior, saldo_total_posterior=origen.cantidad_total,
        saldo_reservado=origen.cantidad_reservada,
        saldo_disponible_posterior=origen.cantidad_disponible, motivo=motivo,
        referencia_origen=f"Traslado a {destino_ubicacion.etiqueta_completa}",
        evidencia=evidencia, clave_idempotencia=clave_salida,
        operacion_vinculada=operacion, registrado_por=usuario,
        ocultar_origen_vacio=ocultar_origen_vacio,
    )
    entrada = MovimientoInventarioAlmacen.objects.create(
        unidad_historica=destino.producto.unidad.nombre,
        existencia=destino, tipo=MovimientoInventarioAlmacen.Tipo.TRASLADO_ENTRADA,
        origen=MovimientoInventarioAlmacen.Origen.TRASLADO, cantidad=cantidad,
        saldo_total_anterior=destino_anterior, saldo_total_posterior=destino.cantidad_total,
        saldo_reservado=destino.cantidad_reservada,
        saldo_disponible_posterior=destino.cantidad_disponible, motivo=motivo,
        referencia_origen=f"Traslado desde {origen.ubicacion.etiqueta_completa}",
        clave_idempotencia=clave_entrada, operacion_vinculada=operacion,
        registrado_por=usuario,
    )
    registrar_evento_inventario(
        accion="TRASLADO_INVENTARIO", descripcion="Se registró un traslado de inventario.",
        entidad_tipo="ExistenciaAlmacen", entidad_id=origen.pk,
        entidad_etiqueta=str(producto), actor=usuario,
        antes={"saldos": {"origen_total": origen_anterior, "destino_total": destino_anterior},
               "atributos": {"origen_oculto": origen_estaba_oculto}},
        despues={"saldos": {"origen_total": origen.cantidad_total,
                             "destino_total": destino.cantidad_total},
                 "atributos": {"origen_oculto": origen.oculta_en_listado}},
        referencias={"producto_id": producto.pk, "existencia_origen_id": origen.pk,
                     "existencia_destino_id": destino.pk,
                     "ubicacion_origen_id": origen.ubicacion_id,
                     "ubicacion_destino_id": destino.ubicacion_id,
                     "movimiento_origen_id": salida.pk, "movimiento_destino_id": entrada.pk},
        metadatos={"cantidad": cantidad, "motivo_registrado": True,
                   "ocultar_origen_vacio": ocultar_origen_vacio},
        clave_deduplicacion=f"almacen:traslado:{operacion}",
        correlacion_id=operacion,
    )
    if origen_estaba_oculto != origen.oculta_en_listado:
        registrar_evento_inventario(
            accion="POSICION_VISIBILIDAD_CAMBIADA",
            descripcion="Se actualizó la visibilidad de una posición vacía.",
            entidad_tipo="ExistenciaAlmacen", entidad_id=origen.pk,
            entidad_etiqueta=str(producto), actor=usuario,
            antes={"atributos": {"oculta_en_listado": origen_estaba_oculto}},
            despues={"atributos": {"oculta_en_listado": origen.oculta_en_listado}},
            referencias={"producto_id": producto.pk, "existencia_id": origen.pk,
                         "ubicacion_id": origen.ubicacion_id,
                         "movimiento_id": salida.pk},
            metadatos={"origen": "TRASLADO"},
            clave_deduplicacion=f"almacen:visibilidad:traslado:{salida.pk}",
            correlacion_id=operacion,
        )
    return ResultadoTrasladoInventario(salida, entrada, origen, destino, True)
