from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.almacen.models import (
    ExistenciaAlmacen,
    EvidenciaEntregaAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    PrestamoHerramientaAlmacen,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenDetalle,
    ValeSalidaAlmacenInstalador,
)
from apps.recursos_humanos.services.instaladores_service import (
    tecnicos_instaladores_activos,
)
from apps.ventas.models import SiteSurveyEntrada
from django.db.models import Q


CERO = Decimal("0.00")


class ErrorEntregaAlmacen(ValueError):
    """
    Error funcional que impide confirmar una entrega.

    Toda la operación se ejecuta dentro de una transacción,
    por lo que un error no debe dejar inventario parcialmente
    descontado.
    """


@dataclass(frozen=True)
class ResultadoEntregaAlmacen:
    vale_id: int
    folio: str
    total_partidas: int
    total_cantidad: Decimal
    total_consumibles: Decimal
    total_retornables: Decimal
    sin_cambios: bool = False


def instaladores_disponibles():
    return tecnicos_instaladores_activos()


def asignaciones_instaladores_preparacion(preparacion):
    requisicion = preparacion.requisicion
    site_survey = (
        SiteSurveyEntrada.objects.prefetch_related(
            "instaladores_asignados__trabajador__area",
            "instaladores_asignados__trabajador__puesto",
        )
        .filter(
            Q(expediente_id=requisicion.expediente_id)
            | Q(cotizacion_id=requisicion.cotizacion_id),
            activo=True,
        )
        .order_by("-recibido_en", "-pk")
        .first()
    )
    return site_survey, list(
        site_survey.instaladores_asignados.filter(activo=True) if site_survey else []
    )


@transaction.atomic
def generar_vale_preparacion(preparacion_id, usuario, observaciones=None):
    """Congela el vale para impresión sin consumir reservas ni existencias."""
    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion")
        .get(pk=preparacion_id)
    )
    existente = ValeSalidaAlmacen.objects.filter(preparacion=preparacion).first()
    if existente:
        return existente, True
    if preparacion.estado != PreparacionServicioAlmacen.Estado.LISTA_ENTREGA:
        raise ErrorEntregaAlmacen("La preparación debe estar cerrada y lista para entrega.")

    site_survey, asignaciones = asignaciones_instaladores_preparacion(preparacion)
    if not site_survey or not asignaciones:
        raise ErrorEntregaAlmacen(
            "El servicio no tiene instaladores asignados desde el Site Survey."
        )
    no_vinculadas = [a.nombre_snapshot for a in asignaciones if not a.trabajador_id]
    if no_vinculadas:
        raise ErrorEntregaAlmacen(
            "Hay instaladores del Site Survey pendientes de vincular con RH: "
            + ", ".join(no_vinculadas)
            + "."
        )
    vigentes = set(instaladores_disponibles().values_list("pk", flat=True))
    if any(a.trabajador_id not in vigentes for a in asignaciones):
        raise ErrorEntregaAlmacen(
            "Uno de los instaladores asignados ya no es un técnico activo."
        )

    reservas = list(
        ReservaMaterialAlmacen.objects.select_for_update()
        .select_related("detalle_preparacion__producto__unidad", "existencia")
        .filter(
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by("pk")
    )
    if not reservas:
        raise ErrorEntregaAlmacen("No existen reservas activas para generar el vale.")

    vale = ValeSalidaAlmacen.objects.create(
        preparacion=preparacion,
        folio=f"VS-{preparacion.pk:08d}",
        estado=ValeSalidaAlmacen.Estado.BORRADOR,
        generado_por=usuario,
        fecha_generacion=timezone.now(),
        observaciones=(observaciones or "").strip() or None,
    )
    for asignacion in asignaciones:
        trabajador = asignacion.trabajador
        ValeSalidaAlmacenInstalador.objects.create(
            vale=vale,
            trabajador=trabajador,
            nombre_snapshot=trabajador.nombre_completo,
            puesto_snapshot=trabajador.puesto.nombre,
        )
    for reserva in reservas:
        detalle = reserva.detalle_preparacion
        producto = detalle.producto
        ValeSalidaAlmacenDetalle.objects.create(
            vale=vale,
            reserva=reserva,
            detalle_preparacion=detalle,
            producto=producto,
            existencia_origen=reserva.existencia,
            cantidad=reserva.cantidad,
            tipo_control=producto.tipo_control,
            origen_preparacion=detalle.origen,
            producto_nombre=producto.nombre,
            producto_codigo=producto.codigo or None,
            unidad=_unidad_snapshot(producto),
        )
    return vale, False


@transaction.atomic
def registrar_impresion_vale(vale_id):
    vale = ValeSalidaAlmacen.objects.select_for_update().get(pk=vale_id)
    if vale.estado == ValeSalidaAlmacen.Estado.BORRADOR:
        vale.estado = ValeSalidaAlmacen.Estado.IMPRESO
    vale.numero_impresiones += 1
    vale.fecha_ultima_impresion = timezone.now()
    vale.save(update_fields=["estado", "numero_impresiones", "fecha_ultima_impresion", "actualizado_en"])
    return vale


def evidencias_faltantes(vale):
    tipos = set(vale.evidencias.values_list("tipo", flat=True))
    faltantes = []
    if EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO not in tipos:
        faltantes.append("fotografía del material en conjunto")
    if EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO not in tipos:
        faltantes.append("vale firmado")
    tiene_retornables = vale.detalles.filter(
        tipo_control=ProductoAlmacen.TipoControl.RETORNABLE
    ).exists()
    if tiene_retornables and EvidenciaEntregaAlmacen.Tipo.HERRAMIENTA_DETALLE not in tipos:
        faltantes.append("fotografía de herramientas y su condición")
    return faltantes


def _unidad_snapshot(producto):
    """
    Conserva en el vale la unidad visible en el momento
    de la entrega.
    """

    unidad = getattr(producto, "unidad", None)

    if not unidad:
        return ""

    abreviatura = getattr(unidad, "abreviatura", None)

    if abreviatura:
        return str(abreviatura)

    nombre = getattr(unidad, "nombre", None)

    if nombre:
        return str(nombre)

    return str(unidad)


def _resultado_desde_vale(vale, sin_cambios=False):

    detalles = list(
        vale.detalles.select_related(
            "producto",
        ).all()
    )

    total_cantidad = sum(
        (
            detalle.cantidad or CERO
            for detalle in detalles
        ),
        CERO,
    )

    total_consumibles = sum(
        (
            detalle.cantidad or CERO
            for detalle in detalles
            if detalle.tipo_control
            == ProductoAlmacen.TipoControl.CONSUMIBLE
        ),
        CERO,
    )

    total_retornables = sum(
        (
            detalle.cantidad or CERO
            for detalle in detalles
            if detalle.tipo_control
            == ProductoAlmacen.TipoControl.RETORNABLE
        ),
        CERO,
    )

    total_partidas = len(
        {
            detalle.detalle_preparacion_id
            for detalle in detalles
        }
    )

    return ResultadoEntregaAlmacen(
        vale_id=vale.pk,
        folio=vale.folio,
        total_partidas=total_partidas,
        total_cantidad=total_cantidad,
        total_consumibles=total_consumibles,
        total_retornables=total_retornables,
        sin_cambios=sin_cambios,
    )


@transaction.atomic
def confirmar_entrega_preparacion(
    preparacion_id,
    usuario,
    recibido_por_nombre=None,
    observaciones=None,
):
    """
    Confirma la salida física de una preparación.

    Esta función es la ÚNICA responsable de convertir reservas
    activas en material entregado.

    La operación es idempotente:
    - una preparación solo genera un vale;
    - si se llama nuevamente, devuelve el vale existente;
    - nunca descuenta dos veces el inventario.

    Al entregar:
    - cantidad_total disminuye;
    - cantidad_reservada disminuye;
    - cantidad_disponible se recalcula por ExistenciaAlmacen.save();
    - la reserva pasa de ACTIVA a CONSUMIDA;
    - se crea el detalle histórico del vale;
    - los productos RETORNABLE crean un préstamo pendiente
      de devolución;
    - la preparación pasa a ENTREGADA.
    """

    # ============================================================
    # BLOQUEAR PREPARACIÓN
    # ============================================================

    preparacion = (
        PreparacionServicioAlmacen.objects
        .select_for_update()
        .select_related(
            "requisicion",
        )
        .get(
            pk=preparacion_id,
        )
    )


    # ============================================================
    # IDEMPOTENCIA
    #
    # Si ya existe vale, esta preparación ya fue entregada.
    # Nunca volvemos a descontar inventario.
    # ============================================================

    vale_existente = (
        ValeSalidaAlmacen.objects
        .filter(
            preparacion=preparacion,
        )
        .first()
    )

    if vale_existente and vale_existente.estado == ValeSalidaAlmacen.Estado.ENTREGADO:
        return _resultado_desde_vale(
            vale_existente,
            sin_cambios=True,
        )


    # ============================================================
    # ESTADO OBLIGATORIO
    # ============================================================

    if (
        preparacion.estado
        != PreparacionServicioAlmacen.Estado.LISTA_ENTREGA
    ):

        if (
            preparacion.estado
            == PreparacionServicioAlmacen.Estado.ENTREGADA
        ):

            raise ErrorEntregaAlmacen(
                (
                    "La preparación aparece como entregada, "
                    "pero no tiene un vale de salida asociado. "
                    "Revisa la consistencia de la información."
                )
            )

        raise ErrorEntregaAlmacen(
            (
                "La preparación todavía no está cerrada y "
                "lista para entrega."
            )
        )


    # ============================================================
    # BLOQUEAR DETALLES DE PREPARACIÓN
    # ============================================================

    detalles = list(
        PreparacionServicioDetalle.objects
        .select_for_update()
        .select_related(
            "producto",
            "producto__unidad",
        )
        .filter(
            preparacion=preparacion,
        )
        .order_by(
            "pk",
        )
    )

    detalles_operativos = [
        detalle
        for detalle in detalles
        if detalle.estado
        != PreparacionServicioDetalle.Estado.OMITIDO
    ]

    if not detalles_operativos:

        raise ErrorEntregaAlmacen(
            "La preparación no contiene material para entregar."
        )


    # ============================================================
    # BLOQUEAR RESERVAS ACTIVAS
    # ============================================================

    reservas = list(
        ReservaMaterialAlmacen.objects
        .select_for_update()
        .select_related(
            "detalle_preparacion",
            "detalle_preparacion__producto",
            "detalle_preparacion__producto__unidad",
            "existencia",
        )
        .filter(
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by(
            "existencia_id",
            "pk",
        )
    )

    if not reservas:

        raise ErrorEntregaAlmacen(
            (
                "La preparación está lista para entrega, "
                "pero no tiene reservas activas."
            )
        )


    # ============================================================
    # VERIFICAR QUE TODO SIGA COMPLETAMENTE APARTADO
    # ============================================================

    reservado_por_detalle = {}

    for reserva in reservas:

        reservado_por_detalle.setdefault(
            reserva.detalle_preparacion_id,
            CERO,
        )

        reservado_por_detalle[
            reserva.detalle_preparacion_id
        ] += reserva.cantidad


    for detalle in detalles_operativos:

        objetivo = (
            detalle.cantidad_objetivo
            or CERO
        )

        reservado = reservado_por_detalle.get(
            detalle.pk,
            CERO,
        )

        if objetivo <= CERO:

            raise ErrorEntregaAlmacen(
                (
                    f"La partida {detalle.pk} no tiene "
                    "una cantidad objetivo válida."
                )
            )

        if reservado != objetivo:

            raise ErrorEntregaAlmacen(
                (
                    f"La partida {detalle.pk} ya no coincide "
                    "con la cantidad reservada."
                )
            )

        if (
            detalle.estado
            != PreparacionServicioDetalle.Estado.APARTADO
        ):

            raise ErrorEntregaAlmacen(
                (
                    f"La partida {detalle.pk} no está marcada "
                    "como completamente apartada."
                )
            )


    # ============================================================
    # BLOQUEAR EXISTENCIAS
    # ============================================================

    existencia_ids = {
        reserva.existencia_id
        for reserva in reservas
    }

    existencias = {
        existencia.pk: existencia
        for existencia in (
            ExistenciaAlmacen.objects
            .select_for_update()
            .select_related(
                "producto",
                "ubicacion",
                "ubicacion__almacen",
            )
            .filter(
                pk__in=existencia_ids,
            )
            .order_by(
                "pk",
            )
        )
    }


    # ============================================================
    # VALIDACIÓN PREVIA
    #
    # Primero validamos TODO antes de modificar la primera fila.
    # ============================================================

    for reserva in reservas:

        existencia = existencias.get(
            reserva.existencia_id
        )

        if not existencia:

            raise ErrorEntregaAlmacen(
                (
                    "No se encontró una existencia asociada "
                    "con una reserva de la preparación."
                )
            )

        detalle = reserva.detalle_preparacion
        producto = detalle.producto

        if not producto:

            raise ErrorEntregaAlmacen(
                (
                    f"La partida {detalle.pk} no tiene "
                    "producto de Almacén relacionado."
                )
            )

        if existencia.producto_id != producto.pk:

            raise ErrorEntregaAlmacen(
                (
                    f"La reserva de {producto.nombre} apunta "
                    "a una existencia de otro producto."
                )
            )

        if reserva.cantidad <= CERO:

            raise ErrorEntregaAlmacen(
                "Existe una reserva con cantidad inválida."
            )

        if (
            existencia.cantidad_reservada
            < reserva.cantidad
        ):

            raise ErrorEntregaAlmacen(
                (
                    f"La cantidad reservada de "
                    f"{producto.nombre} no coincide "
                    "con la existencia actual."
                )
            )

        if (
            existencia.cantidad_total
            < reserva.cantidad
        ):

            raise ErrorEntregaAlmacen(
                (
                    f"La existencia física de "
                    f"{producto.nombre} es insuficiente "
                    "para confirmar la entrega."
                )
            )

        if producto.tipo_control not in {
            ProductoAlmacen.TipoControl.CONSUMIBLE,
            ProductoAlmacen.TipoControl.RETORNABLE,
        }:

            raise ErrorEntregaAlmacen(
                (
                    f"{producto.nombre} no está clasificado "
                    "como consumible o retornable."
                )
            )


    # ============================================================
    # VALIDAR VALE Y EVIDENCIAS
    #
    # El folio depende de la preparación, por lo que es estable
    # e idempotente.
    # ============================================================

    if not vale_existente:
        raise ErrorEntregaAlmacen("Primero genera e imprime el vale de salida.")
    faltantes = evidencias_faltantes(vale_existente)
    if faltantes:
        raise ErrorEntregaAlmacen("Falta cargar: " + ", ".join(faltantes) + ".")

    ahora = timezone.now()

    recibido_por_nombre = (
        (recibido_por_nombre or "").strip()
        or None
    )

    observaciones = (
        (observaciones or "").strip()
        or None
    )

    vale = vale_existente


    # ============================================================
    # PROCESAR SALIDA
    # ============================================================

    total_cantidad = CERO
    total_consumibles = CERO
    total_retornables = CERO

    partidas_entregadas = set()


    for reserva in reservas:

        detalle = reserva.detalle_preparacion
        producto = detalle.producto
        existencia = existencias[
            reserva.existencia_id
        ]

        cantidad = reserva.cantidad


        # --------------------------------------------------------
        # SACAR FÍSICAMENTE DEL ALMACÉN
        #
        # Tanto consumibles como retornables dejan de estar
        # físicamente disponibles dentro del almacén.
        # --------------------------------------------------------

        existencia.cantidad_total -= cantidad
        existencia.cantidad_reservada -= cantidad

        existencia.save(
            update_fields=[
                "cantidad_total",
                "cantidad_reservada",
                "cantidad_disponible",
                "actualizado_en",
            ]
        )


        # --------------------------------------------------------
        # CONSUMIR RESERVA
        # --------------------------------------------------------

        reserva.estado = (
            ReservaMaterialAlmacen.Estado.CONSUMIDA
        )

        reserva.consumida_por = usuario
        reserva.fecha_consumo = ahora

        reserva.save(
            update_fields=[
                "estado",
                "consumida_por",
                "fecha_consumo",
                "actualizado_en",
            ]
        )


        # --------------------------------------------------------
        # SNAPSHOT DEL VALE
        # --------------------------------------------------------

        detalle_vale = ValeSalidaAlmacenDetalle.objects.get(
            vale=vale,
            reserva=reserva,
        )


        # --------------------------------------------------------
        # RETORNABLE → PRÉSTAMO
        # --------------------------------------------------------

        if (
            producto.tipo_control
            == ProductoAlmacen.TipoControl.RETORNABLE
        ):

            PrestamoHerramientaAlmacen.objects.create(
                detalle_vale=detalle_vale,
                cantidad_prestada=cantidad,
                cantidad_devuelta=CERO,
                estado=(
                    PrestamoHerramientaAlmacen
                    .Estado
                    .PRESTADO
                ),
                fecha_prestamo=ahora,
            )

            total_retornables += cantidad


        else:

            total_consumibles += cantidad


        total_cantidad += cantidad

        partidas_entregadas.add(
            detalle.pk
        )


    # ============================================================
    # CERRAR PREPARACIÓN
    # ============================================================

    preparacion.estado = (
        PreparacionServicioAlmacen.Estado.ENTREGADA
    )

    preparacion.save(
        update_fields=[
            "estado",
            "actualizado_en",
        ]
    )

    vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO
    vale.entregado_por = usuario
    vale.fecha_entrega = ahora
    vale.recibido_por_nombre = ", ".join(
        vale.instaladores.values_list("nombre_snapshot", flat=True)
    ) or recibido_por_nombre
    if observaciones:
        vale.observaciones = observaciones
    vale.save(update_fields=[
        "estado", "entregado_por", "fecha_entrega", "recibido_por_nombre",
        "observaciones", "actualizado_en",
    ])


    return ResultadoEntregaAlmacen(
        vale_id=vale.pk,
        folio=vale.folio,
        total_partidas=len(partidas_entregadas),
        total_cantidad=total_cantidad,
        total_consumibles=total_consumibles,
        total_retornables=total_retornables,
        sin_cambios=False,
    )
