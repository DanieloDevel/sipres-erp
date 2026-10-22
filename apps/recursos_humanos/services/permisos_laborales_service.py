from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from apps.recursos_humanos.models import (
    PermisoLaboral, MovimientoPermisoLaboral, Trabajador, AsistenciaDiaria,
    SolicitudVacaciones, IncapacidadTrabajador,
)


def validar_permiso(permiso):
    trabajador = permiso.trabajador
    if not trabajador.activo or trabajador.estado_laboral in ("BAJA", "FINIQUITADO"):
        raise ValidationError("Solo se permiten permisos para trabajadores activos.")
    if permiso.fecha_fin < permiso.fecha_inicio:
        raise ValidationError("La fecha final no puede ser anterior a la inicial.")
    rango = dict(trabajador=trabajador, fecha_inicio__lte=permiso.fecha_fin, fecha_fin__gte=permiso.fecha_inicio)
    if PermisoLaboral.objects.filter(**rango).exclude(pk=permiso.pk).exclude(estado="CANCELADO").exists():
        raise ValidationError("El periodo se traslapa con otro permiso laboral.")
    if SolicitudVacaciones.objects.filter(**rango, activo=True, estado__in=["SOLICITADA", "APROBADA"]).exists():
        raise ValidationError("El periodo se traslapa con vacaciones solicitadas o aprobadas.")
    if IncapacidadTrabajador.objects.filter(**rango, estado="REGISTRADA").exists():
        raise ValidationError("El periodo se traslapa con una incapacidad.")


def bloquear_permiso_en_rango(trabajador_id, inicio, fin):
    if trabajador_id and inicio and fin and PermisoLaboral.objects.filter(
        trabajador_id=trabajador_id, fecha_inicio__lte=fin, fecha_fin__gte=inicio,
    ).exclude(estado="CANCELADO").exists():
        raise ValidationError("El periodo se traslapa con un permiso laboral sin goce. Resuélvelo antes de continuar.")


@transaction.atomic
def registrar_permiso(permiso, usuario):
    if not usuario_tiene_permiso(usuario, "RRHH", "crear"):
        raise PermissionDenied
    if permiso.pk:
        raise ValidationError("No se sobrescribe un permiso existente. Cancélalo y registra la corrección.")
    permiso.trabajador = Trabajador.objects.select_for_update().get(pk=permiso.trabajador_id)
    permiso.estado = "PENDIENTE"
    permiso.registrado_por = usuario
    if permiso.evidencia:
        from apps.recursos_humanos.validators import validar_documento_laboral
        validar_documento_laboral(permiso.evidencia)
    permiso.full_clean()
    permiso.save()
    movimiento = MovimientoPermisoLaboral.objects.create(permiso=permiso, usuario=usuario, estado=permiso.estado)
    registrar_evento_rrhh(
        accion="PERMISO_LABORAL_REGISTRADO",
        descripcion="Se registró un permiso laboral.",
        entidad_tipo="PermisoLaboral", entidad_id=permiso.pk,
        entidad_etiqueta=f"Permiso {permiso.pk}", actor=usuario,
        despues={"estado": permiso.estado},
        referencias={"permiso_id": permiso.pk, "trabajador_id": permiso.trabajador_id,
                     "movimiento_id": movimiento.pk},
        metadatos={"canal": "RRHH"},
        clave_deduplicacion=f"rrhh:permiso:{permiso.pk}:registrado",
    )
    return permiso


@transaction.atomic
def cambiar_estado_permiso(pk, usuario, estado, observaciones=""):
    if not usuario_tiene_permiso(usuario, "RRHH", "autorizar"):
        raise PermissionDenied
    permiso = PermisoLaboral.objects.select_for_update().get(pk=pk)
    estado_anterior = permiso.estado
    permiso.trabajador = Trabajador.objects.select_for_update().get(pk=permiso.trabajador_id)
    if estado == "AUTORIZADO":
        if permiso.estado != "PENDIENTE":
            raise ValidationError("Solo se autoriza un permiso pendiente.")
        validar_permiso(permiso)
    elif estado == "CANCELADO":
        if permiso.estado == "CANCELADO" or not observaciones.strip():
            raise ValidationError("Indica el motivo de cancelación de un permiso no cancelado.")
    else:
        raise ValidationError("Transición no permitida.")
    permiso.estado = estado
    permiso.save(update_fields=["estado", "actualizado_en"])
    movimiento = MovimientoPermisoLaboral.objects.create(permiso=permiso, usuario=usuario, estado=estado, observaciones=observaciones)
    for asistencia in AsistenciaDiaria.objects.select_for_update().filter(
        trabajador=permiso.trabajador, fecha__range=(permiso.fecha_inicio, permiso.fecha_fin)
    ):
        asistencia.save(update_fields=["estado", "actualizado_en"])
    registrar_evento_rrhh(
        accion="PERMISO_LABORAL_ESTADO_CAMBIADO",
        descripcion="Se actualizó el estado de un permiso laboral.",
        entidad_tipo="PermisoLaboral", entidad_id=permiso.pk,
        entidad_etiqueta=f"Permiso {permiso.pk}", actor=usuario,
        antes={"estado": estado_anterior}, despues={"estado": permiso.estado},
        referencias={"permiso_id": permiso.pk, "trabajador_id": permiso.trabajador_id,
                     "movimiento_id": movimiento.pk},
        metadatos={"canal": "RRHH", "motivo_registrado": bool(observaciones)},
        clave_deduplicacion=f"rrhh:permiso:{permiso.pk}:estado:{movimiento.pk}",
    )
    return permiso


def aplicar_permiso_asistencia(asistencia):
    """Integra importaciones y recálculos sin alterar checadas ni observaciones."""
    if not asistencia.trabajador_id or not asistencia.fecha:
        return
    if asistencia.estado == "PERMISO_SIN_GOCE":
        asistencia.estado = asistencia.estado_previo_permiso or "FALTA"
    asistencia.permiso_sin_goce = None
    asistencia.estado_previo_permiso = ""
    # No ocultar días trabajados, descansos, festivos ni incidencias biométricas.
    if asistencia.estado not in ("FALTA", "SIN_HORARIO") or asistencia.cantidad_checadas:
        return
    from .calendario_laboral_service import es_no_laborable_para_trabajador
    if es_no_laborable_para_trabajador(asistencia.trabajador, asistencia.fecha):
        return
    permiso = PermisoLaboral.objects.filter(trabajador_id=asistencia.trabajador_id,
        estado="AUTORIZADO", fecha_inicio__lte=asistencia.fecha, fecha_fin__gte=asistencia.fecha).first()
    if permiso:
        asistencia.estado_previo_permiso = asistencia.estado
        asistencia.estado = "PERMISO_SIN_GOCE"
        asistencia.permiso_sin_goce = permiso
