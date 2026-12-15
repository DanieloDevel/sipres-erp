"""Revisión de versiones documentales y económicas; no presenta propuestas externamente."""
import json
from hashlib import sha256
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from ..models import ExpedienteLicitacion, AutorizacionParticipacionLicitacion, RevisionFinalLicitacion, VersionDocumentoLicitacion
from .economia import mercado, serial
from .permisos import exigir_permiso, exigir_direccion
from .transferencia_economica import estado_economico


def preparar_revision(e):
    errores = []
    participacion = AutorizacionParticipacionLicitacion.objects.filter(expediente=e, estado='AUTORIZADA').exists()
    if not participacion:
        errores.append('No existe una autorización de participación.')
    if e.fecha_limite and e.fecha_limite <= timezone.now():
        errores.append('La fecha límite del expediente ya pasó.')
    docs = []
    qs = e.requisitos_documentales.prefetch_related(Prefetch('versiones',queryset=VersionDocumentoLicitacion.objects.select_related('origen_empresarial__documento').order_by('-version'))).order_by('pk')
    for r in qs:
        vs = list(r.versiones.all()); v = vs[0] if vs else None
        fila = dict(id=r.pk,nombre=r.nombre,categoria=r.get_categoria_display(),obligatorio=r.obligatorio,observaciones=r.observaciones,version_id=None)
        if v:
            origen=v.origen_empresarial
            fila.update(version_id=v.pk,version=v.version,archivo=v.nombre_original,sha256=v.sha256,origen='Repositorio empresarial' if origen else 'Expediente',vigencia=str(origen.vigencia_hasta or '') if origen else '')
            if origen and (origen.documento.empresa_id != e.empresa_id or (origen.vigencia_hasta and origen.vigencia_hasta < timezone.localdate())):
                errores.append(f'{r.nombre}: documento empresarial vencido o de otra empresa.')
            if not v.archivo or not v.archivo.storage.exists(v.archivo.name):
                errores.append(f'{r.nombre}: archivo no disponible.')
        elif r.obligatorio:
            errores.append(f'{r.nombre}: falta cargar el documento obligatorio.')
        docs.append(fila)
    obligatorios=sum(r['obligatorio'] for r in docs)
    if not obligatorios:
        errores.append('Identifica al menos un requisito obligatorio según las bases antes de enviar.')
    filas, fallos, huella_mercado = mercado(e)
    errores.extend(fallos)
    economia=e.versiones_economicas.first()
    if not economia:
        errores.append('Dirección debe guardar una versión económica.')
    elif economia.huella_mercado != huella_mercado:
        errores.append('La versión económica quedó desactualizada. Solicita a Dirección recalcularla.')
    # No se reescriben revisiones históricas en curso antes de UX-09.
    if e.estado=='EN_PREPARACION' or e.solicitudes_economicas.exists():
        if not estado_economico(e,(filas,fallos,huella_mercado))['liberada']:
            errores.append('Solicita a Dirección la liberación de la propuesta económica vigente.')
    datos=serial(dict(folio=e.folio,empresa=str(e.empresa),empresa_id=e.empresa_id,dependencia=str(e.dependencia),dependencia_id=e.dependencia_id,
        objeto=e.objeto,numero=e.numero_procedimiento,origen={'CONVOCATORIA_PUBLICA':'Convocatoria pública','INVITACION_DIRECTA':'Invitación directa'}.get(e.origen,e.origen),tipo=e.tipo_procedimiento,fecha_limite=e.fecha_limite.isoformat() if e.fecha_limite else '',
        responsable_id=e.responsable_id,responsable=str(e.responsable) if e.responsable_id else '',documentos=docs,obligatorios=obligatorios,
        cargados=sum(r['obligatorio'] and bool(r['version_id']) for r in docs),partidas=len(filas),huella_mercado=huella_mercado,
        economia_id=economia.pk if economia else None,economia_version=economia.version if economia else None,economia=economia.snapshot if economia else {}))
    huella=sha256(json.dumps(datos,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return datos, errores, huella, economia


@transaction.atomic
def enviar(usuario, expediente_id, version, huella):
    actor=exigir_permiso(usuario,'enviar')
    e=ExpedienteLicitacion.objects.select_for_update().get(pk=expediente_id)
    if e.estado!='EN_PREPARACION' or e.version!=version or e.revisiones_finales.filter(estado='PENDIENTE').exists():
        raise ValidationError('El expediente cambió o ya tiene una revisión pendiente. Recarga la pantalla.')
    datos,errores,actual,economia=preparar_revision(e)
    if errores: raise ValidationError(errores)
    if huella!=actual: raise ValidationError('La documentación o economía cambió. Recarga antes de enviar.')
    ultima=e.revisiones_finales.first()
    r=RevisionFinalLicitacion.objects.create(expediente=e,economia=economia,version=ultima.version+1 if ultima else 1,snapshot=datos,huella=actual,solicitado_por=actor)
    e.estado='EN_REVISION'; e.version+=1; e.actualizado_por=actor
    e.save(update_fields=['estado','version','actualizado_por','actualizado_en'])
    _avisar_revision_final(r)
    return r


@transaction.atomic
def resolver(usuario, revision_id, expediente_id, autorizar, motivo, confirma):
    actor=exigir_direccion(usuario)
    e=ExpedienteLicitacion.objects.select_for_update().get(pk=expediente_id)
    r=RevisionFinalLicitacion.objects.select_for_update().get(pk=revision_id,expediente=e)
    if r.solicitado_por_id==actor.pk: raise PermissionDenied('No puedes resolver tu propia solicitud.')
    if r.estado!='PENDIENTE' or e.estado!='EN_REVISION' or e.revisiones_finales.first().pk!=r.pk:
        raise ValidationError('La solicitud ya fue resuelta o el expediente cambió.')
    if autorizar:
        if not confirma: raise ValidationError('Confirma que revisaste las bases, documentos y propuesta económica.')
        _,errores,huella,_=preparar_revision(e)
        if errores: raise ValidationError(errores)
        if huella!=r.huella: raise ValidationError('El contenido cambió desde el envío. Devuelve el expediente para actualizarlo.')
    elif not motivo.strip():
        raise ValidationError('Indica qué debe corregirse antes de devolver el expediente.')
    r.estado='AUTORIZADA' if autorizar else 'DEVUELTA'; r.motivo=motivo.strip(); r.resuelto_por=actor; r.resuelto_en=timezone.now()
    r.save(update_fields=['estado','motivo','resuelto_por','resuelto_en'])
    e.estado='LISTA_PARA_PRESENTAR' if autorizar else 'EN_PREPARACION'; e.version+=1; e.actualizado_por=actor
    e.save(update_fields=['estado','version','actualizado_por','actualizado_en'])
    _cerrar_avisos_revision_final(r)
    _avisar_resolucion_revision_final(r)
    return r


# LIC-BUG-NOTIF-REVISION-01
PREFIJO_AVISO_REVISION = 'LIC_REV_FINAL_AUT_'
PREFIJO_AVISO_RESOLUCION_REVISION = 'LIC_REV_FINAL_RES_'


def _destinatario_revision(usuario):
    try:
        exigir_direccion(usuario)
    except PermissionDenied:
        return False
    return True


def _destinatario_resolucion_revision(usuario):
    from apps.sistema.services.permisos_service import obtener_perfil_usuario, roles_efectivos_perfil
    try:
        vigente = exigir_permiso(usuario, 'ver')
    except PermissionDenied:
        return False
    return any(r.area == 'LICITACIONES' for r in roles_efectivos_perfil(obtener_perfil_usuario(vigente)))


def _pendientes_revision():
    return RevisionFinalLicitacion.objects.filter(estado='PENDIENTE', expediente__estado='EN_REVISION')


def _resoluciones_recientes_revision():
    from datetime import timedelta
    from django.db.models import OuterRef, Subquery
    ultima = RevisionFinalLicitacion.objects.filter(expediente_id=OuterRef('expediente_id')).order_by('-version').values('pk')[:1]
    return RevisionFinalLicitacion.objects.filter(estado__in=['AUTORIZADA','DEVUELTA'], resuelto_en__gte=timezone.now()-timedelta(days=7), pk=Subquery(ultima)).exclude(expediente__estado__in=['CERRADA','CANCELADA'])


def _avisar_revision_final(r, destinatarios=None):
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from apps.sistema.models import NotificacionSistema as N
    e = r.expediente
    if r.estado != 'PENDIENTE' or e.estado != 'EN_REVISION':
        return 0
    if destinatarios is None:
        destinatarios = get_user_model().objects.filter(is_active=True).iterator()
    ruta = reverse('direccion:revision_final_licitacion_detalle', kwargs={'pk':r.pk})
    nuevos = 0
    for u in destinatarios:
        if u.pk == r.solicitado_por_id or not _destinatario_revision(u):
            continue
        _, creado = N.objects.get_or_create(modulo_destino='DIRECCION', referencia_modelo=PREFIJO_AVISO_REVISION+str(u.pk), referencia_id=r.pk, defaults=dict(usuario_destino=u, titulo='Resolver revisión final de licitación', mensaje=f'{e.folio} · {e.empresa.nombre_comercial} · {e.dependencia.nombre}. Revisa la propuesta V{r.version} y autoriza su presentación o devuélvela a preparación.', tipo='ALERTA', modulo_origen='LICITACIONES', url_destino=ruta+'?embed=1', tab_id=f'lic-revision-final-{r.pk}', tab_title=f'Revisión final · {e.folio}', tab_icon='bi-file-earmark-check'))
        nuevos += int(creado)
    return nuevos


def _cerrar_avisos_revision_final(r):
    from apps.sistema.models import NotificacionSistema as N
    return N.objects.filter(modulo_destino='DIRECCION', referencia_modelo__startswith=PREFIJO_AVISO_REVISION, referencia_id=r.pk, activo=True).update(activo=False)


def _avisar_resolucion_revision_final(r):
    from django.contrib.auth import get_user_model
    from django.urls import reverse
    from apps.sistema.models import NotificacionSistema as N
    if r.estado not in ('AUTORIZADA','DEVUELTA') or not r.resuelto_en or not r.resuelto_por_id:
        return 0
    e = r.expediente
    aceptada = r.estado == 'AUTORIZADA'
    titulo = 'Revisión final autorizada' if aceptada else 'Revisión final devuelta a preparación'
    accion = 'Continúa con la presentación oficial.' if aceptada else 'Consulta las observaciones, corrige la propuesta y vuelve a enviarla.'
    motivo = (r.motivo or '').strip()
    mensaje = f'{e.folio} · {e.empresa.nombre_comercial} · {e.dependencia.nombre}. Propuesta V{r.version}. {accion}'
    if motivo:
        mensaje += f' Observaciones de Dirección: {motivo}'
    ruta = reverse('licitaciones:expediente_revision', kwargs={'uuid':e.uuid})
    nuevos = 0
    for u in get_user_model().objects.filter(is_active=True, pk__in={r.solicitado_por_id,e.responsable_id}):
        if not _destinatario_resolucion_revision(u):
            continue
        _, creado = N.objects.get_or_create(modulo_destino='LICITACIONES', referencia_modelo=PREFIJO_AVISO_RESOLUCION_REVISION+str(u.pk), referencia_id=r.pk, defaults=dict(usuario_destino=u,titulo=titulo,mensaje=mensaje,tipo='EXITO' if aceptada else 'ADVERTENCIA',modulo_origen='DIRECCION',url_destino=ruta+'?embed=1',tab_id=f'lic-revision-{e.uuid}',tab_title=f'Revisión · {e.folio}',tab_icon='bi-file-earmark-check'))
        nuevos += int(creado)
    return nuevos


@transaction.atomic
def recuperar_avisos_revision_final():
    from apps.sistema.models import NotificacionSistema as N
    from django.contrib.auth import get_user_model
    pendientes = _pendientes_revision()
    cerrados = N.objects.filter(modulo_destino='DIRECCION',referencia_modelo__startswith=PREFIJO_AVISO_REVISION,activo=True).exclude(referencia_id__in=pendientes.values('pk')).update(activo=False)
    usuarios = [u for u in get_user_model().objects.filter(is_active=True) if _destinatario_revision(u)]
    nuevos = sum(_avisar_revision_final(r,usuarios) for r in pendientes.select_for_update().iterator())
    resoluciones = _resoluciones_recientes_revision()
    respuestas = sum(_avisar_resolucion_revision_final(r) for r in resoluciones.select_for_update().iterator())
    return dict(pendientes=pendientes.count(), destinatarios_direccion=len(usuarios), avisos_nuevos=nuevos, resoluciones_recientes=resoluciones.count(), respuestas_nuevas=respuestas, avisos_cerrados=cerrados)


def filtrar_avisos_revision_final(visibles, usuario):
    from django.db.models import Q
    solicitud = Q(modulo_destino='DIRECCION', referencia_modelo__startswith=PREFIJO_AVISO_REVISION)
    respuesta = Q(modulo_destino='LICITACIONES', referencia_modelo__startswith=PREFIJO_AVISO_RESOLUCION_REVISION)
    if not _destinatario_revision(usuario):
        visibles = visibles.exclude(solicitud)
    else:
        pendientes = _pendientes_revision().exclude(solicitado_por_id=usuario.pk)
        visibles = visibles.exclude(solicitud & ~Q(referencia_id__in=pendientes.values('pk'),usuario_destino_id=usuario.pk))
    if not _destinatario_resolucion_revision(usuario):
        visibles = visibles.exclude(respuesta)
    else:
        visibles = visibles.exclude(respuesta & ~Q(usuario_destino_id=usuario.pk))
    return visibles
