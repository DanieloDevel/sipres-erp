from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.recursos_humanos.models import IntencionRenuncia, Trabajador


ESTADOS_ABIERTOS = {
    IntencionRenuncia.EstadoIntencion.PENDIENTE,
    IntencionRenuncia.EstadoIntencion.CONTACTADO,
    IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
}


@transaction.atomic
def obtener_o_crear_intencion_abierta(*, trabajador, usuario):
    """Obtiene la única intención abierta del trabajador o crea una nueva."""
    trabajador_bloqueado = Trabajador.objects.select_for_update().get(pk=trabajador.pk)
    intencion = IntencionRenuncia.objects.filter(
        trabajador=trabajador_bloqueado,
        activo=True,
        estado__in=ESTADOS_ABIERTOS,
    ).order_by('-fecha_ingreso', '-id').first()
    if intencion:
        return intencion, False

    return (
        IntencionRenuncia.objects.create(
            trabajador=trabajador_bloqueado,
            usuario=usuario,
            estado=IntencionRenuncia.EstadoIntencion.PENDIENTE,
        ),
        True,
    )


@transaction.atomic
def registrar_seguimiento_intencion(*, intencion, estado, observaciones, usuario):
    intencion = IntencionRenuncia.objects.select_for_update().get(pk=intencion.pk)
    if intencion.estado not in ESTADOS_ABIERTOS:
        raise ValidationError('Esta intención ya tiene un resultado definitivo.')
    if estado not in {
        IntencionRenuncia.EstadoIntencion.CONTACTADO,
        IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
        IntencionRenuncia.EstadoIntencion.DESCARTADO,
    }:
        raise ValidationError('El resultado de seguimiento no es válido.')

    observaciones = (observaciones or '').strip()
    if estado == IntencionRenuncia.EstadoIntencion.DESCARTADO and not observaciones:
        raise ValidationError('Indica el motivo por el que se descarta la intención.')

    intencion.estado = estado
    intencion.observaciones_rh = observaciones
    intencion.atendido_por = usuario
    intencion.fecha_atencion = timezone.now()
    intencion.save(update_fields=[
        'estado',
        'observaciones_rh',
        'atendido_por',
        'fecha_atencion',
        'actualizado_en',
    ])
    if estado == IntencionRenuncia.EstadoIntencion.DESCARTADO:
        intencion.renuncias_voluntarias.filter(
            estado__in=['BORRADOR', 'GENERADA'],
            activo=True,
        ).update(estado='CANCELADA', actualizado_en=timezone.now())
    return intencion
