from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.db import transaction
from apps.sistema.services.auditoria_servicios import registrar_evento_servicio
from django.db.models import Sum
from django.utils import timezone

from django.core.exceptions import ValidationError
from apps.core.validadores_archivos import validar_archivo_privado

from apps.almacen.models import (
    CuarentenaAlmacen,
    DevolucionAlmacen,
    DevolucionAlmacenDetalle,
    EvidenciaDevolucionAlmacen,
    ExistenciaAlmacen,
    IncidenciaDevolucionAlmacen,
    PrestamoHerramientaAlmacen,
    ProductoAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenDetalle,
)


CERO = Decimal("0.00")

MAX_EVIDENCIA_BYTES = 15 * 1024 * 1024

class ErrorDevolucionAlmacen(ValueError):
    pass


@dataclass(frozen=True)
class ResultadoDevolucion:
    devolucion_id: int
    total_partidas: int
    total_cantidad: Decimal
    total_incidencias: int = 0
    sin_cambios: bool = False


def obtener_evidencia_general_regreso(vale):
    """Última fotografía general registrada para esta preparación/visita."""
    return (
        EvidenciaDevolucionAlmacen.objects.filter(
            devolucion__vale__preparacion_id=vale.preparacion_id,
            tipo=EvidenciaDevolucionAlmacen.Tipo.GENERAL_REGRESO,
            detalle_vale__isnull=True,
        )
        .select_related("devolucion", "cargada_por")
        .order_by("-creado_en", "-pk")
        .first()
    )


def cantidad_devuelta_detalle(detalle_vale):
    """
    Cantidad que físicamente regresó al Almacén.

    Incluye:
    - buen estado;
    - dañado;
    - incompleto.

    No incluye pérdidas porque una pérdida no es una devolución física.
    """

    return (
        detalle_vale.detalles_devolucion.filter(
            anulada=False,
            condicion__in=[
                DevolucionAlmacenDetalle.Condicion.BUENO,
                DevolucionAlmacenDetalle.Condicion.DANADO,
                DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
            ]
        ).aggregate(
            total=Sum("cantidad")
        )["total"]
        or CERO
    )


def cantidad_consumida_detalle(detalle_vale):
    """Cantidad consumible utilizada definitivamente en el servicio."""

    return (
        detalle_vale.detalles_devolucion.filter(
            anulada=False,
            condicion=DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
        ).aggregate(total=Sum("cantidad"))["total"]
        or CERO
    )


def cantidad_perdida_reportada_detalle(detalle_vale):
    """
    Cantidad que ya fue formalmente reportada como perdida.

    Mientras la incidencia no sea cancelada, esa cantidad no puede
    volver a registrarse mediante una nueva devolución ordinaria.
    """

    return (
        detalle_vale.incidencias_devolucion.filter(
            tipo=IncidenciaDevolucionAlmacen.Tipo.PERDIDA,
        )
        .exclude(
            estado=IncidenciaDevolucionAlmacen.Estado.CANCELADA,
        )
        .aggregate(
            total=Sum("cantidad")
        )["total"]
        or CERO
    )


def cantidad_disponible_devolucion_detalle(detalle_vale):
    """
    Cantidad máxima que todavía podría registrarse en una devolución.

    Para consumibles:
        representa material entregado que todavía podría regresar
        si no fue utilizado.

    Para retornables:
        representa la cantidad todavía no recuperada ni reportada
        formalmente como perdida.
    """

    entregada = detalle_vale.cantidad or CERO
    devuelta = cantidad_devuelta_detalle(detalle_vale)
    perdida = cantidad_perdida_reportada_detalle(detalle_vale)
    consumida = cantidad_consumida_detalle(detalle_vale)

    return max(
        entregada - devuelta - perdida - consumida,
        CERO,
    )


def cantidad_pendiente_detalle(detalle_vale):
    """
    Obligación de retorno todavía pendiente.

    Los consumibles no tienen obligación de regresar.
    Únicamente los productos RETORNABLE mantienen pendiente.
    """

    if (
        detalle_vale.tipo_control
        != ProductoAlmacen.TipoControl.RETORNABLE
    ):
        return CERO

    return cantidad_disponible_devolucion_detalle(
        detalle_vale
    )


def _normalizar_clave_idempotencia(valor):
    if not valor:
        raise ErrorDevolucionAlmacen(
            "No se recibió la clave de seguridad de la devolución."
        )

    try:
        return UUID(str(valor))
    except (ValueError, TypeError, AttributeError) as error:
        raise ErrorDevolucionAlmacen(
            "La clave de seguridad de la devolución no es válida."
        ) from error


def _validar_archivo_evidencia(archivo, descripcion):
    if not archivo:
        return

    try:
        validar_archivo_privado(archivo, max_bytes=MAX_EVIDENCIA_BYTES)
    except ValidationError as error:
        raise ErrorDevolucionAlmacen(
            f"La evidencia de {descripcion} no es válida: {' '.join(error.messages)}"
        ) from error


def _normalizar_partidas(partidas):
    """
    Formato nuevo esperado:

    {
        detalle_vale_id: {
            "cantidad": "1.00",
            "condicion": "BUENO",
            "observaciones": "",
            "foto": UploadedFile | None,
        }
    }

    También reconoce temporalmente el formato anterior:

        {detalle_vale_id: "1.00"}

    Ese formato se interpreta como BUENO, aunque las nuevas reglas
    de evidencia seguirán siendo obligatorias.
    """

    condiciones_validas = dict(
        DevolucionAlmacenDetalle.Condicion.choices
    )

    resultado = []

    for detalle_id, datos in (partidas or {}).items():

        try:
            detalle_id = int(detalle_id)
        except (TypeError, ValueError) as error:
            raise ErrorDevolucionAlmacen(
                "Se recibió una partida inválida."
            ) from error

        # El formulario compuesto envía varios destinos para una misma
        # partida. El formato anterior (un solo destino) sigue soportado para
        # servicios, pruebas y consumidores existentes.
        destinos = datos.get("destinos") if isinstance(datos, dict) else None
        if isinstance(destinos, dict):
            entradas = []
            for condicion_destino, datos_destino in destinos.items():
                datos_destino = dict(datos_destino or {})
                datos_destino["condicion"] = condicion_destino
                entradas.append(datos_destino)
        else:
            entradas = [datos]

        for entrada in entradas:
            datos = entrada
            if isinstance(datos, dict):

                valor_cantidad = datos.get(
                    "cantidad",
                    "0",
                )

                condicion = (
                    datos.get(
                        "condicion",
                        DevolucionAlmacenDetalle.Condicion.BUENO,
                    )
                    or DevolucionAlmacenDetalle.Condicion.BUENO
                ).strip().upper()

                observaciones = (
                    datos.get(
                        "observaciones",
                        "",
                    )
                    or ""
                ).strip()

                foto = (
                    datos.get("foto")
                    or datos.get("foto_regreso")
                )
                confirmacion_perdida = bool(
                    datos.get("confirmacion_perdida")
                )
            else:
                confirmacion_perdida = False
                valor_cantidad = datos
                condicion = DevolucionAlmacenDetalle.Condicion.BUENO
                observaciones = ""
                foto = None

            try:
                cantidad = Decimal(str(valor_cantidad or "0"))
            except (InvalidOperation, TypeError, ValueError) as error:
                raise ErrorDevolucionAlmacen(
                    "Hay una cantidad de devolución inválida."
                ) from error

            if cantidad < CERO:
                raise ErrorDevolucionAlmacen(
                    "La cantidad no puede ser negativa."
                )
            if cantidad == CERO:
                continue
            if condicion not in condiciones_validas:
                raise ErrorDevolucionAlmacen(
                    "La condición seleccionada no es válida."
                )

            resultado.append((detalle_id, {
                "cantidad": cantidad,
                "condicion": condicion,
                "observaciones": observaciones,
                "foto": foto,
                "confirmacion_perdida": confirmacion_perdida,
            }))


    return resultado


def _resultado_devolucion_existente(
    devolucion,
    sin_cambios=True,
):
    total_cantidad = (
        devolucion.detalles.aggregate(
            total=Sum("cantidad")
        )["total"]
        or CERO
    )

    ids_partidas = set(
        devolucion.detalles.values_list(
            "detalle_vale_id",
            flat=True,
        )
    )

    ids_partidas.update(
        devolucion.incidencias.values_list(
            "detalle_vale_id",
            flat=True,
        )
    )

    return ResultadoDevolucion(
        devolucion_id=devolucion.pk,
        total_partidas=len(ids_partidas),
        total_cantidad=total_cantidad,
        total_incidencias=devolucion.incidencias.count(),
        sin_cambios=sin_cambios,
    )


def _crear_incidencia(
    *,
    vale,
    devolucion,
    detalle_vale,
    tipo,
    cantidad,
    descripcion,
    usuario,
):
    incidencia = (
        IncidenciaDevolucionAlmacen.objects.create(
            vale=vale,
            devolucion=devolucion,
            detalle_vale=detalle_vale,
            tipo=tipo,
            cantidad=cantidad,
            descripcion=descripcion,
            estado=(
                IncidenciaDevolucionAlmacen
                .Estado
                .ABIERTA
            ),
            creada_por=usuario,
        )
    )

    incidencia.instaladores.set(
        vale.instaladores.all()
    )

    return incidencia



@transaction.atomic
def finalizar_vale_conciliado(vale_id, usuario):
    """
    Finaliza un vale previamente conciliado, sin registrar nuevos
    movimientos de inventario ni devoluciones ficticias.

    Retorna True si lo finalizó y False si ya estaba finalizado.
    """
    vale = (
        ValeSalidaAlmacen.objects
        .select_for_update()
        .select_related("preparacion__requisicion__expediente")
        .get(pk=vale_id)
    )

    if vale.estado == ValeSalidaAlmacen.Estado.VISITA_TERMINADA:
        return False

    if vale.estado != ValeSalidaAlmacen.Estado.ENTREGADO:
        raise ErrorDevolucionAlmacen(
            "Solo se pueden finalizar vales entregados."
        )

    detalles = list(
        ValeSalidaAlmacenDetalle.objects
        .select_for_update()
        .filter(vale_id=vale.pk)
        .order_by("pk")
    )

    from .longitudinal_operativo import metraje_pendiente_devolucion_longitudinal
    detalles_longitudinales = list(
        vale.detalles_longitudinales.select_for_update().order_by("pk")
    )

    if not detalles and not detalles_longitudinales:
        raise ErrorDevolucionAlmacen(
            "No se puede finalizar un vale sin partidas."
        )

    pendientes = [
        detalle for detalle in detalles
        if cantidad_disponible_devolucion_detalle(detalle) > CERO
    ]
    pendientes_longitudinales = [
        detalle
        for detalle in detalles_longitudinales
        if metraje_pendiente_devolucion_longitudinal(detalle) > CERO
    ]

    if pendientes or pendientes_longitudinales:
        raise ErrorDevolucionAlmacen(
            "No se puede finalizar el vale: todavía existen "
            "materiales pendientes de justificar."
        )

    vale.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
    vale.fecha_visita_terminada = timezone.now()
    vale.visita_terminada_por = usuario
    vale.save(update_fields=[
        "estado",
        "fecha_visita_terminada",
        "visita_terminada_por",
        "actualizado_en",
    ])

    registrar_evento_servicio(
        modulo="ALMACEN",
        accion="VISITA_CONCILIADA",
        descripcion=f"La visita del vale {vale.folio} quedó conciliada.",
        entidad_tipo="almacen.ValeSalidaAlmacen",
        entidad_id=vale.pk,
        entidad_etiqueta=vale.folio,
        actor=usuario,
        expediente=vale.preparacion.requisicion.expediente,
        despues={"estado": {"codigo": vale.estado}},
        referencias={
            "vale_id": vale.pk,
            "preparacion_id": vale.preparacion_id,
            "requisicion_id": vale.preparacion.requisicion_id,
        },
        metadatos={
            "numero_visita": vale.preparacion.numero_visita,
        },
        clave_deduplicacion=f"servicio:vale:{vale.pk}:conciliado",
    )

    return True


@transaction.atomic
def registrar_devolucion_vale(
    vale_id,
    usuario,
    clave_idempotencia,
    partidas,
    observaciones=None,
    foto_general=None,
    finalizar_si_completa=True,
):
    """
    Registra una revisión/devolución de material.

    Reglas:

    BUENO
        - vuelve a la existencia de origen;
        - cuenta como devuelto.

    DANADO
        - NO vuelve a existencia disponible;
        - se registra físicamente como devuelto;
        - entra en cuarentena;
        - genera incidencia.

    INCOMPLETO
        - NO vuelve a existencia disponible;
        - se registra físicamente como devuelto;
        - entra en cuarentena;
        - genera incidencia.

    PERDIDO
        - NO crea DevolucionAlmacenDetalle;
        - NO modifica inventario;
        - genera incidencia;
        - no incrementa cantidad_devuelta del préstamo.

    CONSUMIDO
        - solo aplica a materiales consumibles;
        - resuelve la cantidad utilizada en el servicio;
        - NO modifica inventario ni genera incidencia.

    La operación conserva:
        - transaction.atomic();
        - select_for_update();
        - idempotencia;
        - devoluciones parciales sucesivas.
    """

    clave = _normalizar_clave_idempotencia(
        clave_idempotencia
    )

    # ============================================================
    # BLOQUEAR VALE
    # ============================================================

    vale = (
        ValeSalidaAlmacen.objects
        .select_for_update()
        .get(
            pk=vale_id,
        )
    )

    # ============================================================
    # IDEMPOTENCIA
    # ============================================================

    existente = (
        DevolucionAlmacen.objects
        .filter(
            clave_idempotencia=clave,
        )
        .first()
    )

    if existente:

        if existente.vale_id != vale.pk:
            raise ErrorDevolucionAlmacen(
                (
                    "La clave de esta devolución ya fue utilizada "
                    "para otro vale."
                )
            )

        return _resultado_devolucion_existente(
            existente,
            sin_cambios=True,
        )

    # ============================================================
    # ESTADO DEL VALE
    # ============================================================

    if (
        vale.estado
        != ValeSalidaAlmacen.Estado.ENTREGADO
    ):
        raise ErrorDevolucionAlmacen(
            (
                "Solo se reciben devoluciones de "
                "vales ya entregados."
            )
        )

    partidas_normalizadas = _normalizar_partidas(
        partidas
    )

    if not partidas_normalizadas:
        raise ErrorDevolucionAlmacen(
            (
                "Captura al menos una cantidad regresada "
                "o reportada como perdida."
            )
        )

    # ============================================================
    # BLOQUEAR DETALLES DEL VALE
    # ============================================================

    detalle_ids = {detalle_id for detalle_id, _ in partidas_normalizadas}
    detalles = {
        detalle.pk: detalle
        for detalle in (
            ValeSalidaAlmacenDetalle.objects
            .select_for_update()
            .select_related(
                "producto",
                "existencia_origen",
            )
            .filter(
                vale=vale,
                pk__in=detalle_ids,
            )
            .order_by(
                "pk",
            )
        )
    }

    if (
        len(detalles)
        != len(detalle_ids)
    ):
        raise ErrorDevolucionAlmacen(
            "Una partida no pertenece al vale indicado."
        )

    # ============================================================
    # VALIDACIONES FUNCIONALES
    # ============================================================

    hay_regreso_fisico = False

    condiciones_incidencia = {
        DevolucionAlmacenDetalle.Condicion.DANADO,
        DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
        DevolucionAlmacenDetalle.Condicion.PERDIDO,
    }

    cantidades_por_detalle = {}
    for detalle_id, datos in partidas_normalizadas:
        cantidades_por_detalle[detalle_id] = (
            cantidades_por_detalle.get(detalle_id, CERO) + datos["cantidad"]
        )

    for detalle_id, cantidad_nueva in cantidades_por_detalle.items():
        detalle = detalles[detalle_id]
        disponible_devolucion = cantidad_disponible_devolucion_detalle(detalle)
        if cantidad_nueva > disponible_devolucion:
            raise ErrorDevolucionAlmacen(
                f"La nueva captura de {detalle.producto_nombre} supera el pendiente "
                f"disponible ({disponible_devolucion})."
            )

    for detalle_id, datos in partidas_normalizadas:
        confirmacion_perdida = datos["confirmacion_perdida"]

        detalle = detalles[detalle_id]

        cantidad = datos["cantidad"]
        condicion = datos["condicion"]
        observacion = datos["observaciones"]
        foto = datos["foto"]

        if (
            condicion == DevolucionAlmacenDetalle.Condicion.PERDIDO
            and detalle.tipo_control
            != ProductoAlmacen.TipoControl.RETORNABLE
        ):
            raise ErrorDevolucionAlmacen(
                (
                    f"{detalle.producto_nombre} es un material consumible; "
                    "no debe reportarse como herramienta perdida."
                )
            )

        if (
            condicion == DevolucionAlmacenDetalle.Condicion.CONSUMIDO
            and detalle.tipo_control
            != ProductoAlmacen.TipoControl.CONSUMIBLE
        ):
            raise ErrorDevolucionAlmacen(
                (
                    f"{detalle.producto_nombre} es una herramienta retornable; "
                    "no puede marcarse como utilizada en el servicio."
                )
            )

        if condicion not in {
            DevolucionAlmacenDetalle.Condicion.PERDIDO,
            DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
        }:
            hay_regreso_fisico = True

        # --------------------------------------------------------
        # DAÑO / INCOMPLETO / PÉRDIDA:
        # observación obligatoria.
        # --------------------------------------------------------

        if (
            condicion in condiciones_incidencia
            and not observacion
        ):
            raise ErrorDevolucionAlmacen(
                (
                    f"Debes indicar qué ocurrió con "
                    f"{detalle.producto_nombre}."
                )
            )



        # --------------------------------------------------------
        # DAÑO / INCOMPLETO / PÉRDIDA:
        # evidencia obligatoria.
        # --------------------------------------------------------

        if (
            condicion in {
                DevolucionAlmacenDetalle.Condicion.DANADO,
                DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
            }
            and not foto
        ):
            raise ErrorDevolucionAlmacen(
                (
                    f"Debes adjuntar evidencia de "
                    f"{detalle.producto_nombre}."
                )
            )

        if (
            condicion
            == DevolucionAlmacenDetalle.Condicion.PERDIDO
            and not confirmacion_perdida
        ):
            raise ErrorDevolucionAlmacen(
                (
                    f"Debes confirmar que "
                    f"{detalle.producto_nombre} "
                    "no fue recibido físicamente."
                )
            )

        if foto:
            _validar_archivo_evidencia(
                foto,
                detalle.producto_nombre,
            )

    # ============================================================
    # FOTO GENERAL OBLIGATORIA SI ALGO REGRESÓ FÍSICAMENTE
    # ============================================================

    evidencia_general_existente = obtener_evidencia_general_regreso(vale)

    if hay_regreso_fisico and not foto_general and not evidencia_general_existente:
        raise ErrorDevolucionAlmacen(
            (
                "Debes tomar o subir una fotografía general "
                "del material que regresó."
            )
        )

    if foto_general:
        _validar_archivo_evidencia(
            foto_general,
            "material regresado en conjunto",
        )

    # ============================================================
    # BLOQUEAR EXISTENCIAS DE ORIGEN
    # ============================================================

    existencia_ids = {
        detalle.existencia_origen_id
        for detalle in detalles.values()
    }

    existencias = {
        existencia.pk: existencia
        for existencia in (
            ExistenciaAlmacen.objects
            .select_for_update()
            .filter(
                pk__in=existencia_ids,
            )
            .order_by(
                "pk",
            )
        )
    }

    if len(existencias) != len(existencia_ids):
        raise ErrorDevolucionAlmacen(
            (
                "No se encontró una de las existencias "
                "de origen del vale."
            )
        )

    # ============================================================
    # CREAR CABECERA DE DEVOLUCIÓN
    #
    # También puede existir en una revisión compuesta únicamente
    # por pérdidas. En ese caso tendrá incidencias, pero no
    # DevolucionAlmacenDetalle.
    # ============================================================

    devolucion = DevolucionAlmacen.objects.create(
        vale=vale,
        clave_idempotencia=clave,
        recibida_por=usuario,
        fecha_recepcion=timezone.now(),
        observaciones=(
            (observaciones or "").strip()
            or None
        ),
    )

    # ============================================================
    # EVIDENCIA GENERAL
    # ============================================================

    if foto_general:

        EvidenciaDevolucionAlmacen.objects.create(
            devolucion=devolucion,
            detalle_vale=None,
            tipo=(
                EvidenciaDevolucionAlmacen
                .Tipo
                .GENERAL_REGRESO
            ),
            archivo=foto_general,
            observaciones=(
                (observaciones or "").strip()
                or None
            ),
            cargada_por=usuario,
        )

    total_cantidad = CERO
    total_incidencias = 0

    partidas_procesadas = set()

    # ============================================================
    # PROCESAR PARTIDAS
    # ============================================================

    for detalle_id, datos in partidas_normalizadas:

        detalle = detalles[detalle_id]

        cantidad = datos["cantidad"]
        condicion = datos["condicion"]
        observacion = datos["observaciones"]
        foto = datos["foto"]

        partidas_procesadas.add(
            detalle.pk
        )

        # ========================================================
        # CONSUMIDO
        #
        # Se utilizó en sitio: resuelve la cantidad sin representar
        # un regreso físico, reintegrar inventario ni abrir incidencia.
        # ========================================================

        if condicion == DevolucionAlmacenDetalle.Condicion.CONSUMIDO:
            DevolucionAlmacenDetalle.objects.create(
                devolucion=devolucion,
                detalle_vale=detalle,
                existencia_destino=None,
                cantidad=cantidad,
                condicion=condicion,
                observaciones=observacion or None,
            )
            continue

        # ========================================================
        # PERDIDO
        #
        # No regresó físicamente.
        # ========================================================

        if (
            condicion
            == DevolucionAlmacenDetalle.Condicion.PERDIDO
        ):

            _crear_incidencia(
                vale=vale,
                devolucion=devolucion,
                detalle_vale=detalle,
                tipo=(
                    IncidenciaDevolucionAlmacen
                    .Tipo
                    .PERDIDA
                ),
                cantidad=cantidad,
                descripcion=observacion,
                usuario=usuario,
            )

            total_incidencias += 1

            if foto:
                EvidenciaDevolucionAlmacen.objects.create(
                    devolucion=devolucion,
                    detalle_vale=detalle,
                    tipo=(
                        EvidenciaDevolucionAlmacen
                        .Tipo
                        .CONDICION
                    ),
                    archivo=foto,
                    observaciones=observacion,
                    cargada_por=usuario,
                )

            continue

        # ========================================================
        # REGRESO FÍSICO
        # ========================================================

        existencia_origen = existencias[
            detalle.existencia_origen_id
        ]

        existencia_destino = None

        # --------------------------------------------------------
        # BUENO
        # --------------------------------------------------------

        if (
            condicion
            == DevolucionAlmacenDetalle.Condicion.BUENO
        ):

            if not existencia_origen.activo:
                raise ErrorDevolucionAlmacen(
                    (
                        f"La existencia de origen de "
                        f"{detalle.producto_nombre} está inactiva. "
                        "No puede reintegrarse automáticamente."
                    )
                )

            existencia_origen.cantidad_total += cantidad

            existencia_origen.save(
                update_fields=[
                    "cantidad_total",
                    "cantidad_disponible",
                    "actualizado_en",
                ]
            )

            existencia_destino = existencia_origen

        # ========================================================
        # CREAR DETALLE DE DEVOLUCIÓN FÍSICA
        # ========================================================

        detalle_devolucion = (
            DevolucionAlmacenDetalle.objects.create(
                devolucion=devolucion,
                detalle_vale=detalle,
                existencia_destino=existencia_destino,
                cantidad=cantidad,
                condicion=condicion,
                observaciones=observacion or None,
            )
        )

        total_cantidad += cantidad

        # ========================================================
        # EVIDENCIA INDIVIDUAL
        # ========================================================

        if foto:

            if condicion in {
                DevolucionAlmacenDetalle.Condicion.DANADO,
                DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
            }:

                tipo_evidencia = (
                    EvidenciaDevolucionAlmacen
                    .Tipo
                    .CONDICION
                )

            elif (
                detalle.tipo_control
                == ProductoAlmacen.TipoControl.RETORNABLE
            ):

                tipo_evidencia = (
                    EvidenciaDevolucionAlmacen
                    .Tipo
                    .HERRAMIENTA_RETORNABLE
                )

            else:

                tipo_evidencia = (
                    EvidenciaDevolucionAlmacen
                    .Tipo
                    .CONDICION
                )

            EvidenciaDevolucionAlmacen.objects.create(
                devolucion=devolucion,
                detalle_vale=detalle,
                tipo=tipo_evidencia,
                archivo=foto,
                observaciones=observacion or None,
                cargada_por=usuario,
            )

        # ========================================================
        # DAÑADO / INCOMPLETO
        #
        # Físicamente regresó, pero NO vuelve a inventario
        # disponible.
        # ========================================================

        if condicion in {
            DevolucionAlmacenDetalle.Condicion.DANADO,
            DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
        }:

            CuarentenaAlmacen.objects.create(
                detalle_devolucion=detalle_devolucion,
                producto=detalle.producto,
                existencia_origen=existencia_origen,
                cantidad=cantidad,
                estado=(
                    CuarentenaAlmacen
                    .Estado
                    .PENDIENTE_REVISION
                ),
                observaciones=observacion,
                creada_por=usuario,
            )

            if (
                condicion
                == DevolucionAlmacenDetalle.Condicion.DANADO
            ):

                tipo_incidencia = (
                    IncidenciaDevolucionAlmacen
                    .Tipo
                    .DANIO
                )

            else:

                tipo_incidencia = (
                    IncidenciaDevolucionAlmacen
                    .Tipo
                    .INCOMPLETO
                )

            _crear_incidencia(
                vale=vale,
                devolucion=devolucion,
                detalle_vale=detalle,
                tipo=tipo_incidencia,
                cantidad=cantidad,
                descripcion=observacion,
                usuario=usuario,
            )

            total_incidencias += 1

        # ========================================================
        # ACTUALIZAR PRÉSTAMO RETORNABLE
        #
        # Bueno, dañado e incompleto sí regresaron físicamente.
        # ========================================================

        prestamo = (
            PrestamoHerramientaAlmacen.objects
            .select_for_update()
            .filter(
                detalle_vale=detalle,
            )
            .first()
        )

        if prestamo:

            nueva_cantidad_devuelta = (
                prestamo.cantidad_devuelta
                + cantidad
            )

            if (
                nueva_cantidad_devuelta
                > prestamo.cantidad_prestada
            ):
                raise ErrorDevolucionAlmacen(
                    (
                        f"La devolución de "
                        f"{detalle.producto_nombre} supera "
                        "la cantidad originalmente prestada."
                    )
                )

            prestamo.cantidad_devuelta = (
                nueva_cantidad_devuelta
            )

            prestamo.fecha_ultima_devolucion = (
                devolucion.fecha_recepcion
            )

            if (
                prestamo.cantidad_devuelta
                == prestamo.cantidad_prestada
            ):

                prestamo.estado = (
                    PrestamoHerramientaAlmacen
                    .Estado
                    .DEVUELTO
                )

            else:

                prestamo.estado = (
                    PrestamoHerramientaAlmacen
                    .Estado
                    .DEVOLUCION_PARCIAL
                )

            prestamo.save(
                update_fields=[
                    "cantidad_devuelta",
                    "fecha_ultima_devolucion",
                    "estado",
                    "actualizado_en",
                ]
            )

    # La salida representa una visita operativa, no el servicio completo.
    # Cuando todas sus partidas ya tienen un destino documentado, cerramos
    # únicamente esta visita y conservamos abierto el expediente de Ventas.
    detalles_visita = list(
        ValeSalidaAlmacenDetalle.objects.select_for_update().filter(vale=vale)
    )
    from .longitudinal_operativo import metraje_pendiente_devolucion_longitudinal
    detalles_longitudinales_visita = list(
        vale.detalles_longitudinales.select_for_update().order_by("pk")
    )
    if (
        finalizar_si_completa
        and (detalles_visita or detalles_longitudinales_visita)
        and all(
        cantidad_disponible_devolucion_detalle(detalle) <= CERO
        for detalle in detalles_visita
        )
        and all(
            metraje_pendiente_devolucion_longitudinal(detalle) <= CERO
            for detalle in detalles_longitudinales_visita
        )
    ):
        vale.estado = ValeSalidaAlmacen.Estado.VISITA_TERMINADA
        vale.fecha_visita_terminada = devolucion.fecha_recepcion
        vale.visita_terminada_por = usuario
        vale.save(
            update_fields=[
                "estado",
                "fecha_visita_terminada",
                "visita_terminada_por",
                "actualizado_en",
            ]
        )

    registrar_evento_servicio(
        modulo="ALMACEN", accion="DEVOLUCION_REGISTRADA",
        descripcion=f"Se registró una devolución del vale {vale.folio}.",
        entidad_tipo="almacen.DevolucionAlmacen", entidad_id=devolucion.pk,
        entidad_etiqueta=vale.folio, actor=usuario,
        expediente=vale.preparacion.requisicion.expediente,
        despues={"estado": {"codigo": vale.estado}},
        referencias={"devolucion_id": devolucion.pk, "vale_id": vale.pk,
                     "preparacion_id": vale.preparacion_id,
                     "requisicion_id": vale.preparacion.requisicion_id},
        metadatos={"cantidad": str(total_cantidad), "total_partidas": len(partidas_procesadas),
                   "total_incidencias": total_incidencias,
                   "numero_visita": vale.preparacion.numero_visita},
        clave_deduplicacion=f"servicio:devolucion:{devolucion.pk}",
    )
    if vale.estado == ValeSalidaAlmacen.Estado.VISITA_TERMINADA:
        registrar_evento_servicio(
            modulo="ALMACEN", accion="VISITA_CONCILIADA",
            descripcion=f"La visita del vale {vale.folio} quedó conciliada.",
            entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
            entidad_etiqueta=vale.folio, actor=usuario,
            expediente=vale.preparacion.requisicion.expediente,
            despues={"estado": {"codigo": vale.estado}},
            referencias={"devolucion_id": devolucion.pk, "vale_id": vale.pk,
                         "preparacion_id": vale.preparacion_id,
                         "requisicion_id": vale.preparacion.requisicion_id},
            metadatos={"numero_visita": vale.preparacion.numero_visita},
            clave_deduplicacion=f"servicio:vale:{vale.pk}:conciliado",
        )

    return ResultadoDevolucion(
        devolucion_id=devolucion.pk,
        total_partidas=len(partidas_procesadas),
        total_cantidad=total_cantidad,
        total_incidencias=total_incidencias,
        sin_cambios=False,
    )
