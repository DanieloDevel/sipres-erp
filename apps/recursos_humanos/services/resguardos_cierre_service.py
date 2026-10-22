from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from django.db.models import Sum
from django.utils import timezone

from apps.recursos_humanos.models import (
    CierreResguardoTrabajador,
    DetalleCierreResguardoTrabajador,
    DetalleResguardoTrabajador,
    ResguardoTrabajador,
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


def validar_evidencia(archivo):
    if not archivo:
        return archivo

    if not hasattr(archivo, "size"):
        return archivo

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
            "Usa JPG, PNG, WEBP o PDF."
        )

    return archivo


def cantidad_resuelta_detalle(detalle):
    total = (
        detalle.detalles_cierre
        .aggregate(total=Sum("cantidad"))
        .get("total")
    )

    return total or CERO


def cantidad_pendiente_detalle(detalle):
    cantidad_original = detalle.cantidad or CERO
    cantidad_resuelta = cantidad_resuelta_detalle(detalle)

    pendiente = cantidad_original - cantidad_resuelta

    if pendiente < CERO:
        return CERO

    return pendiente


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


def _validar_resultado_por_tipo_control(
    detalle,
    resultado,
):
    Resultado = DetalleCierreResguardoTrabajador.Resultado
    TipoControl = DetalleResguardoTrabajador.TipoControl

    if detalle.tipo_control == TipoControl.POR_CLASIFICAR:
        raise ValidationError(
            f'El artículo "{detalle.nombre_articulo}" '
            "todavía está por clasificar. "
            "Indica primero si es retornable o de desgaste por uso."
        )

    if resultado == Resultado.CANCELADO:
        raise ValidationError(
            "Un artículo de un resguardo activo no debe "
            "resolverse como CANCELADO desde el cierre."
        )

    if detalle.tipo_control == TipoControl.RETORNABLE:
        permitidos = {
            Resultado.DEVUELTO,
            Resultado.DANADO,
            Resultado.EXTRAVIADO,
        }

    elif detalle.tipo_control == TipoControl.DESGASTE_USO:
        permitidos = {
            Resultado.DEVUELTO,
            Resultado.FIN_VIDA_USO,
            Resultado.DANADO,
            Resultado.EXTRAVIADO,
        }

    else:
        permitidos = set()

    if resultado not in permitidos:
        raise ValidationError(
            f'El resultado "{resultado}" no es válido para '
            f'el artículo "{detalle.nombre_articulo}".'
        )


def _normalizar_movimiento(
    *,
    detalle,
    datos,
    ):
    Resultado = DetalleCierreResguardoTrabajador.Resultado
    Causa = DetalleCierreResguardoTrabajador.Causa
    Responsabilidad = (
        DetalleCierreResguardoTrabajador.Responsabilidad
    )

    cantidad = _normalizar_cantidad(
        datos.get("cantidad")
    )

    resultado = (
        datos.get("resultado") or ""
    ).strip().upper()

    resultados_validos = {
        valor
        for valor, _ in Resultado.choices
    }

    if resultado not in resultados_validos:
        raise ValidationError(
            f'Resultado inválido para "{detalle.nombre_articulo}".'
        )

    _validar_resultado_por_tipo_control(
        detalle,
        resultado,
    )

    observaciones = (
        datos.get("observaciones") or ""
    ).strip()

    evidencia = datos.get("evidencia")

    if evidencia:
        validar_evidencia(evidencia)

    causa = (
        datos.get("causa")
        or Causa.POR_DETERMINAR
    )

    responsabilidad = (
        datos.get("responsabilidad")
        or Responsabilidad.POR_DETERMINAR
    )

    recibido_fisicamente = bool(
        datos.get("recibido_fisicamente", False)
    )

    causas_validas = {
        valor
        for valor, _ in Causa.choices
    }

    responsabilidades_validas = {
        valor
        for valor, _ in Responsabilidad.choices
    }

    if causa not in causas_validas:
        raise ValidationError(
            f'Causa inválida para "{detalle.nombre_articulo}".'
        )

    if responsabilidad not in responsabilidades_validas:
        raise ValidationError(
            f'Responsabilidad inválida para "{detalle.nombre_articulo}".'
        )


    # ============================================================
    # DEVOLUCIÓN NORMAL
    # ============================================================

    if resultado == Resultado.DEVUELTO:

        recibido_fisicamente = True
        causa = Causa.DEVOLUCION_NORMAL
        responsabilidad = Responsabilidad.NO_APLICA


    # ============================================================
    # FIN DE VIDA POR USO
    # ============================================================

    elif resultado == Resultado.FIN_VIDA_USO:

        recibido_fisicamente = False
        causa = Causa.DESGASTE_NORMAL
        responsabilidad = Responsabilidad.NO_APLICA


    # ============================================================
    # EXTRAVÍO
    # ============================================================

    elif resultado == Resultado.EXTRAVIADO:

        recibido_fisicamente = False
        causa = Causa.EXTRAVIO

        if not observaciones:
            raise ValidationError(
                f'Debes describir el extravío de '
                f'"{detalle.nombre_articulo}".'
            )

        if responsabilidad == Responsabilidad.NO_APLICA:
            responsabilidad = (
                Responsabilidad.POR_DETERMINAR
            )


    # ============================================================
    # DAÑO
    # ============================================================

    elif resultado == Resultado.DANADO:

        recibido_fisicamente = True

        if not observaciones:
            raise ValidationError(
                f'Debes describir el daño de '
                f'"{detalle.nombre_articulo}".'
            )

        if not evidencia:
            raise ValidationError(
                f'Debes adjuntar evidencia del daño de '
                f'"{detalle.nombre_articulo}".'
            )

        causas_no_validas = {
            Causa.DEVOLUCION_NORMAL,
            Causa.DESGASTE_NORMAL,
            Causa.EXTRAVIO,
        }

        if causa in causas_no_validas:
            raise ValidationError(
                f'Selecciona una causa adecuada para el daño de '
                f'"{detalle.nombre_articulo}".'
            )

        if responsabilidad == Responsabilidad.NO_APLICA:
            responsabilidad = (
                Responsabilidad.POR_DETERMINAR
            )


    return {
        "detalle": detalle,
        "cantidad": cantidad,
        "resultado": resultado,
        "causa": causa,
        "recibido_fisicamente": recibido_fisicamente,
        "responsabilidad": responsabilidad,
        "observaciones": observaciones,
        "evidencia": evidencia,
    }


def resguardo_totalmente_resuelto(resguardo):
    detalles = resguardo.detalles.all()

    if not detalles.exists():
        return False

    for detalle in detalles:
        if cantidad_pendiente_detalle(detalle) > CERO:
            return False

    return True


@transaction.atomic
def registrar_cierre_resguardo(
    *,
    resguardo,
    recibido_por,
    movimientos,
    fecha_cierre=None,
    observaciones="",
    evidencia_general=None,
):
    """
    Registra un movimiento de cierre o recepción de un resguardo.

    Permite cierres parciales.

    Cuando todas las cantidades de todas las partidas han sido
    resueltas, el resguardo pasa automáticamente a CERRADO.
    """

    if not resguardo or not resguardo.pk:
        raise ValidationError(
            "El resguardo no es válido."
        )

    if not recibido_por or not recibido_por.pk:
        raise ValidationError(
            "Debe existir un usuario responsable de la recepción."
        )

    if not movimientos:
        raise ValidationError(
            "Debes registrar al menos un artículo."
        )

    if fecha_cierre is None:
        fecha_cierre = timezone.localdate()

    if fecha_cierre > timezone.localdate():
        raise ValidationError(
            "La fecha de cierre no puede ser futura."
        )

    if fecha_cierre < resguardo.fecha_entrega:
        raise ValidationError(
            "La fecha de recepción o cierre no puede ser "
            "anterior a la fecha de entrega del resguardo."
        )

    if evidencia_general:
        validar_evidencia(evidencia_general)


    # ============================================================
    # BLOQUEAR RESGUARDO
    # ============================================================

    resguardo = (
        ResguardoTrabajador.objects
        .select_for_update()
        .get(pk=resguardo.pk)
    )

    if (
        resguardo.estado
        != ResguardoTrabajador.EstadoResguardo.ACTIVO
    ):
        raise ValidationError(
            "Solo se pueden registrar devoluciones o cierres "
            "sobre resguardos en estado ACTIVO."
        )


    # ============================================================
    # OBTENER DETALLES INVOLUCRADOS
    # ============================================================

    ids_detalles = []

    for movimiento in movimientos:
        detalle_id = movimiento.get("detalle_id")

        if not detalle_id:
            raise ValidationError(
                "Uno de los movimientos no tiene artículo asociado."
            )

        ids_detalles.append(detalle_id)


    detalles_queryset = (
        DetalleResguardoTrabajador.objects
        .select_for_update()
        .filter(
            pk__in=ids_detalles,
            resguardo=resguardo,
        )
    )

    detalles_por_id = {
        detalle.pk: detalle
        for detalle in detalles_queryset
    }

    if len(detalles_por_id) != len(set(ids_detalles)):
        raise ValidationError(
            "Uno o más artículos no pertenecen a este resguardo."
        )


    # ============================================================
    # NORMALIZAR Y VALIDAR MOVIMIENTOS
    # ============================================================

    movimientos_normalizados = []

    cantidad_consumida_en_lote = {}

    hay_regreso_fisico = False


    for datos in movimientos:

        detalle_id = int(
            datos["detalle_id"]
        )

        detalle = detalles_por_id[
            detalle_id
        ]

        movimiento = _normalizar_movimiento(
            detalle=detalle,
            datos=datos,
        )

        pendiente_actual = cantidad_pendiente_detalle(
            detalle
        )

        usada_en_lote = cantidad_consumida_en_lote.get(
            detalle.pk,
            CERO,
        )

        disponible = (
            pendiente_actual
            - usada_en_lote
        )

        if movimiento["cantidad"] > disponible:
            raise ValidationError(
                f'La cantidad indicada para '
                f'"{detalle.nombre_articulo}" excede '
                f'la cantidad pendiente ({disponible}).'
            )

        cantidad_consumida_en_lote[
            detalle.pk
        ] = (
            usada_en_lote
            + movimiento["cantidad"]
        )

        if movimiento["recibido_fisicamente"]:
            hay_regreso_fisico = True

        movimientos_normalizados.append(
            movimiento
        )


    # ============================================================
    # EVIDENCIA GENERAL
    # ============================================================

    if hay_regreso_fisico and not evidencia_general:
        raise ValidationError(
            "Debes adjuntar una evidencia general cuando "
            "RH recibe físicamente uno o más artículos."
        )


    # ============================================================
    # CREAR MOVIMIENTO DE CIERRE
    # ============================================================

    cierre = CierreResguardoTrabajador.objects.create(
        resguardo=resguardo,
        fecha_cierre=fecha_cierre,
        recibido_por=recibido_por,
        observaciones=observaciones or "",
        evidencia=evidencia_general,
    )


    cantidad_total = CERO


    for movimiento in movimientos_normalizados:

        DetalleCierreResguardoTrabajador.objects.create(
            cierre=cierre,
            detalle_resguardo=movimiento["detalle"],
            cantidad=movimiento["cantidad"],
            resultado=movimiento["resultado"],
            causa=movimiento["causa"],
            recibido_fisicamente=movimiento[
                "recibido_fisicamente"
            ],
            responsabilidad=movimiento[
                "responsabilidad"
            ],
            observaciones=movimiento["observaciones"],
            evidencia=movimiento["evidencia"],
        )

        cantidad_total += movimiento["cantidad"]


    # ============================================================
    # CIERRE AUTOMÁTICO DEL RESGUARDO
    # ============================================================

    cerrado = resguardo_totalmente_resuelto(
        resguardo
    )

    if cerrado:
        resguardo.estado = (
            ResguardoTrabajador.EstadoResguardo.CERRADO
        )

        resguardo.save(
            update_fields=[
                "estado",
                "actualizado_en",
            ]
        )

    registrar_evento_rrhh(
        accion="RESGUARDO_CERRADO" if cerrado else "RESGUARDO_MOVIMIENTO_REGISTRADO",
        descripcion=("Se cerró un resguardo individual."
                     if cerrado else "Se registró un movimiento de resguardo individual."),
        entidad_tipo="ResguardoTrabajador", entidad_id=resguardo.pk,
        entidad_etiqueta=f"Resguardo {resguardo.pk}", actor=recibido_por,
        antes={"estado": ResguardoTrabajador.EstadoResguardo.ACTIVO},
        despues={"estado": resguardo.estado},
        referencias={"resguardo_id": resguardo.pk, "movimiento_id": cierre.pk,
                     "trabajador_id": resguardo.trabajador_id},
        metadatos={"cantidad": cantidad_total, "parcial": not cerrado},
        clave_deduplicacion=f"rrhh:resguardo:{resguardo.pk}:cierre:{cierre.pk}",
    )
    return {
        "cierre": cierre,
        "resguardo": resguardo,
        "cantidad_total": cantidad_total,
        "cerrado": cerrado,
    }
