from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth import get_user_model
from django.db.models import Q
from apps.sistema.models import PerfilUsuarioSistema, PermisoUsuarioModulo
from .cuentas_trabajador_service import _roles_administrativos, _filtro_facultades_administrativas
from django.db import transaction
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from django.utils import timezone

from apps.recursos_humanos.models import (
    BajaTrabajador,
    IntencionRenuncia,
    ParticipanteResguardoColectivo,
    RenunciaVoluntaria,
    ResguardoColectivo,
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
            ResguardoTrabajador.EstadoResguardo.CERRADO,
        ]
    )


def trabajador_tiene_resguardos_pendientes(trabajador):
    return (
        obtener_resguardos_pendientes_devolucion(trabajador).exists()
        or obtener_participaciones_colectivas_pendientes(trabajador).exists()
    )


def obtener_participaciones_colectivas_pendientes(trabajador):
    """Participaciones activas que deben cerrarse antes de una baja laboral."""
    return ParticipanteResguardoColectivo.objects.filter(
        trabajador=trabajador,
        estado__in=[
            ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE,
            ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO,
        ],
        resguardo__activo=True,
        resguardo__estado=ResguardoColectivo.EstadoResguardo.ACTIVO,
    )


def _exigir_autoridad_para_baja(trabajador, actor):
    """La baja laboral no debe eludir la protección de cuentas administrativas."""
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("Cuenta no autorizada.")
    perfiles = list(PerfilUsuarioSistema.objects.select_for_update().filter(
        Q(trabajador_id=trabajador.pk) | Q(usuario_id=trabajador.usuario_id)
    ))
    ids = {perfil.usuario_id for perfil in perfiles}
    if trabajador.usuario_id:
        ids.add(trabajador.usuario_id)
    if actor.pk in ids:
        raise PermissionDenied("No se permite confirmar la baja de la propia cuenta.")
    if actor.is_superuser or not ids:
        return
    usuarios = get_user_model().objects.select_for_update().filter(pk__in=ids)
    protegido = any(u.is_superuser or u.is_staff or u.groups.exists() or u.user_permissions.exists() for u in usuarios)
    for perfil in perfiles:
        roles = [perfil.rol_id, *perfil.roles_adicionales.values_list("pk", flat=True)]
        protegido |= _roles_administrativos(roles) or PermisoUsuarioModulo.objects.filter(
            _filtro_facultades_administrativas(), perfil=perfil, modulo__clave="SISTEMA"
        ).exists()
    if protegido:
        raise PermissionDenied("La baja de una cuenta administrativa requiere un superusuario autorizado.")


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

    if baja.fecha_baja > timezone.localdate():
        raise ValidationError(
            'La baja está programada para una fecha futura y todavía no puede confirmarse.'
        )

    if not baja.documento_baja:
        raise ValidationError(
            'Se requiere el documento formal de baja antes de confirmar el proceso.'
        )

    if baja.trabajador.fecha_ingreso and baja.fecha_baja < baja.trabajador.fecha_ingreso:
        raise ValidationError(
            'La fecha de baja no puede ser anterior a la fecha de ingreso.'
        )

    if baja.renuncia_origen_id and baja.fecha_baja < baja.renuncia_origen.fecha_renuncia:
        raise ValidationError(
            'La fecha de baja no puede ser anterior a la fecha de renuncia.'
        )

    if trabajador_tiene_resguardos_pendientes(baja.trabajador):
        raise ValidationError(
            'No se puede confirmar la baja porque el trabajador tiene '
            'resguardos individuales o colectivos pendientes de resolver.'
        )

    trabajador = Trabajador.objects.select_for_update().get(pk=baja.trabajador_id)
    _exigir_autoridad_para_baja(trabajador, usuario_confirma)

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
        from apps.sistema.services.auditoria_administrativa import snapshot_usuario
        estado_anterior = snapshot_usuario(trabajador.usuario)
        trabajador.usuario.is_active = False
        trabajador.usuario.save(update_fields=['is_active'])
        from apps.sistema.models import EventoOperativo
        from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
        estado_posterior = snapshot_usuario(trabajador.usuario)
        registrar_evento_operativo(
            modulo='SISTEMA', accion='USUARIO_DESACTIVADO',
            resultado=EventoOperativo.Resultado.EXITOSO,
            descripcion=f'Se desactivó la cuenta {trabajador.usuario.username} por baja laboral.',
            entidad_tipo='auth.User', entidad_id=trabajador.usuario_id,
            entidad_etiqueta=trabajador.usuario.username, actor=usuario_confirma,
            antes={'estado': estado_anterior}, despues={'estado': estado_posterior},
            referencias={
                'usuario_id': trabajador.usuario_id,
                'rol_id': estado_posterior['rol_id'],
            }, metadatos={'campos_modificados': ['is_active']}, origen='WEB',
        )

    registrar_evento_rrhh(
        accion="BAJA_LABORAL_CONFIRMADA",
        descripcion="Se confirmó la baja laboral de un trabajador.",
        entidad_tipo="BajaTrabajador", entidad_id=baja.pk,
        entidad_etiqueta=f"Baja laboral {baja.pk}", actor=usuario_confirma,
        antes={"estado": BajaTrabajador.EstadoBaja.REGISTRADA},
        despues={"estado": baja.estado},
        referencias={"trabajador_id": trabajador.pk, "documento_id": baja.pk,
                     "usuario_id": trabajador.usuario_id},
        metadatos={"tipo_documento": "BAJA_LABORAL"},
        clave_deduplicacion=f"rrhh:baja:{baja.pk}:confirmada",
    )

    return baja


@transaction.atomic
def recibir_renuncia_firmada(renuncia, usuario_recibe):
    """Recibe la renuncia y prepara una única baja sin desactivar al trabajador."""

    if renuncia.estado == RenunciaVoluntaria.EstadoRenuncia.CANCELADA:
        raise ValidationError('No se puede recibir una renuncia cancelada.')

    if (
        not renuncia.intencion_renuncia_id
        or renuncia.intencion_renuncia.estado
        not in {
            IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
            IntencionRenuncia.EstadoIntencion.CONVERTIDO_RENUNCIA,
        }
    ):
        raise ValidationError(
            'Dirección debe dar luz verde antes de que RH reciba la renuncia.'
        )

    if not renuncia.documento_firmado or not renuncia.fecha_firma:
        raise ValidationError('Se requiere la renuncia firmada y su fecha de firma.')

    if renuncia.fecha_firma > timezone.localdate():
        raise ValidationError('La fecha de firma no puede ser futura.')

    if renuncia.fecha_firma < renuncia.fecha_renuncia:
        raise ValidationError(
            'La fecha de firma no puede ser anterior a la fecha de renuncia.'
        )

    baja = BajaTrabajador.objects.filter(
        trabajador=renuncia.trabajador,
        activo=True,
        estado__in=[
            BajaTrabajador.EstadoBaja.REGISTRADA,
            BajaTrabajador.EstadoBaja.CONFIRMADA,
        ],
    ).order_by('-fecha_baja', '-id').first()

    creada = False

    if baja:
        if baja.tipo_baja != BajaTrabajador.TipoBaja.RENUNCIA_VOLUNTARIA:
            raise ValidationError(
                'El trabajador ya tiene otro proceso de baja registrado o confirmado.'
            )
        if baja.renuncia_origen_id not in (None, renuncia.pk):
            raise ValidationError(
                'La baja laboral existente ya pertenece a otra renuncia.'
            )
        if baja.renuncia_origen_id is None:
            baja.renuncia_origen = renuncia
            baja.save(update_fields=['renuncia_origen', 'actualizado_en'])
    else:
        baja = BajaTrabajador(
            trabajador=renuncia.trabajador,
            renuncia_origen=renuncia,
            tipo_baja=BajaTrabajador.TipoBaja.RENUNCIA_VOLUNTARIA,
            fecha_baja=renuncia.fecha_baja,
            motivo=renuncia.motivo,
            documento_baja=renuncia.documento_firmado.name,
            estado=BajaTrabajador.EstadoBaja.REGISTRADA,
            registrado_por=usuario_recibe,
            observaciones='Baja preparada automáticamente desde la renuncia firmada.',
        )
        baja.save()
        creada = True

    renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.RECIBIDA_RH
    renuncia.save(update_fields=['estado', 'actualizado_en'])

    if renuncia.intencion_renuncia_id:
        IntencionRenuncia.objects.filter(pk=renuncia.intencion_renuncia_id).update(
            estado=IntencionRenuncia.EstadoIntencion.CONVERTIDO_RENUNCIA,
            atendido_por=usuario_recibe,
            fecha_atencion=timezone.now(),
            actualizado_en=timezone.now(),
        )

    registrar_evento_rrhh(
        accion="RENUNCIA_RECIBIDA",
        descripcion="RRHH recibió una renuncia voluntaria firmada.",
        entidad_tipo="RenunciaVoluntaria", entidad_id=renuncia.pk,
        entidad_etiqueta=f"Renuncia {renuncia.pk}", actor=usuario_recibe,
        despues={"estado": renuncia.estado},
        referencias={"trabajador_id": renuncia.trabajador_id,
                     "documento_id": renuncia.pk},
        metadatos={"tipo_documento": "RENUNCIA_VOLUNTARIA",
                   "estado_documento": renuncia.estado},
        clave_deduplicacion=f"rrhh:renuncia:{renuncia.pk}:recibida",
    )

    return baja, creada


@transaction.atomic
def cancelar_baja_trabajador(baja, usuario_cancela, alcance, motivo):
    """
    Cancela una baja únicamente si todavía no fue confirmada.
    """

    if baja.estado != BajaTrabajador.EstadoBaja.REGISTRADA:
        raise ValidationError('Solo se pueden cancelar bajas en estado REGISTRADA.')

    if alcance not in BajaTrabajador.AlcanceCancelacion.values:
        raise ValidationError('Selecciona un alcance de cancelación válido.')

    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('El motivo de cancelación es obligatorio.')

    if (
        alcance == BajaTrabajador.AlcanceCancelacion.DESISTIMIENTO_RENUNCIA
        and not baja.renuncia_origen_id
    ):
        raise ValidationError(
            'Una baja manual sin renuncia de origen sólo admite corrección administrativa.'
        )

    baja.estado = BajaTrabajador.EstadoBaja.CANCELADA
    baja.cancelado_por = usuario_cancela
    baja.fecha_cancelacion = timezone.now()
    baja.alcance_cancelacion = alcance
    baja.motivo_cancelacion = motivo
    baja.activo = False
    baja.save(update_fields=[
        'estado',
        'cancelado_por',
        'fecha_cancelacion',
        'alcance_cancelacion',
        'motivo_cancelacion',
        'activo',
        'actualizado_en',
    ])

    if alcance == BajaTrabajador.AlcanceCancelacion.DESISTIMIENTO_RENUNCIA:
        renuncia = baja.renuncia_origen
        renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.CANCELADA
        renuncia.save(update_fields=['estado', 'actualizado_en'])

        if renuncia.intencion_renuncia_id:
            intencion = renuncia.intencion_renuncia
            intencion.estado = IntencionRenuncia.EstadoIntencion.DESCARTADO
            intencion.observaciones_rh = motivo
            intencion.atendido_por = usuario_cancela
            intencion.fecha_atencion = timezone.now()
            intencion.save(update_fields=[
                'estado',
                'observaciones_rh',
                'atendido_por',
                'fecha_atencion',
                'actualizado_en',
            ])

    registrar_evento_rrhh(
        accion="BAJA_LABORAL_CANCELADA",
        descripcion="Se canceló un proceso de baja laboral.",
        entidad_tipo="BajaTrabajador", entidad_id=baja.pk,
        entidad_etiqueta=f"Baja laboral {baja.pk}", actor=usuario_cancela,
        antes={"estado": BajaTrabajador.EstadoBaja.REGISTRADA},
        despues={"estado": baja.estado},
        referencias={"trabajador_id": baja.trabajador_id, "documento_id": baja.pk},
        metadatos={"motivo_registrado": True, "resultado_operacion": alcance},
        clave_deduplicacion=f"rrhh:baja:{baja.pk}:cancelada",
    )

    return baja
