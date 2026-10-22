from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.almacen.models import (
    PreparacionServicioAlmacen,
    SolicitudReprogramacionAlmacen,
)
from apps.sistema.services.auditoria_servicios import registrar_evento_servicio

from .disponibilidad_personal import inicio_programado_aware
from .visitas import evaluar_reprogramacion_visita


class ErrorSolicitudReprogramacion(ValueError):
    pass


def horario_vigente_preparacion(preparacion):
    if not preparacion.fecha_programada:
        return None
    return inicio_programado_aware(
        preparacion.fecha_programada, preparacion.hora_programada
    )


@transaction.atomic
def solicitar_adelanto_servicio(
    *, preparacion_id, usuario, fecha_solicitada=None, hora_solicitada=None, motivo=""
):
    preparacion = (
        PreparacionServicioAlmacen.objects.select_for_update()
        .select_related("requisicion__expediente")
        .get(pk=preparacion_id)
    )
    vigente = horario_vigente_preparacion(preparacion)
    ahora = timezone.now()
    if vigente is None:
        raise ErrorSolicitudReprogramacion("El servicio todavía no tiene horario vigente.")
    if ahora >= vigente:
        raise ErrorSolicitudReprogramacion(
            "El horario vigente ya llegó; Almacén puede continuar con la entrega."
        )
    _, bloqueo = evaluar_reprogramacion_visita(preparacion, bloquear=True)
    if bloqueo:
        raise ErrorSolicitudReprogramacion(bloqueo)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorSolicitudReprogramacion("Indica el motivo operativo del adelanto.")

    # Se conserva el campo para compatibilidad e historial. Ya no representa
    # una espera: la solicitud puede ser atendida desde el instante servidor
    # en que fue creada.
    minimo = ahora
    solicitado = (
        inicio_programado_aware(fecha_solicitada, hora_solicitada)
        if fecha_solicitada
        else minimo
    )
    if solicitado < minimo:
        raise ErrorSolicitudReprogramacion(
            "El horario solicitado no puede ser anterior a la solicitud."
        )
    if solicitado >= vigente:
        raise ErrorSolicitudReprogramacion(
            "El horario solicitado debe adelantar la programación vigente."
        )
    clave = f"preparacion:{preparacion.pk}:horario:{vigente.isoformat()}"
    existente = SolicitudReprogramacionAlmacen.objects.filter(
        clave_programacion=clave
    ).first()
    if existente:
        return existente, False
    try:
        solicitud = SolicitudReprogramacionAlmacen.objects.create(
            preparacion=preparacion,
            clave_programacion=clave,
            horario_vigente=vigente,
            horario_solicitado=solicitado,
            horario_minimo=minimo,
            motivo=motivo,
            solicitada_por=usuario,
            creada_en=ahora,
        )
    except IntegrityError:
        solicitud = SolicitudReprogramacionAlmacen.objects.get(
            clave_programacion=clave
        )
        return solicitud, False

    registrar_evento_servicio(
        modulo="ALMACEN",
        accion="REPROGRAMACION_SOLICITADA",
        descripcion=f"Almacén solicitó adelantar la visita {preparacion.numero_visita}.",
        entidad_tipo="almacen.SolicitudReprogramacionAlmacen",
        entidad_id=solicitud.pk,
        entidad_etiqueta=f"Solicitud visita {preparacion.numero_visita}",
        actor=usuario,
        expediente=preparacion.requisicion.expediente,
        despues={"atributos": {
            "horario_vigente": vigente.isoformat(),
            "horario_solicitado": solicitado.isoformat(),
            "horario_minimo": minimo.isoformat(),
        }},
        referencias={"preparacion_id": preparacion.pk, "requisicion_id": preparacion.requisicion_id},
    )
    return solicitud, True
