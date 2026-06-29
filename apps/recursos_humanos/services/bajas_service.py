from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.recursos_humanos.models import (
    BajaTrabajador,
    ResguardoTrabajador,
    Trabajador,
)


def obtener_resguardos_pendientes_devolucion(trabajador):
    """
    Devuelve resguardos que impiden confirmar la baja.
    """

    return ResguardoTrabajador.objects.filter(
        trabajador=trabajador,
        activo=True
    ).exclude(
        estado__in=[
            ResguardoTrabajador.EstadoResguardo.DEVUELTO,
            ResguardoTrabajador.EstadoResguardo.CANCELADO,
        ]
    )


def trabajador_tiene_resguardos_pendientes(trabajador):
    return obtener_resguardos_pendientes_devolucion(trabajador).exists()


@transaction.atomic
def confirmar_baja_trabajador(baja, usuario_confirma):
    """
    Confirma una baja laboral.

    Reglas:
    - No permite confirmar si hay resguardos activos.
    - Cambia trabajador a BAJA.
    - Desactiva trabajador.
    - Desactiva usuario vinculado.
    - Conserva historial.
    """

    if baja.estado != BajaTrabajador.EstadoBaja.REGISTRADA:
        raise ValidationError('Solo se pueden confirmar bajas en estado REGISTRADA.')

    if trabajador_tiene_resguardos_pendientes(baja.trabajador):
        raise ValidationError(
            'No se puede confirmar la baja porque el trabajador tiene resguardos activos pendientes de devolución.'
        )

    trabajador = baja.trabajador

    baja.estado = BajaTrabajador.EstadoBaja.CONFIRMADA
    baja.confirmado_por = usuario_confirma
    baja.fecha_confirmacion = timezone.now()
    baja.save(update_fields=[
        'estado',
        'confirmado_por',
        'fecha_confirmacion',
        'actualizado_en',
    ])

    trabajador.estado_laboral = Trabajador.EstadoLaboral.BAJA
    trabajador.fecha_baja = baja.fecha_baja
    trabajador.activo = False
    trabajador.save(update_fields=[
        'estado_laboral',
        'fecha_baja',
        'activo',
        'actualizado_en',
    ])

    if trabajador.usuario:
        trabajador.usuario.is_active = False
        trabajador.usuario.save(update_fields=['is_active'])

    return baja


@transaction.atomic
def cancelar_baja_trabajador(baja, usuario_cancela):
    """
    Cancela una baja únicamente si todavía no fue confirmada.
    """

    if baja.estado != BajaTrabajador.EstadoBaja.REGISTRADA:
        raise ValidationError('Solo se pueden cancelar bajas en estado REGISTRADA.')

    baja.estado = BajaTrabajador.EstadoBaja.CANCELADA
    baja.cancelado_por = usuario_cancela
    baja.fecha_cancelacion = timezone.now()
    baja.activo = False
    baja.save(update_fields=[
        'estado',
        'cancelado_por',
        'fecha_cancelacion',
        'activo',
        'actualizado_en',
    ])

    return baja