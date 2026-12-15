"""Decisión de participación, con snapshot y transición atómica."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from ..models import AutorizacionParticipacionLicitacion as Autorizacion
from .empresas import empresa_habilitada_bloqueada
from .expedientes import expediente_bloqueado, dependencia_bloqueada, ORIGENES
from .permisos import exigir_direccion, exigir_permiso, validar_responsable


def snapshot_expediente(expediente):
    return {
        "folio": expediente.folio, "uuid": str(expediente.uuid), "version": expediente.version,
        "empresa_id": expediente.empresa_id, "empresa": expediente.empresa.nombre_comercial,
        "dependencia_id": expediente.dependencia_id, "dependencia": expediente.dependencia.nombre,
        "numero_procedimiento": expediente.numero_procedimiento, "objeto": expediente.objeto,
        "origen": expediente.origen, "tipo_procedimiento": expediente.tipo_procedimiento,
        "url_convocatoria": expediente.url_convocatoria,
        "fecha_publicacion": expediente.fecha_publicacion.isoformat() if expediente.fecha_publicacion else None,
        "fecha_limite": expediente.fecha_limite.isoformat() if expediente.fecha_limite else None,
        "responsable_id": expediente.responsable_id, "observaciones": expediente.observaciones,
    }


def actualizar_estado(expediente, estado, actor):
    expediente.estado = estado
    expediente.version += 1
    expediente.actualizado_por = actor
    expediente.full_clean()
    expediente.save(update_fields=["estado", "version", "actualizado_por", "actualizado_en"])


@transaction.atomic
def solicitar_participacion(*, usuario, expediente_id, version_esperada, justificacion):
    actor = exigir_permiso(usuario, "enviar")
    expediente = expediente_bloqueado(expediente_id, version_esperada)
    if expediente.estado != expediente.Estado.BORRADOR:
        raise ValidationError("Solo un borrador puede enviarse a Dirección.")
    empresa_habilitada_bloqueada(expediente.empresa_id)
    dependencia_bloqueada(expediente.dependencia_id)
    if expediente.origen not in ORIGENES:
        raise ValidationError({"origen": "El origen es obligatorio."})
    if expediente.responsable_id is not None:
        validar_responsable(expediente.responsable_id)
    if expediente.autorizaciones.filter(estado=Autorizacion.Estado.PENDIENTE).exists():
        raise ValidationError("Ya existe una solicitud pendiente.")
    version = (expediente.autorizaciones.aggregate(ultimo=Max("version"))["ultimo"] or 0) + 1
    solicitud = Autorizacion(expediente=expediente, version=version, solicitado_por=actor,
        justificacion=(justificacion or "").strip(), snapshot=snapshot_expediente(expediente))
    solicitud.full_clean()
    solicitud.save()
    actualizar_estado(expediente, expediente.Estado.PENDIENTE_AUTORIZACION, actor)
    _avisar_participacion(solicitud)
    return solicitud


@transaction.atomic
def resolver_participacion(*, usuario, expediente_id, solicitud_id, version_esperada, autorizada, motivo):
    actor = exigir_direccion(usuario)
    if type(autorizada) is not bool:
        raise ValidationError("La decisión debe ser explícitamente autorizar o rechazar.")
    expediente = expediente_bloqueado(expediente_id, version_esperada)
    if expediente.estado != expediente.Estado.PENDIENTE_AUTORIZACION:
        raise ValidationError("No existe una participación pendiente de decisión.")
    solicitud = Autorizacion.objects.select_for_update().filter(pk=solicitud_id, expediente=expediente,
        estado=Autorizacion.Estado.PENDIENTE).first()
    if solicitud is None:
        raise ValidationError("La solicitud no está pendiente o no corresponde al expediente.")
    if solicitud.solicitado_por_id == actor.pk:
        raise PermissionDenied("El solicitante no puede resolver su propia solicitud.")
    if autorizada:
        empresa_habilitada_bloqueada(expediente.empresa_id)
        dependencia_bloqueada(expediente.dependencia_id)
    solicitud.estado = solicitud.Estado.AUTORIZADA if autorizada else solicitud.Estado.RECHAZADA
    solicitud.resuelto_por = actor
    solicitud.resuelto_en = timezone.now()
    solicitud.motivo_resolucion = (motivo or "").strip()
    solicitud.full_clean()
    solicitud.save(update_fields=["estado", "resuelto_por", "resuelto_en", "motivo_resolucion"])
    actualizar_estado(expediente, expediente.Estado.EN_PREPARACION if autorizada else expediente.Estado.NO_PARTICIPA, actor)
    _cerrar_avisos_participacion(solicitud)
    _avisar_resolucion_participacion(solicitud)
    return solicitud


# LIC-BUG-NOTIF-PARTICIPACION-01
PREFIJO_AVISO_PARTICIPACION = 'LIC_PART_AUT_'


def _avisar_participacion(solicitud, destinatarios=None):
    """Aviso personal por solicitud y destinatario; nunca reabre un aviso leído."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from apps.sistema.models import NotificacionSistema
    e = solicitud.expediente
    if solicitud.estado != Autorizacion.Estado.PENDIENTE or e.estado != e.Estado.PENDIENTE_AUTORIZACION:
        return 0
    if destinatarios is None:
        destinatarios = get_user_model().objects.filter(is_active=True).exclude(pk=solicitud.solicitado_por_id).iterator()
    ruta = reverse('direccion:autorizacion_licitacion_detalle', kwargs={'pk': solicitud.pk})
    nuevos = 0
    for usuario in destinatarios:
        if usuario.pk == solicitud.solicitado_por_id:
            continue
        try:
            exigir_direccion(usuario)
        except PermissionDenied:
            continue
        _, creado = NotificacionSistema.objects.get_or_create(
            modulo_destino='DIRECCION',
            referencia_modelo=f'{PREFIJO_AVISO_PARTICIPACION}{usuario.pk}',
            referencia_id=solicitud.pk,
            defaults={
                'usuario_destino': usuario,
                'titulo': 'Resolver participación de licitación',
                'mensaje': f'{e.folio} · {e.empresa.nombre_comercial} · {e.dependencia.nombre}. Revisa la solicitud y autoriza o rechaza la participación.',
                'tipo': 'ALERTA', 'modulo_origen': 'LICITACIONES',
                'url_destino': ruta + '?embed=1',
                'tab_id': f'lic-participacion-{solicitud.pk}',
                'tab_title': f'Participación · {e.folio}', 'tab_icon': 'bi-file-earmark-check',
            },
        )
        nuevos += int(creado)
    return nuevos


def _cerrar_avisos_participacion(solicitud):
    from apps.sistema.models import NotificacionSistema
    return NotificacionSistema.objects.filter(
        modulo_destino='DIRECCION', referencia_modelo__startswith=PREFIJO_AVISO_PARTICIPACION,
        referencia_id=solicitud.pk, activo=True,
    ).update(activo=False)


@transaction.atomic
def recuperar_avisos_participacion():
    """Recuperación idempotente de solicitudes pendientes, sin cambiar expedientes."""
    from apps.sistema.models import NotificacionSistema
    from django.contrib.auth import get_user_model
    pendientes = Autorizacion.objects.filter(
        estado=Autorizacion.Estado.PENDIENTE, expediente__estado='PENDIENTE_AUTORIZACION',
    )
    cerrados = NotificacionSistema.objects.filter(
        modulo_destino='DIRECCION', referencia_modelo__startswith=PREFIJO_AVISO_PARTICIPACION, activo=True,
    ).exclude(referencia_id__in=pendientes.values('pk')).update(activo=False)
    usuarios = []
    for u in get_user_model().objects.filter(is_active=True).iterator():
        try:
            exigir_direccion(u)
        except PermissionDenied:
            continue
        usuarios.append(u)
    nuevos = sum(_avisar_participacion(s, usuarios) for s in pendientes.select_related('expediente__empresa', 'expediente__dependencia').iterator())
    return {'solicitudes_pendientes': pendientes.count(), 'usuarios_direccion_facultados': len(usuarios), 'avisos_nuevos': nuevos, 'avisos_cerrados': cerrados}


def filtrar_avisos_participacion(visibles, usuario):
    """También protege avisos existentes tras una revocación de facultades."""
    try:
        exigir_direccion(usuario)
    except PermissionDenied:
        return visibles.exclude(modulo_destino='DIRECCION', referencia_modelo__startswith=PREFIJO_AVISO_PARTICIPACION)
    pendientes = Autorizacion.objects.filter(estado=Autorizacion.Estado.PENDIENTE, expediente__estado='PENDIENTE_AUTORIZACION').exclude(solicitado_por_id=usuario.pk)
    from django.db.models import Q
    return visibles.exclude(Q(modulo_destino='DIRECCION', referencia_modelo__startswith=PREFIJO_AVISO_PARTICIPACION) & ~Q(referencia_id__in=pendientes.values('pk')))


# LIC-BUG-NOTIF-PARTICIPACION-02
PREFIJO_AVISO_RESOLUCION_PARTICIPACION = 'LIC_PART_RES_'


def _destinatario_resolucion_participacion(usuario):
    from apps.sistema.services.permisos_service import obtener_perfil_usuario, roles_efectivos_perfil
    try:
        vigente = exigir_permiso(usuario, 'ver')
    except PermissionDenied:
        return False
    return any(r.area == 'LICITACIONES' for r in roles_efectivos_perfil(obtener_perfil_usuario(vigente)))


def _avisar_resolucion_participacion(solicitud):
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from apps.sistema.models import NotificacionSistema
    if solicitud.estado not in (Autorizacion.Estado.AUTORIZADA, Autorizacion.Estado.RECHAZADA):
        return 0
    if not solicitud.resuelto_en or not solicitud.resuelto_por_id:
        return 0
    e = solicitud.expediente
    aceptada = solicitud.estado == Autorizacion.Estado.AUTORIZADA
    titulo = 'Participación de licitación autorizada' if aceptada else 'Participación de licitación rechazada'
    accion = 'Continúa con la preparación del expediente.' if aceptada else 'Consulta el motivo de rechazo y el expediente.'
    motivo = (solicitud.motivo_resolucion or '').strip()
    mensaje = f'{e.folio} · {e.empresa.nombre_comercial} · {e.dependencia.nombre}. Dirección {"autorizó" if aceptada else "rechazó"} la participación. Motivo: {motivo or "No indicado"}. {accion}'
    ruta = reverse('licitaciones:expediente_detalle', kwargs={'uuid': e.uuid})
    usuarios = get_user_model().objects.filter(is_active=True, pk__in={solicitud.solicitado_por_id, e.responsable_id})
    nuevos = 0
    for u in usuarios:
        if not _destinatario_resolucion_participacion(u):
            continue
        _, creado = NotificacionSistema.objects.get_or_create(
            modulo_destino='LICITACIONES', referencia_modelo=PREFIJO_AVISO_RESOLUCION_PARTICIPACION+str(u.pk),
            referencia_id=solicitud.pk,
            defaults=dict(usuario_destino=u, titulo=titulo, mensaje=mensaje,
                tipo='EXITO' if aceptada else 'ADVERTENCIA', modulo_origen='DIRECCION',
                url_destino=ruta+'?embed=1', tab_id=f'lic-exp-{e.uuid}',
                tab_title=e.folio, tab_icon='bi-file-earmark-check'),
        )
        nuevos += int(creado)
    return nuevos


def _resoluciones_recientes_participacion():
    from datetime import timedelta
    from django.db.models import OuterRef, Subquery
    ultima = Autorizacion.objects.filter(expediente_id=OuterRef('expediente_id')).order_by('-version').values('pk')[:1]
    return Autorizacion.objects.filter(
        estado__in=[Autorizacion.Estado.AUTORIZADA, Autorizacion.Estado.RECHAZADA],
        resuelto_en__gte=timezone.now()-timedelta(days=7), pk=Subquery(ultima),
    ).exclude(expediente__estado__in=['CERRADA','CANCELADA']).select_related('expediente__empresa','expediente__dependencia')


@transaction.atomic
def recuperar_avisos_resolucion_participacion():
    resoluciones = _resoluciones_recientes_participacion()
    nuevos = 0
    for s in resoluciones.select_for_update().iterator():
        nuevos += _avisar_resolucion_participacion(s)
    return {'resoluciones_recientes': resoluciones.count(), 'avisos_nuevos': nuevos}


def filtrar_avisos_resolucion_participacion(visibles, usuario):
    from django.db.models import Q
    avisos = Q(modulo_destino='LICITACIONES', referencia_modelo__startswith=PREFIJO_AVISO_RESOLUCION_PARTICIPACION)
    if not _destinatario_resolucion_participacion(usuario):
        return visibles.exclude(avisos)
    return visibles.exclude(avisos & ~Q(usuario_destino_id=usuario.pk))
