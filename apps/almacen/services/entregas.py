from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from apps.sistema.services.auditoria_servicios import registrar_evento_servicio
from django.db.models import Max
from django.utils import timezone

from apps.almacen.models import (
    ExistenciaAlmacen,
    EvidenciaEntregaAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    PrestamoHerramientaAlmacen,
    ProductoAlmacen,
    ReservaLongitudinalAlmacen,
    ReservaMaterialAlmacen,
    UnidadLongitudinalAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenDetalle,
    ValeSalidaLongitudinalDetalle,
    ValeSalidaAlmacenInstalador,
)
from apps.recursos_humanos.services.instaladores_service import (
    persona_puede_ser_responsable_tecnico,
    personas_responsables_tecnicos_activas,
    responsables_tecnicos_servicio_activos,
)
from apps.recursos_humanos.models import PersonaOperativa
from .reprogramaciones import horario_vigente_preparacion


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
    return personas_responsables_tecnicos_activas()


def instaladores_programados_preparacion(preparacion):
    """Técnicos realmente asignados a esta visita, no los propuestos originalmente."""
    personas = list(
        preparacion.instaladores_operativos.select_related(
            "trabajador__area", "trabajador__puesto",
            "personal_externo__area", "personal_externo__puesto",
        ).order_by("pk")
    )
    personas_trabajadores = {item.trabajador_id for item in personas if item.trabajador_id}
    legacy = list(
        preparacion.instaladores_programados.select_related(
            "area",
            "puesto",
        ).exclude(pk__in=personas_trabajadores).order_by(
            "apellido_paterno", "apellido_materno", "nombre", "pk"
        )
    )
    return personas + legacy


def _crear_snapshot_instalador(vale, persona):
    es_identidad = isinstance(persona, PersonaOperativa)
    return ValeSalidaAlmacenInstalador.objects.create(
        vale=vale,
        trabajador=persona.trabajador if es_identidad else persona,
        persona_operativa=(
            persona if es_identidad else getattr(persona, "identidad_operativa", None)
        ),
        nombre_snapshot=persona.nombre_completo,
        puesto_snapshot=getattr(persona.puesto, "nombre", "") or "",
    )


def vale_inicial_preparacion(preparacion):
    return preparacion.vales_salida.order_by("numero_salida", "pk").first()


def ultimo_vale_preparacion(preparacion):
    return preparacion.vales_salida.order_by("-numero_salida", "-pk").first()


def vale_operativo_preparacion(preparacion):
    """Selecciona el vale que todavía requiere la siguiente acción operativa."""
    vales = list(
        preparacion.vales_salida.prefetch_related("detalles").order_by(
            "numero_salida", "pk"
        )
    )
    if not vales:
        return None

    for vale in vales:
        if vale.estado in {
            ValeSalidaAlmacen.Estado.BORRADOR,
            ValeSalidaAlmacen.Estado.IMPRESO,
        }:
            return vale

    # Import local para evitar acoplar la carga de ambos servicios.
    from .devoluciones import cantidad_disponible_devolucion_detalle
    from .longitudinal_operativo import metraje_pendiente_devolucion_longitudinal

    for vale in vales:
        if vale.estado != ValeSalidaAlmacen.Estado.ENTREGADO:
            continue
        detalles = list(vale.detalles.all())
        detalles_longitudinales = list(vale.detalles_longitudinales.all())
        if (not detalles and not detalles_longitudinales) or any(
            cantidad_disponible_devolucion_detalle(detalle) > CERO
            for detalle in detalles
        ) or any(
            metraje_pendiente_devolucion_longitudinal(detalle) > CERO
            for detalle in detalles_longitudinales
        ):
            return vale

    # Todos están conciliados: el último queda como ancla documental para
    # registrar o consultar la conclusión global de la visita.
    return vales[-1]


def vales_preparacion_terminados(preparacion):
    """Indica si ningún vale de la visita conserva una acción logística."""
    vales = list(
        preparacion.vales_salida.prefetch_related("detalles").order_by(
            "numero_salida", "pk"
        )
    )
    if not vales:
        return False

    from .devoluciones import cantidad_disponible_devolucion_detalle
    from .longitudinal_operativo import metraje_pendiente_devolucion_longitudinal

    for vale in vales:
        if vale.estado in {
            ValeSalidaAlmacen.Estado.BORRADOR,
            ValeSalidaAlmacen.Estado.IMPRESO,
        }:
            return False
        if vale.estado == ValeSalidaAlmacen.Estado.ENTREGADO:
            detalles = list(vale.detalles.all())
            detalles_longitudinales = list(vale.detalles_longitudinales.all())
            if (not detalles and not detalles_longitudinales) or any(
                cantidad_disponible_devolucion_detalle(detalle) > CERO
                for detalle in detalles
            ) or any(
                metraje_pendiente_devolucion_longitudinal(detalle) > CERO
                for detalle in detalles_longitudinales
            ):
                return False
    return True


def _nota_salida(valor):
    if not isinstance(valor, str):
        raise ErrorEntregaAlmacen("Observación de partida inválida.")
    valor = valor.strip()
    if len(valor) > 250:
        raise ErrorEntregaAlmacen("Cada observación admite hasta 250 caracteres.")
    return valor or "Sin observaciones"


@transaction.atomic
def generar_vale_preparacion(preparacion_id, usuario, observaciones=None, observaciones_partidas=None):
    """Congela el vale para impresión sin consumir reservas ni existencias."""
    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion")
        .get(pk=preparacion_id)
    )
    from apps.ventas.models import RequisicionMaterialVenta
    from .preparaciones import (
        ErrorSolicitudPreparacion,
        asegurar_preparacion_enviada_almacen,
    )

    try:
        asegurar_preparacion_enviada_almacen(preparacion)
    except ErrorSolicitudPreparacion as exc:
        raise ErrorEntregaAlmacen(str(exc)) from exc

    if (
        preparacion.requisicion.estado
        == RequisicionMaterialVenta.EstadoRequisicion.GENERADA
    ):
        raise ErrorEntregaAlmacen(
            "La requisición todavía no fue enviada a Almacén."
        )
    existente = ValeSalidaAlmacen.objects.filter(
        preparacion=preparacion,
        numero_salida=1,
    ).first()
    if existente:
        return existente, True
    if preparacion.estado != PreparacionServicioAlmacen.Estado.LISTA_ENTREGA:
        raise ErrorEntregaAlmacen("La preparación debe estar cerrada y lista para entrega.")

    if not preparacion.fecha_programada:
        raise ErrorEntregaAlmacen(
            "La visita debe tener una fecha programada antes de generar el vale."
        )

    instaladores = instaladores_programados_preparacion(preparacion)
    if not instaladores:
        raise ErrorEntregaAlmacen(
            "La visita debe tener al menos un instalador programado antes de generar el vale."
        )
    if any(
        not persona_puede_ser_responsable_tecnico(instalador)
        if isinstance(instalador, PersonaOperativa)
        else not responsables_tecnicos_servicio_activos().filter(pk=instalador.pk).exists()
        for instalador in instaladores
    ):
        raise ErrorEntregaAlmacen(
            "Uno de los instaladores programados ya no es un técnico activo."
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
    reservas_longitudinales = list(
        ReservaLongitudinalAlmacen.objects.select_for_update()
        .select_related(
            "detalle_preparacion__producto",
            "unidad__existencia__ubicacion",
        )
        .filter(
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaLongitudinalAlmacen.Estado.ACTIVA,
        )
        .order_by("pk")
    )
    if not reservas and not reservas_longitudinales:
        raise ErrorEntregaAlmacen("No existen reservas activas para generar el vale.")

    notas = {}
    if observaciones_partidas is not None:
        for clave, valor in observaciones_partidas:
            if not str(clave).isascii() or not str(clave).isdigit():
                raise ErrorEntregaAlmacen("Partida de salida inválida.")
            clave = int(clave)
            if clave in notas:
                raise ErrorEntregaAlmacen("Observación de partida duplicada.")
            notas[clave] = _nota_salida(valor)
        if set(notas) != {r.pk for r in reservas}:
            raise ErrorEntregaAlmacen("Las reservas cambiaron. Recarga la preparación antes de generar el vale.")

    vale = ValeSalidaAlmacen.objects.create(
        preparacion=preparacion,
        folio=f"VS-{preparacion.pk:08d}",
        numero_salida=1,
        tipo_salida=ValeSalidaAlmacen.TipoSalida.INICIAL,
        estado=ValeSalidaAlmacen.Estado.BORRADOR,
        generado_por=usuario,
        fecha_generacion=timezone.now(),
        observaciones=(observaciones or "").strip() or None,
    )
    for trabajador in instaladores:
        _crear_snapshot_instalador(vale, trabajador)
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
            observaciones_salida=notas.get(reserva.pk, "Sin observaciones"),
        )
    for reserva in reservas_longitudinales:
        detalle = reserva.detalle_preparacion
        producto = detalle.producto
        unidad = reserva.unidad
        ValeSalidaLongitudinalDetalle.objects.create(
            vale=vale,
            reserva=reserva,
            detalle_preparacion=detalle,
            unidad=unidad,
            producto=producto,
            existencia_origen=unidad.existencia,
            identificador=unidad.identificador,
            producto_nombre=producto.nombre,
            producto_codigo=producto.codigo or None,
            ubicacion_origen=unidad.ubicacion_fisica.etiqueta_completa,
            metraje_fisico=reserva.metraje_fisico,
            metraje_requerido=reserva.metraje_aplicado,
            observaciones_salida="Sin observaciones",
        )
    registrar_evento_servicio(
        modulo="ALMACEN", accion="VALE_GENERADO",
        descripcion=f"Se generó el vale {vale.folio}.",
        entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
        entidad_etiqueta=vale.folio, actor=usuario,
        expediente=preparacion.requisicion.expediente,
        despues={"estado": {"codigo": vale.estado}},
        referencias={"vale_id": vale.pk, "preparacion_id": preparacion.pk,
                     "requisicion_id": preparacion.requisicion_id},
        metadatos={"total_partidas": vale.detalles.count(), "numero_visita": preparacion.numero_visita},
        clave_deduplicacion=f"servicio:vale:{vale.pk}:generado",
    )
    return vale, False


@transaction.atomic
def generar_salida_adicional_visita(
    preparacion_id,
    usuario,
    producto_id=None,
    cantidad=None,
    observaciones=None,
    partidas=None,
):
    """
    Reserva material y genera UN solo vale adicional para una visita en sitio.

    Permite:
    - compatibilidad histórica con producto_id + cantidad;
    - varias partidas en una misma salida mediante `partidas`.

    Ejemplo:
    partidas = [
        {"producto_id": 10, "cantidad": "5"},
        {"producto_id": 20, "cantidad": "2"},
    ]
    """

    from .reservas import reservar_material_detalle

    # ============================================================
    # NORMALIZAR PARTIDAS
    # ============================================================

    if partidas is None:
        partidas = [
            {
                "producto_id": producto_id,
                "cantidad": cantidad,
            }
        ]

    if not isinstance(partidas, (list, tuple)) or not partidas:
        raise ErrorEntregaAlmacen(
            "Agrega al menos un material o herramienta."
        )

    # Agrupamos productos repetidos para evitar dos partidas
    # del mismo producto dentro del mismo vale.
    solicitudes = {}
    notas_productos = {}

    for partida in partidas:

        producto_partida_id = partida.get("producto_id")
        cantidad_partida = partida.get("cantidad")

        try:
            producto_partida_id = int(producto_partida_id)
        except (TypeError, ValueError):
            raise ErrorEntregaAlmacen(
                "Selecciona correctamente todos los productos."
            )

        try:
            cantidad_partida = Decimal(str(cantidad_partida))
        except (TypeError, ValueError, ArithmeticError):
            raise ErrorEntregaAlmacen(
                "Todas las cantidades deben ser válidas."
            )

        if not cantidad_partida.is_finite() or cantidad_partida <= CERO:
            raise ErrorEntregaAlmacen(
                "Todas las cantidades deben ser mayores que cero."
            )

        nota = _nota_salida(partida.get("observaciones", ""))
        if producto_partida_id in notas_productos and notas_productos[producto_partida_id] != nota:
            raise ErrorEntregaAlmacen("Un producto repetido debe tener las mismas observaciones; unifica sus partidas.")
        notas_productos[producto_partida_id] = nota
        solicitudes.setdefault(
            producto_partida_id,
            CERO,
        )

        solicitudes[producto_partida_id] += cantidad_partida

    # ============================================================
    # BLOQUEAR VISITA
    # ============================================================

    preparacion = (
        PreparacionServicioAlmacen.objects
        .select_for_update()
        .select_related(
            "requisicion__expediente",
        )
        .get(
            pk=preparacion_id,
        )
    )

    if preparacion.estado != PreparacionServicioAlmacen.Estado.ENTREGADA:
        raise ErrorEntregaAlmacen(
            "Solo puede entregarse material adicional "
            "cuando la visita está en sitio."
        )

    if preparacion.requisicion.expediente.estado == "CERRADO":
        raise ErrorEntregaAlmacen(
            "El servicio ya está cerrado."
        )

    # Solo BORRADOR e IMPRESO representan una salida todavía pendiente.
    # Un vale CANCELADO no debe bloquear salidas futuras.
    if preparacion.vales_salida.filter(
        estado__in=[
            ValeSalidaAlmacen.Estado.BORRADOR,
            ValeSalidaAlmacen.Estado.IMPRESO,
        ]
    ).exists():
        raise ErrorEntregaAlmacen(
            "Ya existe un vale pendiente de completar para esta visita."
        )

    # ============================================================
    # VALIDAR PRODUCTOS
    # ============================================================

    productos = list(
        ProductoAlmacen.objects
        .select_for_update()
        .select_related(
            "unidad",
        )
        .filter(
            pk__in=solicitudes.keys(),
            activo=True,
        )
    )

    productos_por_id = {
        producto.pk: producto
        for producto in productos
    }

    if len(productos_por_id) != len(solicitudes):
        raise ErrorEntregaAlmacen(
            "Uno o más productos seleccionados no existen o están inactivos."
        )

    for producto in productos:

        if producto.tipo_control not in {
            ProductoAlmacen.TipoControl.CONSUMIBLE,
            ProductoAlmacen.TipoControl.RETORNABLE,
        }:
            raise ErrorEntregaAlmacen(
                (
                    f"{producto.nombre} debe estar clasificado "
                    "antes de entregarse."
                )
            )

    # ============================================================
    # INSTALADORES
    # ============================================================

    instaladores = instaladores_programados_preparacion(
        preparacion
    )

    if not instaladores:
        raise ErrorEntregaAlmacen(
            "La visita no tiene instaladores programados."
        )

    # ============================================================
    # SIGUIENTE NÚMERO DE SALIDA
    # ============================================================

    numero_salida = (
        preparacion.vales_salida.aggregate(
            numero=Max("numero_salida")
        )["numero"]
        or 0
    ) + 1

    # ============================================================
    # CREAR PARTIDAS ADICIONALES
    # ============================================================

    detalles_creados = []

    for producto_partida_id, cantidad_partida in solicitudes.items():

        producto = productos_por_id[producto_partida_id]

        origen = (
            PreparacionServicioDetalle.Origen.HERRAMIENTA
            if producto.tipo_control
            == ProductoAlmacen.TipoControl.RETORNABLE
            else PreparacionServicioDetalle.Origen.EXTRA
        )

        detalle = PreparacionServicioDetalle.objects.create(
            preparacion=preparacion,
            producto=producto,
            origen=origen,
            cantidad_cotizada=CERO,
            cantidad_objetivo=cantidad_partida,
            estado=PreparacionServicioDetalle.Estado.PENDIENTE,
            observaciones=(observaciones or "").strip() or None,
            agregado_por=usuario,
        )

        detalles_creados.append(
            (
                detalle,
                producto,
            )
        )

    # ============================================================
    # RESERVAR TODO
    #
    # El motor normal solo permite reservar mientras la preparación
    # está abierta. El cambio queda dentro de esta transacción.
    #
    # Si UNA sola partida falla, transaction.atomic revierte TODAS.
    # ============================================================

    preparacion.estado = (
        PreparacionServicioAlmacen.Estado.EN_PREPARACION
    )

    preparacion.save(
        update_fields=[
            "estado",
            "actualizado_en",
        ]
    )

    reservas_por_detalle = []

    for detalle, producto in detalles_creados:

        resultado = reservar_material_detalle(
            detalle.pk,
            usuario,
        )

        if not resultado.completa:
            raise ErrorEntregaAlmacen(
                (
                    f"La existencia disponible de {producto.nombre} "
                    "no cubre completamente la salida adicional."
                )
            )

        reservas = list(
            ReservaMaterialAlmacen.objects
            .select_related(
                "detalle_preparacion__producto__unidad",
                "existencia",
            )
            .filter(
                detalle_preparacion=detalle,
                estado=ReservaMaterialAlmacen.Estado.ACTIVA,
            )
        )

        if not reservas:
            raise ErrorEntregaAlmacen(
                (
                    f"No fue posible reservar existencia "
                    f"para {producto.nombre}."
                )
            )

        reservas_por_detalle.append(
            (
                detalle,
                producto,
                reservas,
            )
        )

    # Volvemos a EN SITIO.
    preparacion.estado = (
        PreparacionServicioAlmacen.Estado.ENTREGADA
    )

    preparacion.save(
        update_fields=[
            "estado",
            "actualizado_en",
        ]
    )

    # ============================================================
    # CREAR UN SOLO VALE
    # ============================================================

    vale = ValeSalidaAlmacen.objects.create(
        preparacion=preparacion,
        folio=(
            f"VS-{preparacion.pk:08d}-"
            f"{numero_salida:02d}"
        ),
        numero_salida=numero_salida,
        tipo_salida=ValeSalidaAlmacen.TipoSalida.ADICIONAL,
        estado=ValeSalidaAlmacen.Estado.BORRADOR,
        generado_por=usuario,
        fecha_generacion=timezone.now(),
        observaciones=(observaciones or "").strip() or None,
    )

    # ============================================================
    # SNAPSHOT DE INSTALADORES
    # ============================================================

    for trabajador in instaladores:
        _crear_snapshot_instalador(vale, trabajador)

    # ============================================================
    # SNAPSHOT DE TODAS LAS PARTIDAS DEL VALE
    # ============================================================

    for detalle, producto, reservas in reservas_por_detalle:

        for reserva in reservas:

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
                observaciones_salida=notas_productos[producto.pk],
            )

    return vale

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
    detalles_longitudinales = list(vale.detalles_longitudinales.all())

    total_cantidad = sum(
        (
            detalle.cantidad or CERO
            for detalle in detalles
        ),
        CERO,
    ) + sum(
        (detalle.metraje_fisico or CERO for detalle in detalles_longitudinales),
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
    ) + sum(
        (detalle.metraje_fisico or CERO for detalle in detalles_longitudinales),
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
            for detalle in [*detalles, *detalles_longitudinales]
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
    receptor_persona_id=None,
    observaciones=None,
):
    """
    Confirma la salida física de una preparación.

    Esta función es la ÚNICA responsable de convertir reservas
    activas en material entregado.

    La operación es idempotente:
    - una preparación puede tener varias salidas;
    - cada confirmación procesa únicamente el vale pendiente actual;
    - un vale ya entregado nunca vuelve a descontar inventario.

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
    # VALE PENDIENTE DE ENTREGA
    #
    # Una misma visita puede tener:
    # - vale inicial;
    # - uno o más vales adicionales.
    #
    # Para confirmar una entrega únicamente puede existir como
    # pendiente un vale BORRADOR o IMPRESO.
    # ============================================================

    vale_existente = (
        ValeSalidaAlmacen.objects
        .select_for_update()
        .filter(
            preparacion=preparacion,
            estado__in=[
                ValeSalidaAlmacen.Estado.BORRADOR,
                ValeSalidaAlmacen.Estado.IMPRESO,
            ],
        )
        .order_by(
            "-numero_salida",
            "-pk",
        )
        .first()
    )

    # ============================================================
    # IDEMPOTENCIA
    #
    # Si ya no existe un vale pendiente, pero la última salida ya
    # fue entregada o incluso terminó su devolución, no volvemos
    # a descontar inventario.
    # ============================================================

    if vale_existente is None:

        ultimo_vale = ultimo_vale_preparacion(
            preparacion
        )

        if (
            ultimo_vale
            and ultimo_vale.estado
            in {
                ValeSalidaAlmacen.Estado.ENTREGADO,
                ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
            }
        ):

            return _resultado_desde_vale(
                ultimo_vale,
                sin_cambios=True,
            )

        raise ErrorEntregaAlmacen(
            "No existe un vale pendiente de entrega para esta visita."
        )

    horario_vigente = horario_vigente_preparacion(preparacion)
    if horario_vigente is None:
        raise ErrorEntregaAlmacen(
            "La visita debe tener fecha y horario vigentes antes de entregar materiales."
        )
    if timezone.now() < horario_vigente:
        raise ErrorEntregaAlmacen(
            "La entrega no puede confirmarse antes del horario vigente del servicio. "
            "Solicita la reprogramación a Dirección si necesitas adelantarla."
        )

    estado_valido = (
        preparacion.estado == PreparacionServicioAlmacen.Estado.LISTA_ENTREGA
        or (
            vale_existente
            and vale_existente.tipo_salida == ValeSalidaAlmacen.TipoSalida.ADICIONAL
            and preparacion.estado == PreparacionServicioAlmacen.Estado.ENTREGADA
        )
    )

    if not estado_valido:

        if preparacion.estado == PreparacionServicioAlmacen.Estado.ENTREGADA:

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
    detalle_ids_vale = set(
        vale_existente.detalles.values_list(
            "detalle_preparacion_id",
            flat=True,
        )
    )
    detalle_ids_vale.update(
        vale_existente.detalles_longitudinales.values_list(
            "detalle_preparacion_id",
            flat=True,
        )
    )

    if not detalle_ids_vale:

        raise ErrorEntregaAlmacen(
            "El vale pendiente no contiene partidas para entregar."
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
            pk__in=detalle_ids_vale,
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
    reserva_ids_vale = set(
        vale_existente.detalles.values_list(
            "reserva_id",
            flat=True,
        )
    )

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
            pk__in=reserva_ids_vale,
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaMaterialAlmacen.Estado.ACTIVA,
        )
        .order_by(
            "existencia_id",
            "pk",
        )
    )

    reserva_ids_longitudinales = set(
        vale_existente.detalles_longitudinales.values_list(
            "reserva_id", flat=True
        )
    )
    reservas_longitudinales = list(
        ReservaLongitudinalAlmacen.objects.select_for_update()
        .select_related(
            "detalle_preparacion__producto__unidad",
            "unidad__existencia__ubicacion",
        )
        .filter(
            pk__in=reserva_ids_longitudinales,
            detalle_preparacion__preparacion=preparacion,
            estado=ReservaLongitudinalAlmacen.Estado.ACTIVA,
        )
        .order_by("unidad_id", "pk")
    )

    if not reservas and not reservas_longitudinales:

        raise ErrorEntregaAlmacen(
            (
                "La preparación está lista para entrega, "
                "pero no tiene reservas activas."
            )
        )

    # En salidas adicionales solo se validan las partidas que pertenecen
    # al vale pendiente actual; las anteriores ya tienen reservas consumidas.
    ids_detalles_reservados = {
        reserva.detalle_preparacion_id for reserva in reservas
    }
    ids_detalles_reservados.update(
        reserva.detalle_preparacion_id for reserva in reservas_longitudinales
    )
    detalles_operativos = [
        detalle
        for detalle in detalles_operativos
        if detalle.pk in ids_detalles_reservados
    ]
    ids_detalles_reservados = {
        reserva.detalle_preparacion_id
        for reserva in reservas
    }
    ids_detalles_reservados.update(
        reserva.detalle_preparacion_id for reserva in reservas_longitudinales
    )

    if ids_detalles_reservados != detalle_ids_vale:
        raise ErrorEntregaAlmacen(
            (
                "Las reservas activas no coinciden con las "
                "partidas del vale pendiente."
            )
        )

    detalles_operativos = [
        detalle
        for detalle in detalles_operativos
        if detalle.pk in ids_detalles_reservados
    ]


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

    reservado_longitudinal_por_detalle = {}
    for reserva in reservas_longitudinales:
        reservado_longitudinal_por_detalle.setdefault(
            reserva.detalle_preparacion_id, CERO
        )
        reservado_longitudinal_por_detalle[
            reserva.detalle_preparacion_id
        ] += reserva.metraje_aplicado


    for detalle in detalles_operativos:

        objetivo = (
            detalle.cantidad_objetivo
            or CERO
        )

        if detalle.producto.control_longitudinal:
            reservado = reservado_longitudinal_por_detalle.get(detalle.pk, CERO)
        else:
            reservado = reservado_por_detalle.get(detalle.pk, CERO)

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

    for reserva in reservas_longitudinales:
        unidad = reserva.unidad
        producto = reserva.detalle_preparacion.producto
        if not producto.control_longitudinal or not producto.es_longitudinal:
            raise ErrorEntregaAlmacen(
                f"{producto.nombre} ya no tiene control longitudinal activo."
            )
        if unidad.existencia.producto_id != producto.pk:
            raise ErrorEntregaAlmacen(
                f"La unidad {unidad.identificador} pertenece a otro producto."
            )
        if (
            unidad.estado_operativo
            != UnidadLongitudinalAlmacen.EstadoOperativo.RESERVADO
            or unidad.metraje_actual != reserva.metraje_fisico
        ):
            raise ErrorEntregaAlmacen(
                f"La unidad {unidad.identificador} cambió después de reservarse."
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
    instaladores_vale = list(
        vale.instaladores.select_for_update().select_related("persona_operativa")
    )
    candidatos_receptor = {
        item.persona_operativa_id: item
        for item in instaladores_vale if item.persona_operativa_id
    }
    receptor = None
    if receptor_persona_id:
        try:
            receptor_id = int(receptor_persona_id)
        except (TypeError, ValueError) as exc:
            raise ErrorEntregaAlmacen("Selecciona un receptor válido.") from exc
        asignacion_receptor = candidatos_receptor.get(receptor_id)
        if not asignacion_receptor:
            raise ErrorEntregaAlmacen(
                "El receptor debe pertenecer a los responsables de esta visita."
            )
        receptor = asignacion_receptor.persona_operativa
    elif len(candidatos_receptor) == 1:
        asignacion_receptor = next(iter(candidatos_receptor.values()))
        receptor = asignacion_receptor.persona_operativa
    elif len(candidatos_receptor) > 1:
        raise ErrorEntregaAlmacen(
            "Selecciona quién recibe y queda como custodio del material."
        )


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

    for reserva in reservas_longitudinales:
        unidad = UnidadLongitudinalAlmacen.objects.select_for_update().get(
            pk=reserva.unidad_id
        )
        unidad.estado_operativo = UnidadLongitudinalAlmacen.EstadoOperativo.ENTREGADO
        unidad.save(update_fields=["estado_operativo", "actualizado_en"])
        reserva.estado = ReservaLongitudinalAlmacen.Estado.ENTREGADA
        reserva.entregada_por = usuario
        reserva.fecha_entrega = ahora
        reserva.save(
            update_fields=[
                "estado",
                "entregada_por",
                "fecha_entrega",
                "actualizado_en",
            ]
        )
        from .longitudinal_operativo import _uuid_movimiento
        from apps.almacen.models import MovimientoLongitudinalAlmacen

        MovimientoLongitudinalAlmacen.objects.create(
            unidad=unidad,
            tipo="ENTREGA",
            metraje_anterior=unidad.metraje_actual,
            metraje_posterior=unidad.metraje_actual,
            clave_idempotencia=_uuid_movimiento("ENTREGA", reserva.pk),
            referencia=vale.folio,
            detalle_preparatorio={
                "reserva_id": reserva.pk,
                "metraje_fisico": str(reserva.metraje_fisico),
                "metraje_requerido": str(reserva.metraje_aplicado),
            },
            registrado_por=usuario,
        )
        total_cantidad += reserva.metraje_fisico
        total_consumibles += reserva.metraje_fisico
        partidas_entregadas.add(reserva.detalle_preparacion_id)

    if reservas_longitudinales:
        from .saldos_longitudinales import sincronizar_existencias_longitudinales

        for producto_id in {
            reserva.detalle_preparacion.producto_id
            for reserva in reservas_longitudinales
        }:
            sincronizar_existencias_longitudinales(producto_id)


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
        [receptor.nombre_completo] if receptor else []
    ) or recibido_por_nombre
    vale.receptor_persona = receptor
    if receptor:
        vale.instaladores.update(es_custodio=False, fecha_asignacion_custodia=None)
        vale.instaladores.filter(persona_operativa=receptor).update(
            es_custodio=True, fecha_asignacion_custodia=ahora
        )
    if observaciones:
        vale.observaciones = observaciones
    vale.save(update_fields=[
        "estado", "entregado_por", "fecha_entrega", "recibido_por_nombre",
        "observaciones", "receptor_persona", "actualizado_en",
    ])

    registrar_evento_servicio(
        modulo="ALMACEN", accion="ENTREGA_FISICA_CONFIRMADA",
        descripcion=f"Se confirmó la entrega física del vale {vale.folio}.",
        entidad_tipo="almacen.ValeSalidaAlmacen", entidad_id=vale.pk,
        entidad_etiqueta=vale.folio, actor=usuario,
        expediente=preparacion.requisicion.expediente,
        despues={"estado": {"codigo": vale.estado}},
        referencias={"vale_id": vale.pk, "preparacion_id": preparacion.pk,
                     "requisicion_id": preparacion.requisicion_id},
        metadatos={"cantidad": str(total_cantidad), "total_partidas": len(partidas_entregadas),
                   "numero_visita": preparacion.numero_visita},
        clave_deduplicacion=f"servicio:vale:{vale.pk}:entregado",
    )


    return ResultadoEntregaAlmacen(
        vale_id=vale.pk,
        folio=vale.folio,
        total_partidas=len(partidas_entregadas),
        total_cantidad=total_cantidad,
        total_consumibles=total_consumibles,
        total_retornables=total_retornables,
        sin_cambios=False,
    )
