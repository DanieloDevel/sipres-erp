from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from django.db.models import Sum
from django.utils import timezone

from apps.recursos_humanos.models import (
    AsignacionDetalleResguardoColectivo,
    DetalleCierreResguardoTrabajador,
    DetalleResguardoColectivo,
    MovimientoArticuloResguardoColectivo,
    MovimientoParticipanteResguardoColectivo,
    ParticipanteResguardoColectivo,
    ResguardoColectivo,
)


CERO = Decimal("0.00")
DOS_DECIMALES = Decimal("0.01")

MAX_EVIDENCIA_BYTES = 15 * 1024 * 1024

EXTENSIONES_EVIDENCIA = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".pdf",
}



MOVIMIENTOS_RESOLUTIVOS = {
    MovimientoArticuloResguardoColectivo.TipoMovimiento.DEVOLUCION,
    MovimientoArticuloResguardoColectivo.TipoMovimiento.FIN_VIDA_USO,
    MovimientoArticuloResguardoColectivo.TipoMovimiento.DANADO,
    MovimientoArticuloResguardoColectivo.TipoMovimiento.EXTRAVIADO,
}


def _decimal_cantidad(valor):
    """Normaliza cantidades de BD o de instancias recién construidas."""

    try:
        return Decimal(str(valor or "0")).quantize(DOS_DECIMALES)
    except (InvalidOperation, TypeError, ValueError):
        return CERO


def cantidad_resuelta_asignacion(asignacion):
    """
    Cantidad de una asignación individual que ya dejó de estar pendiente.

    Resuelven obligación:
    - devolución
    - fin de vida por uso
    - daño
    - extravío

    ENTREGA y REPOSICION no se restan aquí.
    """

    total = (
        asignacion.movimientos
        .filter(
            tipo_movimiento__in=MOVIMIENTOS_RESOLUTIVOS
        )
        .aggregate(total=Sum("cantidad"))
        .get("total")
    )

    return total or CERO


def cantidad_pendiente_asignacion(asignacion):
    """
    Cantidad todavía pendiente de resolver dentro de una
    asignación individual.
    """

    cantidad_original = _decimal_cantidad(asignacion.cantidad)
    resuelta = cantidad_resuelta_asignacion(asignacion)

    pendiente = cantidad_original - resuelta

    if pendiente < CERO:
        return CERO

    return pendiente


def cantidad_resuelta_compartida(detalle):
    """
    Cantidad resuelta directamente contra un artículo de uso
    compartido.

    Los movimientos compartidos deben tener asignacion=None.
    """

    total = (
        detalle.movimientos
        .filter(
            asignacion__isnull=True,
            tipo_movimiento__in=MOVIMIENTOS_RESOLUTIVOS,
        )
        .aggregate(total=Sum("cantidad"))
        .get("total")
    )

    return total or CERO


def cantidad_repuesta_compartida(detalle):
    """
    Reposiciones realizadas sobre artículos de uso compartido.

    Ejemplo:
    impresora original dañada -> -1 pendiente
    impresora sustituta entregada -> +1 pendiente
    """

    total = (
        detalle.movimientos
        .filter(
            asignacion__isnull=True,
            tipo_movimiento=(
                MovimientoArticuloResguardoColectivo
                .TipoMovimiento
                .REPOSICION
            ),
        )
        .aggregate(total=Sum("cantidad"))
        .get("total")
    )

    return total or CERO


def cantidad_pendiente_compartida(detalle):
    """
    Cantidad actualmente vigente de un artículo compartido.

    La cantidad original del detalle representa la entrega inicial.

    Las reposiciones vuelven a abrir cantidad porque representan
    un nuevo bien sustituto dentro del mismo resguardo colectivo.
    """

    original = _decimal_cantidad(detalle.cantidad)
    reposiciones = cantidad_repuesta_compartida(detalle)
    resueltas = cantidad_resuelta_compartida(detalle)

    pendiente = (
        original
        + reposiciones
        - resueltas
    )

    if pendiente < CERO:
        return CERO

    return pendiente


def cantidad_inicial_sin_asignar(detalle):
    """
    Cantidad de la entrega inicial que todavía no tiene una
    asignación individual.

    Las reposiciones no cuentan como asignaciones iniciales.
    """

    if (
        detalle.modalidad_uso
        != DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
    ):
        return CERO

    total_asignado_inicial = (
        detalle.asignaciones
        .filter(asignacion_origen__isnull=True)
        .exclude(
            estado=(
                AsignacionDetalleResguardoColectivo
                .EstadoAsignacion
                .CANCELADA
            )
        )
        .aggregate(total=Sum("cantidad"))
        .get("total")
    ) or CERO

    faltante = (
        _decimal_cantidad(detalle.cantidad)
        - total_asignado_inicial
    )

    if faltante < CERO:
        return CERO

    return faltante

def cantidad_pendiente_detalle_colectivo(detalle):
    """
    Devuelve la cantidad pendiente según la modalidad del artículo.
    """

    if (
        detalle.modalidad_uso
        == DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO
    ):
        return cantidad_pendiente_compartida(detalle)

    if (
        detalle.modalidad_uso
        == DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
    ):
        total = cantidad_inicial_sin_asignar(detalle)

        asignaciones = detalle.asignaciones.exclude(
            estado=(
                AsignacionDetalleResguardoColectivo
                .EstadoAsignacion
                .CANCELADA
            )
        )

        for asignacion in asignaciones:
            total += cantidad_pendiente_asignacion(asignacion)

        return total

    return CERO


def resguardo_colectivo_totalmente_resuelto(resguardo):
    """
    Un resguardo colectivo está materialmente resuelto cuando
    ninguno de sus artículos conserva cantidad pendiente.
    """

    detalles = resguardo.detalles.all()

    if not detalles.exists():
        return False

    for detalle in detalles:
        if cantidad_pendiente_detalle_colectivo(detalle) > CERO:
            return False

    return True

def _normalizar_cantidad(valor):
    try:
        cantidad = Decimal(
            str(valor or "0")
        ).quantize(DOS_DECIMALES)

    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(
            "La cantidad indicada no es válida."
        )

    if cantidad <= CERO:
        raise ValidationError(
            "La cantidad debe ser mayor que cero."
        )

    return cantidad


def _validar_evidencia(archivo):
    if not archivo:
        return None

    if hasattr(archivo, "size"):
        if archivo.size <= 0:
            raise ValidationError(
                "El archivo de evidencia está vacío."
            )

        if archivo.size > MAX_EVIDENCIA_BYTES:
            raise ValidationError(
                "La evidencia no puede exceder 15 MB."
            )

    extension = Path(archivo.name).suffix.lower()

    if extension not in EXTENSIONES_EVIDENCIA:
        raise ValidationError(
            "Formato de evidencia no permitido. "
            "Usa JPG, JPEG, PNG, WEBP o PDF."
        )

    return archivo

@transaction.atomic
def registrar_movimiento_articulo_colectivo(
    *,
    detalle,
    tipo_movimiento,
    cantidad,
    registrado_por,
    asignacion=None,
    fecha_movimiento=None,
    causa=None,
    responsabilidad=None,
    observaciones="",
    evidencia=None,
):
    """
    Registra una resolución sobre un artículo colectivo.

    Esta función procesa:
    - DEVOLUCION
    - FIN_VIDA_USO
    - DANADO
    - EXTRAVIADO

    ENTREGA y REPOSICION tendrán servicios específicos.
    """

    TipoMovimiento = (
        MovimientoArticuloResguardoColectivo.TipoMovimiento
    )
    TipoControl = DetalleResguardoColectivo._meta.get_field(
        "tipo_control"
    )
    Causa = DetalleCierreResguardoTrabajador.Causa
    Responsabilidad = (
        DetalleCierreResguardoTrabajador.Responsabilidad
    )

    if not detalle or not detalle.pk:
        raise ValidationError(
            "El artículo no es válido."
        )

    if not registrado_por or not registrado_por.pk:
        raise ValidationError(
            "Debe existir un usuario responsable del movimiento."
        )

    cantidad = _normalizar_cantidad(cantidad)

    tipos_validos = {
        TipoMovimiento.DEVOLUCION,
        TipoMovimiento.FIN_VIDA_USO,
        TipoMovimiento.DANADO,
        TipoMovimiento.EXTRAVIADO,
    }

    if tipo_movimiento not in tipos_validos:
        raise ValidationError(
            "Este servicio solo registra devoluciones, "
            "fin de vida, daños o extravíos."
        )

    if fecha_movimiento is None:
        fecha_movimiento = timezone.localdate()

    if fecha_movimiento > timezone.localdate():
        raise ValidationError(
            "La fecha del movimiento no puede ser futura."
        )

    observaciones = (observaciones or "").strip()

    if evidencia:
        _validar_evidencia(evidencia)

    resguardo = (
        ResguardoColectivo.objects
        .select_for_update()
        .get(pk=detalle.resguardo_id)
    )

    if (
        resguardo.estado
        != ResguardoColectivo.EstadoResguardo.ACTIVO
    ):
        raise ValidationError(
            "Solo se pueden registrar movimientos "
            "sobre resguardos colectivos activos."
        )

    if fecha_movimiento < resguardo.fecha_entrega:
        raise ValidationError(
            "La fecha del movimiento no puede ser "
            "anterior a la fecha de entrega."
        )

    detalle = (
        DetalleResguardoColectivo.objects
        .select_for_update()
        .get(
            pk=detalle.pk,
            resguardo=resguardo,
        )
    )

    if (
        detalle.tipo_control
        == "POR_CLASIFICAR"
    ):
        raise ValidationError(
            f'El artículo "{detalle.nombre_articulo}" '
            "todavía está por clasificar."
        )

    # ============================================================
    # VALIDAR MODALIDAD
    # ============================================================

    if (
        detalle.modalidad_uso
        == DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
    ):
        if not asignacion or not asignacion.pk:
            raise ValidationError(
                "Este artículo requiere indicar "
                "la asignación individual."
            )

        asignacion = (
            AsignacionDetalleResguardoColectivo.objects
            .select_for_update()
            .get(
                pk=asignacion.pk,
                detalle=detalle,
            )
        )

        estados_operables = {
            AsignacionDetalleResguardoColectivo
            .EstadoAsignacion.ACTIVA,

            AsignacionDetalleResguardoColectivo
            .EstadoAsignacion.PARCIAL,
        }

        if asignacion.estado not in estados_operables:
            raise ValidationError(
                "La asignación seleccionada no está activa."
            )

        pendiente = cantidad_pendiente_asignacion(
            asignacion
        )

    else:
        if asignacion is not None:
            raise ValidationError(
                "Los artículos de uso compartido no deben "
                "tener una asignación individual."
            )

        asignacion = None

        pendiente = cantidad_pendiente_compartida(
            detalle
        )

    if cantidad > pendiente:
        raise ValidationError(
            f'La cantidad indicada ({cantidad}) supera '
            f'la cantidad pendiente ({pendiente}).'
        )

    # ============================================================
    # REGLAS POR TIPO DE MOVIMIENTO
    # ============================================================

    if causa is None:
        causa = Causa.POR_DETERMINAR

    if responsabilidad is None:
        responsabilidad = (
            Responsabilidad.POR_DETERMINAR
        )

    recibido_fisicamente = False

    if tipo_movimiento == TipoMovimiento.DEVOLUCION:

        recibido_fisicamente = True
        causa = Causa.DEVOLUCION_NORMAL
        responsabilidad = Responsabilidad.NO_APLICA

        if not evidencia:
            raise ValidationError(
                "Debes adjuntar evidencia de la devolución."
            )

    elif tipo_movimiento == TipoMovimiento.FIN_VIDA_USO:

        if detalle.tipo_control != "DESGASTE_USO":
            raise ValidationError(
                "Solo los artículos clasificados como "
                "desgaste por uso pueden terminar por "
                "fin de vida normal."
            )

        recibido_fisicamente = False
        causa = Causa.DESGASTE_NORMAL
        responsabilidad = Responsabilidad.NO_APLICA

    elif tipo_movimiento == TipoMovimiento.DANADO:

        recibido_fisicamente = True

        if not observaciones:
            raise ValidationError(
                "Debes describir cómo ocurrió el daño."
            )

        if not evidencia:
            raise ValidationError(
                "Debes adjuntar evidencia del artículo dañado."
            )

        causas_invalidas = {
            Causa.DEVOLUCION_NORMAL,
            Causa.DESGASTE_NORMAL,
            Causa.EXTRAVIO,
        }

        if causa in causas_invalidas:
            raise ValidationError(
                "Selecciona una causa adecuada para el daño."
            )

        if responsabilidad == Responsabilidad.NO_APLICA:
            responsabilidad = (
                Responsabilidad.POR_DETERMINAR
            )

    elif tipo_movimiento == TipoMovimiento.EXTRAVIADO:

        recibido_fisicamente = False
        causa = Causa.EXTRAVIO

        if not observaciones:
            raise ValidationError(
                "Debes describir las circunstancias "
                "del extravío."
            )

        if responsabilidad == Responsabilidad.NO_APLICA:
            responsabilidad = (
                Responsabilidad.POR_DETERMINAR
            )

    # ============================================================
    # CREAR MOVIMIENTO
    # ============================================================

    movimiento = (
        MovimientoArticuloResguardoColectivo.objects.create(
            detalle=detalle,
            asignacion=asignacion,
            tipo_movimiento=tipo_movimiento,
            cantidad=cantidad,
            fecha_movimiento=fecha_movimiento,
            causa=causa,
            recibido_fisicamente=recibido_fisicamente,
            responsabilidad=responsabilidad,
            observaciones=observaciones,
            evidencia=evidencia,
            registrado_por=registrado_por,
        )
    )

    # ============================================================
    # ACTUALIZAR ASIGNACIÓN INDIVIDUAL
    # ============================================================

    if asignacion is not None:

        pendiente_despues = (
            cantidad_pendiente_asignacion(
                asignacion
            )
        )

        if pendiente_despues <= CERO:
            nuevo_estado = (
                AsignacionDetalleResguardoColectivo
                .EstadoAsignacion
                .CERRADA
            )
        else:
            nuevo_estado = (
                AsignacionDetalleResguardoColectivo
                .EstadoAsignacion
                .PARCIAL
            )

        asignacion.estado = nuevo_estado

        asignacion.save(
            update_fields=["estado"]
        )

    # No cerramos automáticamente el resguardo colectivo.
    # Puede continuar abierto para incorporaciones o reposiciones.

    puede_cerrarse = (
        resguardo_colectivo_totalmente_resuelto(
            resguardo
        )
    )

    registrar_evento_rrhh(
        accion="RESGUARDO_MOVIMIENTO_REGISTRADO",
        descripcion="Se registró un movimiento de artículo en un resguardo colectivo.",
        entidad_tipo="ResguardoColectivo", entidad_id=resguardo.pk,
        entidad_etiqueta=f"Resguardo colectivo {resguardo.pk}", actor=registrado_por,
        referencias={"resguardo_id": resguardo.pk, "movimiento_id": movimiento.pk},
        metadatos={"cantidad": cantidad, "resultado_operacion": tipo_movimiento},
        clave_deduplicacion=f"rrhh:resguardo-colectivo:movimiento:{movimiento.pk}",
    )
    return {
        "movimiento": movimiento,
        "detalle": detalle,
        "asignacion": asignacion,
        "puede_cerrarse": puede_cerrarse,
    }


@transaction.atomic
def registrar_reposicion_asignacion_colectiva(
    *,
    detalle,
    asignacion_origen,
    cantidad,
    registrado_por,
    identificador="",
    fecha_movimiento=None,
    observaciones="",
    evidencia=None,
    movimiento_origen=None,
):
    """Registra la reposición de una asignación individual cerrada.

    La reposición abre una asignación nueva para el mismo participante y
    conserva intacta la asignación histórica que le dio origen. Los artículos
    de uso compartido se atenderán mediante un servicio independiente.
    """

    if not detalle or not detalle.pk:
        raise ValidationError("El artículo no es válido.")

    if not asignacion_origen or not asignacion_origen.pk:
        raise ValidationError("La asignación de origen no es válida.")

    if not registrado_por or not registrado_por.pk:
        raise ValidationError(
            "Debe existir un usuario responsable de la reposición."
        )

    cantidad = _normalizar_cantidad(cantidad)
    identificador = (identificador or "").strip()
    observaciones = (observaciones or "").strip()

    if evidencia:
        _validar_evidencia(evidencia)

    if fecha_movimiento is None:
        fecha_movimiento = timezone.localdate()

    if fecha_movimiento > timezone.localdate():
        raise ValidationError(
            "La fecha de la reposición no puede ser futura."
        )

    # Se conserva el mismo orden de bloqueo que usa el servicio de movimientos:
    # resguardo -> detalle -> asignaciones. El bloqueo del detalle serializa las
    # validaciones de capacidad para evitar dos reposiciones simultáneas.
    resguardo = (
        ResguardoColectivo.objects
        .select_for_update()
        .get(pk=detalle.resguardo_id)
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.ACTIVO:
        raise ValidationError(
            "Solo se pueden registrar reposiciones sobre resguardos "
            "colectivos activos."
        )

    if fecha_movimiento < resguardo.fecha_entrega:
        raise ValidationError(
            "La fecha de la reposición no puede ser anterior a la fecha "
            "de entrega."
        )

    detalle = (
        DetalleResguardoColectivo.objects
        .select_for_update()
        .get(pk=detalle.pk, resguardo=resguardo)
    )

    if (
        detalle.modalidad_uso
        != DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
    ):
        raise ValidationError(
            "Este servicio solo procesa artículos de asignación individual."
        )

    asignaciones = list(
        AsignacionDetalleResguardoColectivo.objects
        .select_for_update()
        .filter(detalle=detalle)
        .order_by("pk")
    )
    asignaciones_por_id = {
        asignacion.pk: asignacion for asignacion in asignaciones
    }
    asignacion_origen = asignaciones_por_id.get(asignacion_origen.pk)

    if asignacion_origen is None:
        raise ValidationError(
            "La asignación de origen no pertenece al artículo indicado."
        )

    if (
        asignacion_origen.estado
        != AsignacionDetalleResguardoColectivo.EstadoAsignacion.CERRADA
        or cantidad_pendiente_asignacion(asignacion_origen) > CERO
    ):
        raise ValidationError(
            "La asignación de origen debe estar completamente resuelta y "
            "cerrada antes de reponerla."
        )

    movimientos_origen = list(
        MovimientoArticuloResguardoColectivo.objects
        .select_for_update()
        .filter(
            detalle=detalle,
            asignacion=asignacion_origen,
            tipo_movimiento__in=MOVIMIENTOS_RESOLUTIVOS,
        )
        .order_by("-fecha_movimiento", "-pk")
    )

    if movimiento_origen is not None:
        if not movimiento_origen.pk:
            raise ValidationError("El movimiento de origen no es válido.")

        movimiento_origen = next(
            (
                movimiento
                for movimiento in movimientos_origen
                if movimiento.pk == movimiento_origen.pk
            ),
            None,
        )

        if movimiento_origen is None:
            raise ValidationError(
                "El movimiento de origen debe ser un movimiento resolutivo "
                "de la asignación que se repone."
            )
    elif movimientos_origen:
        # El último movimiento resolutivo es el que terminó de liberar la
        # capacidad de la asignación y, por tanto, origina la reposición.
        movimiento_origen = movimientos_origen[0]

    estados_vigentes = {
        AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE,
        AsignacionDetalleResguardoColectivo.EstadoAsignacion.ACTIVA,
        AsignacionDetalleResguardoColectivo.EstadoAsignacion.PARCIAL,
    }
    cantidad_vigente = sum(
        (
            cantidad_pendiente_asignacion(asignacion)
            for asignacion in asignaciones
            if asignacion.estado in estados_vigentes
        ),
        CERO,
    )

    if cantidad_vigente + cantidad > detalle.cantidad:
        capacidad_disponible = max(
            (detalle.cantidad or CERO) - cantidad_vigente,
            CERO,
        )
        raise ValidationError(
            f"La reposición supera la capacidad simultánea del artículo. "
            f"Capacidad disponible: {capacidad_disponible}."
        )

    nueva_asignacion = AsignacionDetalleResguardoColectivo(
        detalle=detalle,
        participante=asignacion_origen.participante,
        asignacion_origen=asignacion_origen,
        identificador=identificador,
        cantidad=cantidad,
        estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.ACTIVA,
        observaciones=observaciones,
    )
    nueva_asignacion.save()

    Causa = DetalleCierreResguardoTrabajador.Causa
    Responsabilidad = DetalleCierreResguardoTrabajador.Responsabilidad

    movimiento = MovimientoArticuloResguardoColectivo.objects.create(
        detalle=detalle,
        asignacion=nueva_asignacion,
        tipo_movimiento=(
            MovimientoArticuloResguardoColectivo.TipoMovimiento.REPOSICION
        ),
        cantidad=cantidad,
        fecha_movimiento=fecha_movimiento,
        causa=(
            movimiento_origen.causa
            if movimiento_origen is not None
            else Causa.POR_DETERMINAR
        ),
        recibido_fisicamente=False,
        responsabilidad=(
            movimiento_origen.responsabilidad
            if movimiento_origen is not None
            else Responsabilidad.NO_APLICA
        ),
        observaciones=observaciones,
        evidencia=evidencia,
        movimiento_origen=movimiento_origen,
        registrado_por=registrado_por,
    )

    return {
        "movimiento": movimiento,
        "asignacion": nueva_asignacion,
        "asignacion_origen": asignacion_origen,
        "detalle": detalle,
        "cantidad_vigente": cantidad_vigente + cantidad,
    }


@transaction.atomic
def registrar_reposicion_compartida(
    *,
    detalle,
    movimiento_origen,
    cantidad,
    registrado_por,
    fecha_movimiento=None,
    observaciones="",
    evidencia=None,
):
    """Repone cantidad liberada de un artículo de uso compartido.

    El movimiento resolutivo de origen identifica qué devolución, fin de vida,
    daño o extravío está siendo repuesto. Una misma resolución puede reponerse
    parcialmente, pero la suma de sus reposiciones nunca puede excederla.
    """

    if not detalle or not detalle.pk:
        raise ValidationError("El artículo no es válido.")

    if not movimiento_origen or not movimiento_origen.pk:
        raise ValidationError(
            "Debe indicarse el movimiento que origina la reposición."
        )

    if not registrado_por or not registrado_por.pk:
        raise ValidationError(
            "Debe existir un usuario responsable de la reposición."
        )

    cantidad = _normalizar_cantidad(cantidad)
    observaciones = (observaciones or "").strip()

    if evidencia:
        _validar_evidencia(evidencia)

    if fecha_movimiento is None:
        fecha_movimiento = timezone.localdate()

    if fecha_movimiento > timezone.localdate():
        raise ValidationError(
            "La fecha de la reposición no puede ser futura."
        )

    # El orden de bloqueo coincide con el resto del servicio. Bloquear el
    # detalle antes de calcular cantidades serializa reposiciones concurrentes.
    resguardo = (
        ResguardoColectivo.objects
        .select_for_update()
        .get(pk=detalle.resguardo_id)
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.ACTIVO:
        raise ValidationError(
            "Solo se pueden registrar reposiciones sobre resguardos "
            "colectivos activos."
        )

    if fecha_movimiento < resguardo.fecha_entrega:
        raise ValidationError(
            "La fecha de la reposición no puede ser anterior a la fecha "
            "de entrega."
        )

    detalle = (
        DetalleResguardoColectivo.objects
        .select_for_update()
        .get(pk=detalle.pk, resguardo=resguardo)
    )

    if (
        detalle.modalidad_uso
        != DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO
    ):
        raise ValidationError(
            "Este servicio solo procesa artículos de uso compartido."
        )

    movimientos = list(
        MovimientoArticuloResguardoColectivo.objects
        .select_for_update()
        .filter(detalle=detalle)
        .order_by("pk")
    )
    movimiento_origen = next(
        (
            movimiento
            for movimiento in movimientos
            if movimiento.pk == movimiento_origen.pk
        ),
        None,
    )

    if movimiento_origen is None:
        raise ValidationError(
            "El movimiento de origen no pertenece al artículo indicado."
        )

    if (
        movimiento_origen.tipo_movimiento not in MOVIMIENTOS_RESOLUTIVOS
        or movimiento_origen.asignacion_id is not None
    ):
        raise ValidationError(
            "La reposición debe originarse en una resolución de uso "
            "compartido."
        )

    if fecha_movimiento < movimiento_origen.fecha_movimiento:
        raise ValidationError(
            "La reposición no puede ser anterior al movimiento que la "
            "originó."
        )

    cantidad_ya_repuesta_origen = sum(
        (
            movimiento.cantidad or CERO
            for movimiento in movimientos
            if (
                movimiento.tipo_movimiento
                == MovimientoArticuloResguardoColectivo.TipoMovimiento.REPOSICION
                and movimiento.movimiento_origen_id == movimiento_origen.pk
            )
        ),
        CERO,
    )
    cantidad_disponible_origen = max(
        (movimiento_origen.cantidad or CERO) - cantidad_ya_repuesta_origen,
        CERO,
    )

    if cantidad > cantidad_disponible_origen:
        raise ValidationError(
            "La cantidad supera lo pendiente de reponer para el movimiento "
            f"de origen. Disponible: {cantidad_disponible_origen}."
        )

    cantidad_vigente = cantidad_pendiente_compartida(detalle)
    capacidad_disponible = max(
        (detalle.cantidad or CERO) - cantidad_vigente,
        CERO,
    )

    if cantidad > capacidad_disponible:
        raise ValidationError(
            "La reposición supera la capacidad simultánea del artículo. "
            f"Capacidad disponible: {capacidad_disponible}."
        )

    movimiento = MovimientoArticuloResguardoColectivo.objects.create(
        detalle=detalle,
        asignacion=None,
        tipo_movimiento=(
            MovimientoArticuloResguardoColectivo.TipoMovimiento.REPOSICION
        ),
        cantidad=cantidad,
        fecha_movimiento=fecha_movimiento,
        causa=movimiento_origen.causa,
        recibido_fisicamente=False,
        responsabilidad=movimiento_origen.responsabilidad,
        observaciones=observaciones,
        evidencia=evidencia,
        movimiento_origen=movimiento_origen,
        registrado_por=registrado_por,
    )

    return {
        "movimiento": movimiento,
        "movimiento_origen": movimiento_origen,
        "detalle": detalle,
        "cantidad_pendiente_origen": cantidad_disponible_origen - cantidad,
        "cantidad_vigente": cantidad_vigente + cantidad,
    }


def _validar_fecha_movimiento_participante(fecha_movimiento, resguardo):
    if fecha_movimiento is None:
        fecha_movimiento = timezone.localdate()

    if fecha_movimiento > timezone.localdate():
        raise ValidationError(
            "La fecha del movimiento no puede ser futura."
        )

    if fecha_movimiento < resguardo.fecha_entrega:
        raise ValidationError(
            "La fecha del movimiento no puede ser anterior a la fecha "
            "de entrega."
        )

    return fecha_movimiento


def _validar_orden_cronologico_participante(participante, fecha_movimiento):
    ultimo_movimiento = (
        participante.movimientos
        .order_by("-fecha_movimiento", "-pk")
        .first()
    )

    if (
        ultimo_movimiento is not None
        and fecha_movimiento < ultimo_movimiento.fecha_movimiento
    ):
        raise ValidationError(
            "La fecha no puede ser anterior al último movimiento del "
            "participante."
        )


@transaction.atomic
def registrar_salida_participante_colectivo(
    *,
    participante,
    tipo_salida,
    registrado_por,
    fecha_movimiento=None,
    observaciones="",
    evidencia=None,
):
    """Registra la salida sin alterar asignaciones históricas.

    Toda cantidad individual del participante debe haberse resuelto antes de
    permitir su salida. Los artículos compartidos permanecen bajo resguardo
    del resto del grupo y no bloquean este movimiento.
    """

    if not participante or not participante.pk:
        raise ValidationError("El participante no es válido.")

    if not registrado_por or not registrado_por.pk:
        raise ValidationError(
            "Debe existir un usuario responsable del movimiento."
        )

    tipos_salida = {
        MovimientoParticipanteResguardoColectivo
        .TipoMovimiento.SALIDA_RENUNCIA,
        MovimientoParticipanteResguardoColectivo
        .TipoMovimiento.SALIDA_BAJA,
        MovimientoParticipanteResguardoColectivo
        .TipoMovimiento.CAMBIO_AREA,
        MovimientoParticipanteResguardoColectivo
        .TipoMovimiento.SALIDA_GRUPO,
    }

    if tipo_salida not in tipos_salida:
        raise ValidationError(
            "Selecciona un motivo válido de salida del participante."
        )

    observaciones = (observaciones or "").strip()

    if evidencia:
        _validar_evidencia(evidencia)

    resguardo = (
        ResguardoColectivo.objects
        .select_for_update()
        .get(pk=participante.resguardo_id)
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.ACTIVO:
        raise ValidationError(
            "Solo se pueden registrar salidas en resguardos colectivos "
            "activos."
        )

    participante = (
        ParticipanteResguardoColectivo.objects
        .select_for_update()
        .get(pk=participante.pk, resguardo=resguardo)
    )

    if (
        participante.estado
        != ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO
    ):
        raise ValidationError(
            "Solo puede salir un participante activo en el resguardo."
        )

    fecha_movimiento = _validar_fecha_movimiento_participante(
        fecha_movimiento,
        resguardo,
    )

    # Estas asignaciones se bloquean antes de calcular pendientes para impedir
    # que una resolución concurrente cambie la decisión de salida.
    asignaciones = list(
        AsignacionDetalleResguardoColectivo.objects
        .select_for_update()
        .filter(participante=participante)
        .order_by("pk")
    )
    pendientes = [
        (asignacion, cantidad_pendiente_asignacion(asignacion))
        for asignacion in asignaciones
        if asignacion.estado
        not in {
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.CERRADA,
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.CANCELADA,
        }
    ]
    pendientes = [
        (asignacion, cantidad)
        for asignacion, cantidad in pendientes
        if cantidad > CERO
    ]

    if pendientes:
        resumen = ", ".join(
            f"{asignacion.detalle.nombre_articulo}: {cantidad}"
            for asignacion, cantidad in pendientes
        )
        raise ValidationError(
            "El participante conserva asignaciones individuales pendientes. "
            f"Primero deben resolverse: {resumen}."
        )

    # Bloquea también el historial antes de validar su secuencia temporal.
    list(
        MovimientoParticipanteResguardoColectivo.objects
        .select_for_update()
        .filter(participante=participante)
    )
    _validar_orden_cronologico_participante(participante, fecha_movimiento)

    movimiento = MovimientoParticipanteResguardoColectivo.objects.create(
        participante=participante,
        tipo_movimiento=tipo_salida,
        fecha_movimiento=fecha_movimiento,
        observaciones=observaciones,
        evidencia=evidencia,
        registrado_por=registrado_por,
    )

    participante.estado = (
        ParticipanteResguardoColectivo.EstadoParticipante.SALIO
    )
    participante.save(update_fields=["estado"])

    return {
        "movimiento": movimiento,
        "participante": participante,
        "resguardo": resguardo,
    }


@transaction.atomic
def registrar_reincorporacion_participante_colectivo(
    *,
    participante,
    registrado_por,
    fecha_movimiento=None,
    observaciones="",
    evidencia=None,
):
    """Reincorpora a una persona sin reabrir sus asignaciones anteriores."""

    if not participante or not participante.pk:
        raise ValidationError("El participante no es válido.")

    if not registrado_por or not registrado_por.pk:
        raise ValidationError(
            "Debe existir un usuario responsable del movimiento."
        )

    observaciones = (observaciones or "").strip()

    if evidencia:
        _validar_evidencia(evidencia)

    resguardo = (
        ResguardoColectivo.objects
        .select_for_update()
        .get(pk=participante.resguardo_id)
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.ACTIVO:
        raise ValidationError(
            "Solo se pueden registrar reincorporaciones en resguardos "
            "colectivos activos."
        )

    participante = (
        ParticipanteResguardoColectivo.objects
        .select_for_update()
        .get(pk=participante.pk, resguardo=resguardo)
    )

    if (
        participante.estado
        != ParticipanteResguardoColectivo.EstadoParticipante.SALIO
    ):
        raise ValidationError(
            "Solo puede reincorporarse un participante que salió del grupo."
        )

    fecha_movimiento = _validar_fecha_movimiento_participante(
        fecha_movimiento,
        resguardo,
    )

    list(
        MovimientoParticipanteResguardoColectivo.objects
        .select_for_update()
        .filter(participante=participante)
    )
    _validar_orden_cronologico_participante(participante, fecha_movimiento)

    movimiento = MovimientoParticipanteResguardoColectivo.objects.create(
        participante=participante,
        tipo_movimiento=(
            MovimientoParticipanteResguardoColectivo
            .TipoMovimiento.REINCORPORACION
        ),
        fecha_movimiento=fecha_movimiento,
        observaciones=observaciones,
        evidencia=evidencia,
        registrado_por=registrado_por,
    )

    participante.estado = (
        ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO
    )
    participante.save(update_fields=["estado"])

    return {
        "movimiento": movimiento,
        "participante": participante,
        "resguardo": resguardo,
    }


@transaction.atomic
def cerrar_resguardo_colectivo(*, resguardo):
    """Cierra explícitamente un resguardo colectivo materialmente resuelto.

    El cierre solo cambia el estado global. Los participantes, asignaciones y
    movimientos se conservan sin alteraciones para mantener su trazabilidad.
    """

    if not resguardo or not resguardo.pk:
        raise ValidationError("El resguardo colectivo no es válido.")

    resguardo = (
        ResguardoColectivo.objects
        .select_for_update()
        .get(pk=resguardo.pk)
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.ACTIVO:
        raise ValidationError(
            "Solo puede cerrarse un resguardo colectivo activo."
        )

    detalles = list(
        DetalleResguardoColectivo.objects
        .select_for_update()
        .filter(resguardo=resguardo)
        .order_by("pk")
    )

    if not detalles:
        raise ValidationError(
            "El resguardo no puede cerrarse porque no tiene artículos."
        )

    detalles_por_clasificar = [
        detalle.nombre_articulo
        for detalle in detalles
        if detalle.tipo_control == "POR_CLASIFICAR"
    ]

    if detalles_por_clasificar:
        raise ValidationError(
            "Antes de cerrar deben clasificarse estos artículos: "
            f"{', '.join(detalles_por_clasificar)}."
        )

    # Bloqueamos el estado material utilizado por los cálculos antes de
    # comprobar pendientes. El resguardo padre evita que los servicios de este
    # módulo creen movimientos concurrentes durante el cierre.
    list(
        AsignacionDetalleResguardoColectivo.objects
        .select_for_update()
        .filter(detalle__resguardo=resguardo)
        .order_by("pk")
    )
    list(
        MovimientoArticuloResguardoColectivo.objects
        .select_for_update()
        .filter(detalle__resguardo=resguardo)
        .order_by("pk")
    )

    pendientes = [
        (detalle, cantidad_pendiente_detalle_colectivo(detalle))
        for detalle in detalles
    ]
    pendientes = [
        (detalle, cantidad)
        for detalle, cantidad in pendientes
        if cantidad > CERO
    ]

    if pendientes:
        resumen = ", ".join(
            f"{detalle.nombre_articulo}: {cantidad}"
            for detalle, cantidad in pendientes
        )
        raise ValidationError(
            "El resguardo conserva cantidades pendientes y todavía no puede "
            f"cerrarse: {resumen}."
        )

    # Se mantiene como comprobación integral adicional a la lista detallada.
    if not resguardo_colectivo_totalmente_resuelto(resguardo):
        raise ValidationError(
            "El resguardo todavía no está materialmente resuelto."
        )

    resguardo.estado = ResguardoColectivo.EstadoResguardo.CERRADO
    resguardo.save(update_fields=["estado", "actualizado_en"])

    return resguardo
