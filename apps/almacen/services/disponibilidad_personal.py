from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from apps.sistema.services.auditoria_servicios import registrar_evento_servicio
from django.db.models import Q
from django.utils import timezone

from apps.almacen.models import (
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services.devoluciones import cantidad_disponible_devolucion_detalle
from apps.recursos_humanos.models import PersonaOperativa, Trabajador


JORNADA_PROLONGADA_HORAS = int(
    getattr(settings, "SERVICIOS_JORNADA_PROLONGADA_HORAS", 8)
)
AVISO_POST_LIBERACION_HORAS = int(
    getattr(settings, "SERVICIOS_AVISO_POST_LIBERACION_HORAS", 12)
)


class ErrorDisponibilidadPersonal(ValueError):
    pass


@dataclass(frozen=True)
class EstadoDisponibilidad:
    trabajador_id: int | None
    estado: str
    etiqueta: str
    bloquea: bool
    servicio: str = ""
    preparacion_id: int | None = None
    inicio_programado: datetime | None = None
    fecha_liberacion: datetime | None = None
    aviso_hasta: datetime | None = None
    persona_operativa_id: int | None = None


def inicio_programado_aware(fecha_programada, hora_programada=None):
    if not fecha_programada:
        raise ErrorDisponibilidadPersonal("Selecciona la fecha del servicio.")
    valor = datetime.combine(fecha_programada, hora_programada or time.min)
    if timezone.is_naive(valor):
        valor = timezone.make_aware(valor, timezone.get_current_timezone())
    return valor


def _referencia(participacion):
    preparacion = participacion.preparacion
    requisicion = preparacion.requisicion
    return f"{requisicion.folio} · Visita {preparacion.numero_visita}"


def _participacion_bloqueante(
    trabajador_id=None, persona_operativa_id=None,
    preparacion_excluida_id=None, bloquear=False
):
    identidad = Q()
    if persona_operativa_id:
        identidad |= Q(persona_operativa_id=persona_operativa_id)
    if trabajador_id:
        identidad |= Q(trabajador_id=trabajador_id)
    consulta = (
        ParticipacionServicioAlmacen.objects.filter(
            identidad,
            estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )
        .select_related("preparacion__requisicion")
        .order_by("inicio_programado", "pk")
    )
    if preparacion_excluida_id:
        consulta = consulta.exclude(preparacion_id=preparacion_excluida_id)
    if bloquear:
        consulta = consulta.select_for_update()
    ahora = timezone.now()
    for participacion in consulta:
        # Una cancelación previa al inicio elimina la reserva. Si la visita ya
        # comenzó, la cancelación no borra la ocupación ni sus obligaciones.
        if (
            participacion.preparacion.estado
            == PreparacionServicioAlmacen.Estado.CANCELADA
            and participacion.inicio_programado > ahora
        ):
            continue
        return participacion
    return None


def estado_disponibilidad_trabajador(trabajador, preparacion_excluida=None, ahora=None):
    persona = getattr(trabajador, "identidad_operativa", None)
    return estado_disponibilidad_persona(
        persona or trabajador,
        preparacion_excluida=preparacion_excluida,
        ahora=ahora,
    )


def estado_disponibilidad_persona(persona, preparacion_excluida=None, ahora=None):
    ahora = ahora or timezone.now()
    es_identidad = isinstance(persona, PersonaOperativa)
    trabajador_id = persona.trabajador_id if es_identidad else persona.pk
    persona_id = persona.pk if es_identidad else None
    bloqueante = _participacion_bloqueante(
        trabajador_id=trabajador_id,
        persona_operativa_id=persona_id,
        preparacion_excluida_id=getattr(
            preparacion_excluida, "pk", preparacion_excluida
        ),
    )
    if bloqueante:
        ocupado = ahora >= bloqueante.inicio_programado
        prolongada = ocupado and (
            ahora - bloqueante.inicio_programado
            >= timedelta(hours=JORNADA_PROLONGADA_HORAS)
        )
        return EstadoDisponibilidad(
            trabajador_id=trabajador_id,
            persona_operativa_id=persona_id,
            estado=(
                "JORNADA_PROLONGADA"
                if prolongada
                else ("OCUPADO" if ocupado else "PROGRAMADO")
            ),
            etiqueta=(
                "Ocupado · Jornada prolongada"
                if prolongada
                else ("Ocupado" if ocupado else "Programado")
            ),
            bloquea=True,
            servicio=_referencia(bloqueante),
            preparacion_id=bloqueante.preparacion_id,
            inicio_programado=bloqueante.inicio_programado,
        )

    ultima = (
        ParticipacionServicioAlmacen.objects.filter(
            Q(persona_operativa_id=persona_id) if persona_id else Q(trabajador_id=trabajador_id),
            estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            fecha_liberacion__isnull=False,
        )
        .select_related("preparacion__requisicion")
        .order_by("-fecha_liberacion", "-pk")
        .first()
    )
    if ultima:
        duracion = ultima.fecha_liberacion - ultima.inicio_programado
        aviso_hasta = ultima.fecha_liberacion + timedelta(
            hours=AVISO_POST_LIBERACION_HORAS
        )
        if duracion >= timedelta(hours=JORNADA_PROLONGADA_HORAS) and ahora < aviso_hasta:
            return EstadoDisponibilidad(
                trabajador_id=trabajador_id,
                persona_operativa_id=persona_id,
                estado="JORNADA_PROLONGADA",
                etiqueta="Jornada prolongada",
                bloquea=False,
                servicio=_referencia(ultima),
                preparacion_id=ultima.preparacion_id,
                inicio_programado=ultima.inicio_programado,
                fecha_liberacion=ultima.fecha_liberacion,
                aviso_hasta=aviso_hasta,
            )

    return EstadoDisponibilidad(
        trabajador_id=trabajador_id,
        persona_operativa_id=persona_id,
        estado="DISPONIBLE",
        etiqueta="Disponible",
        bloquea=False,
    )


def estados_disponibilidad(trabajadores, preparacion_excluida=None, ahora=None):
    return {
        trabajador.pk: estado_disponibilidad_trabajador(
            trabajador, preparacion_excluida=preparacion_excluida, ahora=ahora
        )
        for trabajador in trabajadores
    }


def estados_disponibilidad_personas(personas, preparacion_excluida=None, ahora=None):
    return {
        persona.pk: estado_disponibilidad_persona(
            persona, preparacion_excluida=preparacion_excluida, ahora=ahora
        )
        for persona in personas
    }


def _cancelar_asignaciones_activas(preparacion, usuario, motivo):
    ahora = timezone.now()
    return preparacion.participaciones_personal.filter(
        estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
    ).update(
        estado=ParticipacionServicioAlmacen.Estado.CANCELADA,
        fecha_cancelacion=ahora,
        motivo_cancelacion=motivo,
        actualizado_en=ahora,
    )


@transaction.atomic
def sincronizar_asignaciones_programacion(
    *, preparacion, usuario, inicio_programado, responsables, participantes
):
    """Reemplaza la reserva vigente y conserva el ciclo anterior como auditoría."""
    responsables = [getattr(item, "identidad_operativa", None) or item for item in responsables]
    participantes = [getattr(item, "identidad_operativa", None) or item for item in participantes]
    def clave(item):
        if isinstance(item, PersonaOperativa):
            return ("P", item.pk)
        identidad = getattr(item, "identidad_operativa", None)
        return ("P", identidad.pk) if identidad else ("T", item.pk)

    claves = {clave(item) for item in responsables + participantes}
    if len(claves) != len(responsables) + len(participantes):
        raise ErrorDisponibilidadPersonal(
            "Una persona no puede participar con dos roles en el mismo servicio."
        )

    # El bloqueo de las filas de trabajador serializa programaciones concurrentes.
    personas_ids = {pk for tipo, pk in claves if tipo == "P"}
    trabajadores_ids = {pk for tipo, pk in claves if tipo == "T"}
    personas_bloqueadas = list(
        PersonaOperativa.objects.select_for_update().filter(pk__in=personas_ids).order_by("pk")
    )
    trabajadores_bloqueados = list(
        Trabajador.objects.select_for_update().filter(pk__in=trabajadores_ids).order_by("pk")
    )
    if len(personas_bloqueadas) != len(personas_ids) or len(trabajadores_bloqueados) != len(trabajadores_ids):
        raise ErrorDisponibilidadPersonal("No se encontró una de las personas seleccionadas.")

    for trabajador in personas_bloqueadas + trabajadores_bloqueados:
        es_identidad = isinstance(trabajador, PersonaOperativa)
        conflicto = _participacion_bloqueante(
            trabajador_id=trabajador.trabajador_id if es_identidad else trabajador.pk,
            persona_operativa_id=trabajador.pk if es_identidad else None,
            preparacion_excluida_id=preparacion.pk,
            bloquear=True,
        )
        if conflicto:
            raise ErrorDisponibilidadPersonal(
                f"{trabajador.nombre_completo} ya está asignado a "
                f"{_referencia(conflicto)} y debe liberarse antes de otra programación."
            )

    asignaciones_actuales = list(
        preparacion.participaciones_personal.select_for_update().filter(
            estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )
    )
    ahora = timezone.now()
    if any(item.inicio_programado <= ahora for item in asignaciones_actuales):
        raise ErrorDisponibilidadPersonal(
            "El servicio ya inició; conserva su asignación y libera al personal desde Almacén."
        )

    if asignaciones_actuales:
        _cancelar_asignaciones_activas(
            preparacion, usuario, "Reserva sustituida por reprogramación."
        )

    objetos = [
        ParticipacionServicioAlmacen(
            preparacion=preparacion,
            trabajador=item.trabajador if isinstance(item, PersonaOperativa) else item,
            persona_operativa=item if isinstance(item, PersonaOperativa) else None,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=inicio_programado,
            asignada_por=usuario,
        )
        for item in responsables
    ] + [
        ParticipacionServicioAlmacen(
            preparacion=preparacion,
            trabajador=item.trabajador if isinstance(item, PersonaOperativa) else item,
            persona_operativa=item if isinstance(item, PersonaOperativa) else None,
            rol=ParticipacionServicioAlmacen.Rol.PARTICIPANTE_ADICIONAL,
            inicio_programado=inicio_programado,
            asignada_por=usuario,
        )
        for item in participantes
    ]
    ParticipacionServicioAlmacen.objects.bulk_create(objetos)


def materiales_visita_justificados(preparacion):
    vales = list(
        ValeSalidaAlmacen.objects.filter(preparacion=preparacion)
        .exclude(estado=ValeSalidaAlmacen.Estado.CANCELADO)
        .prefetch_related(
            "detalles__detalles_devolucion",
            "detalles__incidencias_devolucion",
        )
    )
    if not vales:
        return True, "Servicio sin vales de material."
    for vale in vales:
        if vale.estado != ValeSalidaAlmacen.Estado.VISITA_TERMINADA:
            return False, f"El vale {vale.folio} todavía no está conciliado al 100 %."
        if any(
            cantidad_disponible_devolucion_detalle(detalle) > 0
            for detalle in vale.detalles.all()
        ):
            return False, f"El vale {vale.folio} conserva material sin destino justificado."
    return True, "Todo el material entregado tiene un destino registrado."


@transaction.atomic
def liberar_personal_servicio(
    *, preparacion_id, trabajadores_ids, usuario, motivo=None
):
    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion")
        .get(pk=preparacion_id)
    )
    personas_ids = {
        int(str(valor)[8:]) for valor in trabajadores_ids
        if str(valor).startswith("persona:") and str(valor)[8:].isdigit()
    }
    ids = {
        int(valor) for valor in trabajadores_ids if str(valor).isdigit()
    }
    if not ids and not personas_ids:
        raise ErrorDisponibilidadPersonal("Selecciona al menos una persona que haya regresado.")

    justificado, detalle = materiales_visita_justificados(preparacion)
    if not justificado:
        raise ErrorDisponibilidadPersonal(detalle)

    participaciones = list(
        ParticipacionServicioAlmacen.objects.select_for_update()
        .filter(
            Q(trabajador_id__in=ids) | Q(persona_operativa_id__in=personas_ids),
            preparacion=preparacion,
            estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )
        .select_related("trabajador", "persona_operativa")
        .order_by("pk")
    )
    encontrados_trabajadores = {item.trabajador_id for item in participaciones if item.trabajador_id}
    encontrados_personas = {item.persona_operativa_id for item in participaciones if item.persona_operativa_id}
    faltantes = ids - encontrados_trabajadores
    faltantes_personas = personas_ids - encontrados_personas
    if faltantes or faltantes_personas:
        ya_liberados = set(
            preparacion.participaciones_personal.filter(
                trabajador_id__in=faltantes,
                estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            ).values_list("trabajador_id", flat=True)
        )
        ya_liberadas_personas = set(
            preparacion.participaciones_personal.filter(
                persona_operativa_id__in=faltantes_personas,
                estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            ).values_list("persona_operativa_id", flat=True)
        )
        if faltantes != ya_liberados or faltantes_personas != ya_liberadas_personas:
            raise ErrorDisponibilidadPersonal(
                "Una persona no pertenece a la asignación activa de esta visita."
            )

    ahora = timezone.now()
    for participacion in participaciones:
        if ahora < participacion.inicio_programado:
            raise ErrorDisponibilidadPersonal(
                f"{participacion.persona_participante.nombre_completo} todavía no inicia el servicio; "
                "cancela la reserva desde el flujo de programación si ya no asistirá."
            )
        participacion.estado = ParticipacionServicioAlmacen.Estado.LIBERADA
        participacion.fecha_liberacion = ahora
        participacion.liberada_por = usuario
        participacion.motivo_liberacion = (motivo or "").strip() or None
        participacion.save(
            update_fields=[
                "estado", "fecha_liberacion", "liberada_por",
                "motivo_liberacion", "actualizado_en",
            ]
        )
    if participaciones:
        permanecen = [
            persona_id or trabajador_id
            for persona_id, trabajador_id in preparacion.participaciones_personal.filter(
                estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
            ).values_list("persona_operativa_id", "trabajador_id")
        ]
        registrar_evento_servicio(
            modulo="ALMACEN", accion="PERSONAL_LIBERADO",
            descripcion=f"Se liberó personal de la visita {preparacion.numero_visita}.",
            entidad_tipo="almacen.PreparacionServicioAlmacen", entidad_id=preparacion.pk,
            entidad_etiqueta=f"Visita {preparacion.numero_visita}", actor=usuario,
            expediente=preparacion.requisicion.expediente,
            despues={"atributos": {
                "liberados_ids": sorted(item.persona_operativa_id or item.trabajador_id for item in participaciones),
                "permanecen_ids": sorted(item for item in permanecen if item is not None),
            }},
            referencias={"preparacion_id": preparacion.pk, "requisicion_id": preparacion.requisicion_id},
            metadatos={
                "liberados_ids": sorted(item.persona_operativa_id or item.trabajador_id for item in participaciones),
                "permanecen_ids": sorted(item for item in permanecen if item is not None),
                "parcial": bool(permanecen), "numero_visita": preparacion.numero_visita,
            },
        )
    return participaciones, bool(participaciones)


def serializar_estado(estado, ahora=None):
    ahora = ahora or timezone.now()
    restante = None
    if estado.aviso_hasta:
        segundos = max(0, int((estado.aviso_hasta - ahora).total_seconds()))
        restante = {"horas": segundos // 3600, "minutos": (segundos % 3600) // 60}
    return {
        "estado": estado.estado,
        "etiqueta": estado.etiqueta,
        "bloquea": estado.bloquea,
        "servicio": estado.servicio,
        "preparacion_id": estado.preparacion_id,
        "inicio_programado": estado.inicio_programado.isoformat() if estado.inicio_programado else None,
        "fecha_liberacion": estado.fecha_liberacion.isoformat() if estado.fecha_liberacion else None,
        "aviso_hasta": estado.aviso_hasta.isoformat() if estado.aviso_hasta else None,
        "restante": restante,
    }
