from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.recursos_humanos.models import IncapacidadTrabajador


def incapacidades_pendientes_reincorporacion(fecha=None):
    fecha = fecha or timezone.localdate()
    return IncapacidadTrabajador.objects.filter(
        estado=IncapacidadTrabajador.Estado.REGISTRADA,
        estado_reincorporacion=(
            IncapacidadTrabajador.EstadoReincorporacion.PENDIENTE
        ),
        fecha_fin__lt=fecha,
        trabajador__activo=True,
    )


@transaction.atomic
def confirmar_reincorporacion_incapacidad(
    *, incapacidad, resultado, fecha_reincorporacion, observaciones, usuario
):
    incapacidad = (
        IncapacidadTrabajador.objects.select_for_update()
        .select_related('trabajador')
        .get(pk=incapacidad.pk)
    )
    if incapacidad.estado != IncapacidadTrabajador.Estado.REGISTRADA:
        raise ValidationError('No se puede confirmar una incapacidad cancelada.')
    if incapacidad.fecha_fin >= timezone.localdate():
        raise ValidationError('La incapacidad todavía no ha concluido.')
    if resultado not in {
        IncapacidadTrabajador.EstadoReincorporacion.REINCORPORADO,
        IncapacidadTrabajador.EstadoReincorporacion.NO_REINCORPORADO,
    }:
        raise ValidationError('El resultado de reincorporación no es válido.')
    if fecha_reincorporacion <= incapacidad.fecha_fin:
        raise ValidationError(
            'La fecha verificada debe ser posterior al término de la incapacidad.'
        )
    if fecha_reincorporacion > timezone.localdate():
        raise ValidationError('La fecha verificada no puede ser futura.')
    if (
        resultado == IncapacidadTrabajador.EstadoReincorporacion.NO_REINCORPORADO
        and not (observaciones or '').strip()
    ):
        raise ValidationError(
            'Indica el seguimiento requerido porque el trabajador no se reincorporó.'
        )

    incapacidad.estado_reincorporacion = resultado
    incapacidad.fecha_reincorporacion = fecha_reincorporacion
    incapacidad.observaciones_reincorporacion = (observaciones or '').strip()
    incapacidad.reincorporacion_confirmada_por = usuario
    incapacidad.fecha_confirmacion_reincorporacion = timezone.now()
    incapacidad.save(update_fields=[
        'estado_reincorporacion',
        'fecha_reincorporacion',
        'observaciones_reincorporacion',
        'reincorporacion_confirmada_por',
        'fecha_confirmacion_reincorporacion',
        'actualizado_en',
    ])
    return incapacidad
