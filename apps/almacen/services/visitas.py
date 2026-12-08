from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    CompraExternaServicio,
    IncidenciaDevolucionAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    ProductoAlmacen,
    ReservaMaterialAlmacen,
    SolicitudReprogramacionAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenInstalador,
)
from apps.ventas.models import ControlAnticipoCotizacion, ExpedienteServicio
from apps.sistema.services.auditoria_servicios import registrar_evento_servicio
from apps.sistema.services.auditoria_ventas import estado_expediente, registrar_evento_ventas

from .devoluciones import cantidad_disponible_devolucion_detalle
from .incidencias import cuarentenas_bloqueantes_servicio

from apps.recursos_humanos.services.instaladores_service import (
    persona_puede_ser_responsable_tecnico,
    personas_activas_para_servicio,
    personas_responsables_tecnicos_activas,
    responsables_tecnicos_servicio_activos,
    trabajadores_activos_para_servicio,
)
from apps.recursos_humanos.models import PersonaOperativa
from .disponibilidad_personal import (
    ErrorDisponibilidadPersonal,
    inicio_programado_aware,
    sincronizar_asignaciones_programacion,
)


class ErrorConclusionVisita(ValueError):
    pass


class ErrorPagoPendienteServicio(ErrorConclusionVisita):
    pass

class ErrorProgramacionVisita(ValueError):
    pass


def evaluar_reprogramacion_visita(preparacion, *, bloquear=False):
    """Devuelve los vales previos a entrega y el bloqueo operativo vigente.

    La variante sin bloqueo permite que las pantallas presenten exactamente la
    misma frontera que vuelve a validarse con ``select_for_update`` al guardar.
    """
    consulta = ValeSalidaAlmacen.objects.filter(preparacion=preparacion).exclude(
        estado=ValeSalidaAlmacen.Estado.CANCELADO
    )
    if bloquear:
        consulta = consulta.select_for_update()
    vales = list(
        consulta.prefetch_related("devoluciones", "incidencias_devolucion")
        .order_by("numero_salida", "pk")
    )

    if any(
        vale.devoluciones.exists()
        or vale.incidencias_devolucion.exists()
        or hasattr(vale, "conclusion_visita")
        for vale in vales
    ):
        return vales, (
            "La visita ya tiene consumos, devoluciones o incidencias registrados; "
            "la conciliación operativa ya inició y no puede reprogramarse por esta vía."
        )

    reservas = ReservaMaterialAlmacen.objects.filter(
        detalle_preparacion__preparacion=preparacion,
        estado=ReservaMaterialAlmacen.Estado.CONSUMIDA,
    )
    if bloquear:
        reservas = reservas.select_for_update()
    entrega_confirmada = (
        preparacion.estado == PreparacionServicioAlmacen.Estado.ENTREGADA
        or any(
            vale.estado in {
                ValeSalidaAlmacen.Estado.ENTREGADO,
                ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
            }
            or vale.fecha_entrega is not None
            for vale in vales
        )
        or reservas.exists()
    )
    if entrega_confirmada:
        return vales, (
            "Los materiales de la visita ya fueron entregados físicamente; "
            "la fecha y el personal deben conservarse para no romper la trazabilidad."
        )

    estados_previos_entrega = {
        ValeSalidaAlmacen.Estado.BORRADOR,
        ValeSalidaAlmacen.Estado.IMPRESO,
    }
    if any(vale.estado not in estados_previos_entrega for vale in vales):
        return vales, (
            "El vale de la visita tiene un estado que no permite reprogramarla con seguridad."
        )
    return vales, None


def _vales_reprogramables(preparacion):
    """Bloquea y valida la frontera logística previa a una reprogramación.

    Generar o imprimir un vale todavía no representa una salida física. En
    cambio, una entrega, una reserva consumida o una captura de regreso sí
    constituyen hechos operativos que una reprogramación convencional no debe
    reinterpretar.
    """
    vales, motivo = evaluar_reprogramacion_visita(preparacion, bloquear=True)
    if motivo:
        raise ErrorProgramacionVisita(motivo)
    return vales


def _sincronizar_instaladores_vales_previos_entrega(vales, responsables):
    """Mantiene consistente el vale aún no entregado con la asignación vigente."""
    responsables = list(responsables)
    for vale in vales:
        vale.instaladores.all().delete()
        ValeSalidaAlmacenInstalador.objects.bulk_create(
            [
                ValeSalidaAlmacenInstalador(
                    vale=vale,
                    trabajador=(
                        trabajador.trabajador
                        if isinstance(trabajador, PersonaOperativa) else trabajador
                    ),
                    persona_operativa=(
                        trabajador if isinstance(trabajador, PersonaOperativa) else
                        getattr(trabajador, "identidad_operativa", None)
                    ),
                    nombre_snapshot=trabajador.nombre_completo,
                    puesto_snapshot=getattr(trabajador.puesto, "nombre", "") or "",
                )
                for trabajador in responsables
            ]
        )


def _resolver_seleccion_operativa(valores, *, responsables):
    """Admite tokens canónicos `persona:<pk>` y IDs laborales históricos."""
    personas_ids = set()
    trabajadores_ids = set()
    for valor in valores or []:
        texto = str(valor)
        if texto.startswith("persona:") and texto[8:].isdigit():
            personas_ids.add(int(texto[8:]))
        elif texto.isdigit():
            trabajadores_ids.add(int(texto))
        else:
            raise ErrorProgramacionVisita("La selección de personal no es válida.")
    personas = list(PersonaOperativa.objects.filter(pk__in=personas_ids))
    trabajadores = list(
        (responsables_tecnicos_servicio_activos() if responsables else trabajadores_activos_para_servicio())
        .filter(pk__in=trabajadores_ids)
    )
    if len(personas) != len(personas_ids) or len(trabajadores) != len(trabajadores_ids):
        raise ErrorProgramacionVisita(
            "Una de las personas seleccionadas no es un técnico activo o no está disponible."
            if responsables else
            "Una de las personas seleccionadas no está disponible."
        )
    if responsables and any(not persona_puede_ser_responsable_tecnico(item) for item in personas):
        raise ErrorProgramacionVisita(
            "Uno de los responsables seleccionados no tiene un rol técnico autorizado."
        )
    vigentes = {item.pk for item in personas_activas_para_servicio()}
    if any(item.pk not in vigentes for item in personas):
        raise ErrorProgramacionVisita("Una de las personas seleccionadas no está vigente.")
    return personas + trabajadores


@transaction.atomic
def programar_visita_servicio(
    preparacion_id,
    usuario,
    fecha_programada,
    hora_programada=None,
    instaladores_ids=None,
    observaciones=None,
    participantes_adicionales_ids=None,
    iniciar_ahora=False,
):
    preparacion = (
        PreparacionServicioAlmacen.objects
        .select_for_update()
        .select_related(
            "requisicion__expediente",
        )
        .prefetch_related(
            "instaladores_programados",
            "participantes_adicionales",
            "instaladores_operativos",
            "participantes_operativos",
        )
        .get(pk=preparacion_id)
    )

    expediente = preparacion.requisicion.expediente
    fecha_anterior = preparacion.fecha_programada
    hora_anterior = preparacion.hora_programada
    responsables_anteriores = set(preparacion.instaladores_programados.values_list("pk", flat=True))
    participantes_anteriores = set(preparacion.participantes_adicionales.values_list("pk", flat=True))

    if expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        raise ErrorProgramacionVisita(
            "El servicio ya está cerrado."
        )

    vales_previos_entrega = _vales_reprogramables(preparacion)

    ahora_operacion = timezone.now()
    if iniciar_ahora:
        horario_inicio_inmediato = timezone.localtime(ahora_operacion)
        fecha_programada = horario_inicio_inmediato.date()
        hora_programada = horario_inicio_inmediato.time()

    if not fecha_programada:
        raise ErrorProgramacionVisita(
            "Selecciona la fecha del servicio."
        )

    if fecha_programada < timezone.localdate():
        raise ErrorProgramacionVisita(
            "La visita no puede programarse en una fecha anterior a hoy."
        )

    solicitud_pendiente = (
        SolicitudReprogramacionAlmacen.objects.select_for_update()
        .filter(
            preparacion=preparacion,
            estado=SolicitudReprogramacionAlmacen.Estado.PENDIENTE,
        )
        .order_by("-creada_en", "-pk")
        .first()
    )
    if iniciar_ahora and not solicitud_pendiente:
        raise ErrorProgramacionVisita(
            "Iniciar ahora solo está disponible para una solicitud pendiente de Almacén."
        )
    horario_nuevo = inicio_programado_aware(fecha_programada, hora_programada)
    if solicitud_pendiente:
        # `horario_minimo` se conserva en solicitudes creadas con la regla
        # anterior, pero no debe prolongar la espera. La única frontera vigente
        # es el instante servidor en que Dirección confirma.
        limite = ahora_operacion
        if horario_nuevo < limite:
            raise ErrorProgramacionVisita(
                "La reprogramación solicitada por Almacén no puede quedar en el pasado."
            )

    if not (instaladores_ids or []):
        raise ErrorProgramacionVisita(
            "Selecciona al menos un instalador."
        )

    instaladores_validos = _resolver_seleccion_operativa(
        instaladores_ids, responsables=True
    )
    participantes_validos = _resolver_seleccion_operativa(
        participantes_adicionales_ids, responsables=False
    )
    def clave(item):
        persona = item if isinstance(item, PersonaOperativa) else getattr(item, "identidad_operativa", None)
        return ("persona", persona.pk) if persona else ("trabajador", item.pk)
    responsables_claves = {clave(item) for item in instaladores_validos}
    participantes_claves = {clave(item) for item in participantes_validos}
    if responsables_claves & participantes_claves:
        raise ErrorProgramacionVisita(
            "Una persona no puede ser responsable técnico y participante adicional al mismo tiempo."
        )

    try:
        sincronizar_asignaciones_programacion(
            preparacion=preparacion,
            usuario=usuario,
            inicio_programado=inicio_programado_aware(
                fecha_programada, hora_programada
            ),
            responsables=instaladores_validos,
            participantes=participantes_validos,
        )
    except ErrorDisponibilidadPersonal as exc:
        raise ErrorProgramacionVisita(str(exc)) from exc

    preparacion.fecha_programada = fecha_programada
    preparacion.hora_programada = hora_programada
    preparacion.observaciones_programacion = (
        (observaciones or "").strip() or None
    )
    preparacion.programada_por = usuario
    preparacion.fecha_programacion = timezone.now()

    preparacion.save(
        update_fields=[
            "fecha_programada",
            "hora_programada",
            "observaciones_programacion",
            "programada_por",
            "fecha_programacion",
            "actualizado_en",
        ]
    )

    preparacion.instaladores_programados.set(
        [item.trabajador if isinstance(item, PersonaOperativa) else item for item in instaladores_validos if not isinstance(item, PersonaOperativa) or item.trabajador_id]
    )
    preparacion.participantes_adicionales.set(
        [item.trabajador if isinstance(item, PersonaOperativa) else item for item in participantes_validos if not isinstance(item, PersonaOperativa) or item.trabajador_id]
    )
    preparacion.instaladores_operativos.set(
        [item if isinstance(item, PersonaOperativa) else getattr(item, "identidad_operativa", None) for item in instaladores_validos if isinstance(item, PersonaOperativa) or getattr(item, "identidad_operativa", None)]
    )
    preparacion.participantes_operativos.set(
        [item if isinstance(item, PersonaOperativa) else getattr(item, "identidad_operativa", None) for item in participantes_validos if isinstance(item, PersonaOperativa) or getattr(item, "identidad_operativa", None)]
    )
    _sincronizar_instaladores_vales_previos_entrega(
        vales_previos_entrega,
        instaladores_validos,
    )

    reprogramacion = bool(fecha_anterior)
    registrar_evento_servicio(
        modulo="DIRECCION",
        accion="VISITA_REPROGRAMADA" if reprogramacion else "VISITA_PROGRAMADA",
        descripcion=("Se reprogramó" if reprogramacion else "Se programó") +
                    f" la visita {preparacion.numero_visita}.",
        entidad_tipo="almacen.PreparacionServicioAlmacen", entidad_id=preparacion.pk,
        entidad_etiqueta=f"Visita {preparacion.numero_visita}", actor=usuario,
        expediente=expediente,
        antes={"atributos": {
            "fecha": fecha_anterior.isoformat() if fecha_anterior else None,
            "hora": hora_anterior.isoformat() if hora_anterior else None,
            "responsables_ids": sorted(responsables_anteriores),
            "participantes_ids": sorted(participantes_anteriores),
        }},
        despues={"atributos": {
            "fecha": fecha_programada.isoformat(),
            "hora": hora_programada.isoformat() if hora_programada else None,
            "responsables_ids": sorted(item.pk for item in instaladores_validos),
            "participantes_ids": sorted(item.pk for item in participantes_validos),
        }},
        referencias={"requisicion_id": preparacion.requisicion_id, "preparacion_id": preparacion.pk},
        metadatos={
            "fecha_anterior": fecha_anterior.isoformat() if fecha_anterior else None,
            "fecha_nueva": fecha_programada.isoformat(),
            "hora_anterior": hora_anterior.isoformat() if hora_anterior else None,
            "hora_nueva": hora_programada.isoformat() if hora_programada else None,
            "responsables_ids": sorted(item.pk for item in instaladores_validos),
            "participantes_ids": sorted(item.pk for item in participantes_validos),
            "numero_visita": preparacion.numero_visita,
        },
    )

    if solicitud_pendiente:
        solicitud_pendiente.estado = SolicitudReprogramacionAlmacen.Estado.ATENDIDA
        solicitud_pendiente.atendida_por = usuario
        solicitud_pendiente.atendida_en = timezone.now()
        solicitud_pendiente.horario_aplicado = horario_nuevo
        solicitud_pendiente.save(update_fields=[
            "estado", "atendida_por", "atendida_en", "horario_aplicado"
        ])
        preparacion.solicitud_reprogramacion_atendida = solicitud_pendiente

    return preparacion


@transaction.atomic
def crear_preparacion_siguiente_visita(requisicion_id, usuario, partidas, observaciones=None):
    """Crea otra visita dentro de la misma requisición y expediente."""
    from apps.ventas.models import RequisicionMaterialVenta

    requisicion = RequisicionMaterialVenta.objects.select_for_update().select_related(
        "expediente"
    ).get(pk=requisicion_id, activo=True)
    if requisicion.expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        raise ErrorConclusionVisita("El servicio ya está cerrado.")

    preparaciones = list(
        PreparacionServicioAlmacen.objects.select_for_update()
        .filter(requisicion=requisicion)
        .prefetch_related("vales_salida__conclusion_visita")
        .order_by("numero_visita", "pk")
    )
    if not preparaciones:
        raise ErrorConclusionVisita("La requisición todavía no tiene una primera visita.")
    ultima = preparaciones[-1]
    conclusion = (
        ConclusionVisitaAlmacen.objects.filter(vale__preparacion=ultima)
        .order_by("-pk")
        .first()
    )
    if not conclusion or conclusion.resultado != ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
        raise ErrorConclusionVisita(
            "La visita anterior debe estar concluida como 'Requiere otra visita'."
        )

    partidas_limpias = []
    for partida in partidas:
        try:
            producto_id = int(partida.get("producto_id"))
            cantidad = Decimal(str(partida.get("cantidad", "0")))
        except (TypeError, ValueError, ArithmeticError):
            raise ErrorConclusionVisita("Revisa el producto y la cantidad solicitada.")
        if cantidad <= Decimal("0.00"):
            raise ErrorConclusionVisita("Todas las cantidades deben ser mayores a cero.")
        partidas_limpias.append(
            (producto_id, cantidad, (partida.get("observaciones") or "").strip())
        )
    if not partidas_limpias:
        raise ErrorConclusionVisita("Agrega al menos un material o herramienta.")

    productos = {
        producto.pk: producto
        for producto in ProductoAlmacen.objects.filter(
            pk__in={item[0] for item in partidas_limpias}, activo=True
        )
    }
    if len(productos) != len({item[0] for item in partidas_limpias}):
        raise ErrorConclusionVisita("Uno de los productos no existe o está inactivo.")
    if any(
        producto.tipo_control == ProductoAlmacen.TipoControl.SIN_CLASIFICAR
        for producto in productos.values()
    ):
        raise ErrorConclusionVisita("Todos los productos deben estar clasificados.")

    siguiente_numero = (
        PreparacionServicioAlmacen.objects.filter(requisicion=requisicion).aggregate(
            numero=Max("numero_visita")
        )["numero"]
        or 0
    ) + 1
    preparacion = PreparacionServicioAlmacen.objects.create(
        requisicion=requisicion,
        numero_visita=siguiente_numero,
        estado=PreparacionServicioAlmacen.Estado.PENDIENTE,
        observaciones=(observaciones or "").strip() or None,
    )
    for producto_id, cantidad, nota in partidas_limpias:
        producto = productos[producto_id]
        origen = (
            PreparacionServicioDetalle.Origen.HERRAMIENTA
            if producto.tipo_control == ProductoAlmacen.TipoControl.RETORNABLE
            else PreparacionServicioDetalle.Origen.EXTRA
        )
        PreparacionServicioDetalle.objects.create(
            preparacion=preparacion,
            producto=producto,
            origen=origen,
            cantidad_cotizada=Decimal("0.00"),
            cantidad_objetivo=cantidad,
            estado=PreparacionServicioDetalle.Estado.PENDIENTE,
            observaciones=nota or None,
            agregado_por=usuario,
        )
    registrar_evento_servicio(
        modulo="PROYECTOS", accion="VISITA_SUCESIVA_CREADA",
        descripcion=f"Se creó la visita sucesiva {preparacion.numero_visita}.",
        entidad_tipo="almacen.PreparacionServicioAlmacen", entidad_id=preparacion.pk,
        entidad_etiqueta=f"Visita {preparacion.numero_visita}", actor=usuario,
        expediente=requisicion.expediente,
        despues={"estado": {"codigo": preparacion.estado}},
        referencias={"requisicion_id": requisicion.pk, "preparacion_id": preparacion.pk,
                     "visita_anterior_id": ultima.pk},
        metadatos={"numero_visita": preparacion.numero_visita, "total_partidas": len(partidas_limpias)},
        clave_deduplicacion=f"servicio:visita-sucesiva:{preparacion.pk}",
    )
    return preparacion


def visita_logisticamente_terminada(vale):
    """Valida saldos pendientes convencionales y físicos longitudinales."""
    from .longitudinal_operativo import metraje_pendiente_devolucion_longitudinal

    detalles = list(vale.detalles.all())
    longitudinales = list(vale.detalles_longitudinales.all())
    return (
        bool(detalles or longitudinales)
        and all(
            cantidad_disponible_devolucion_detalle(detalle) <= Decimal("0.00")
            for detalle in detalles
        )
        and all(
            metraje_pendiente_devolucion_longitudinal(detalle) <= Decimal("0.000")
            for detalle in longitudinales
        )
    )


@transaction.atomic
def registrar_conclusion_visita(vale_id, usuario, resultado, resumen, pendientes, evidencia):
    vale = ValeSalidaAlmacen.objects.select_for_update().select_related(
        "preparacion__requisicion__expediente"
    ).get(pk=vale_id)
    if hasattr(vale, "conclusion_visita"):
        return vale.conclusion_visita
    vales_visita = list(
        ValeSalidaAlmacen.objects.select_for_update()
        .filter(preparacion=vale.preparacion)
        .prefetch_related("detalles")
        .order_by("numero_salida", "pk")
    )
    if any(
        item.estado not in {
            ValeSalidaAlmacen.Estado.ENTREGADO,
            ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        }
        for item in vales_visita
    ):
        raise ErrorConclusionVisita(
            "Todos los vales de la visita deben estar entregados antes de concluirla."
        )
    if any(not visita_logisticamente_terminada(item) for item in vales_visita):
        raise ErrorConclusionVisita("Primero deben resolverse todas las partidas de la visita.")
    if CompraExternaServicio.objects.filter(
        preparacion=vale.preparacion,
        estado=CompraExternaServicio.Estado.PENDIENTE_CONCILIACION,
    ).exists():
        raise ErrorConclusionVisita(
            "La visita tiene compras externas pendientes de conciliación."
        )
    resumen = (resumen or "").strip()
    pendientes = (pendientes or "").strip()
    if not resumen:
        resumen = "Definición operativa registrada por Proyectos."
    if resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
        if not pendientes:
            raise ErrorConclusionVisita("Describe qué queda pendiente para la siguiente visita.")
    elif resultado == ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
        pass
    else:
        raise ErrorConclusionVisita("Selecciona un resultado válido para la visita.")
    if evidencia and (
        evidencia.size > 15 * 1024 * 1024
        or evidencia.content_type not in {"image/jpeg", "image/png", "image/webp", "application/pdf"}
    ):
        raise ErrorConclusionVisita("La evidencia debe ser JPG, PNG, WEBP o PDF, máximo 15 MB.")
    conclusion = ConclusionVisitaAlmacen.objects.create(
        vale=vale,
        resultado=resultado,
        resumen_trabajo=resumen,
        pendientes=pendientes or None,
        evidencia_final=evidencia,
        registrada_por=usuario,
    )
    registrar_evento_servicio(
        modulo="PROYECTOS", accion="VISITA_CONCLUIDA",
        descripcion=f"Se registró la conclusión de la visita {vale.preparacion.numero_visita}.",
        entidad_tipo="almacen.ConclusionVisitaAlmacen", entidad_id=conclusion.pk,
        entidad_etiqueta=vale.folio, actor=usuario,
        expediente=vale.preparacion.requisicion.expediente,
        despues={"estado": {"codigo": conclusion.resultado}},
        referencias={"vale_id": vale.pk, "preparacion_id": vale.preparacion_id,
                     "requisicion_id": vale.preparacion.requisicion_id, "conclusion_id": conclusion.pk},
        metadatos={"decision": conclusion.resultado, "numero_visita": vale.preparacion.numero_visita},
        clave_deduplicacion=f"servicio:conclusion:{conclusion.pk}",
    )
    return conclusion


@transaction.atomic
def cerrar_servicio_desde_visita(vale_id, usuario):
    vale = ValeSalidaAlmacen.objects.select_for_update().select_related(
        "preparacion__requisicion__expediente",
        "preparacion__requisicion__cotizacion",
        "conclusion_visita",
    ).get(pk=vale_id)
    conclusion = getattr(vale, "conclusion_visita", None)
    if not conclusion or conclusion.resultado != ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
        raise ErrorConclusionVisita("La visita debe estar marcada como trabajo concluido.")
    expediente = ExpedienteServicio.objects.select_for_update().get(
        pk=vale.preparacion.requisicion.expediente_id
    )
    vales = ValeSalidaAlmacen.objects.filter(
        preparacion__requisicion__expediente=expediente
    ).prefetch_related("detalles")
    if any(not visita_logisticamente_terminada(item) for item in vales):
        raise ErrorConclusionVisita("El servicio todavía tiene visitas con materiales pendientes.")
    preparaciones = list(
        PreparacionServicioAlmacen.objects.filter(
            requisicion__expediente=expediente,
        ).prefetch_related("vales_salida__conclusion_visita")
    )
    if any(
        not any(hasattr(item, "conclusion_visita") for item in preparacion.vales_salida.all())
        for preparacion in preparaciones
    ):
        raise ErrorConclusionVisita("Todas las visitas deben tener una conclusión registrada.")
    if cuarentenas_bloqueantes_servicio(expediente).exists():
        raise ErrorConclusionVisita("Existen herramientas en cuarentena pendientes de resolver.")
    if IncidenciaDevolucionAlmacen.objects.filter(
        vale__preparacion__requisicion__expediente=expediente,
        estado=IncidenciaDevolucionAlmacen.Estado.ABIERTA,
    ).exists():
        raise ErrorConclusionVisita("Existen incidencias abiertas asociadas al servicio.")

    cotizacion = vale.preparacion.requisicion.cotizacion
    control_pago = ControlAnticipoCotizacion.objects.filter(
        cotizacion=cotizacion
    ).first()
    saldo_pendiente = (
        control_pago.saldo_total_pendiente
        if control_pago
        else (cotizacion.total or Decimal("0.00"))
    )
    if saldo_pendiente > Decimal("0.00"):
        raise ErrorPagoPendienteServicio(
            "No es posible cerrar el servicio porque la cotización tiene saldo "
            "pendiente. Falta conciliar la liquidación correspondiente a Ventas; "
            "verifica que Ventas haya confirmado el pago total."
        )

    estado_anterior = estado_expediente(expediente)
    expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
    expediente.save(update_fields=["estado", "actualizado_en"])
    registrar_evento_servicio(
        modulo="PROYECTOS", accion="SERVICIO_CERRADO",
        descripcion=f"Se cerró el servicio del expediente {expediente.folio}.",
        entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
        entidad_etiqueta=expediente.folio, actor=usuario, expediente=expediente,
        antes={"estado": estado_anterior}, despues={"estado": estado_expediente(expediente)},
        referencias={"vale_id": vale.pk, "preparacion_id": vale.preparacion_id,
                     "requisicion_id": vale.preparacion.requisicion_id},
        clave_deduplicacion=f"servicio:cierre:{expediente.pk}",
    )
    registrar_evento_ventas(
        accion="EXPEDIENTE_ESTADO_CAMBIADO",
        descripcion="El expediente cambió a cerrado al concluir el servicio.",
        actor=usuario, expediente=expediente,
        entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
        entidad_etiqueta=expediente.folio,
        antes={"estado": estado_anterior}, despues={"estado": estado_expediente(expediente)},
        referencias={"requisicion_id": vale.preparacion.requisicion_id},
        metadatos={"causa": "SERVICIO_CERRADO"},
        clave_deduplicacion=f"ventas:expediente:{expediente.pk}:cerrado",
    )
    return expediente
