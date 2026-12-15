"""Traspaso explícito. Las operaciones de escritura requieren el bloqueo del expediente."""
from collections import defaultdict
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from django.urls import reverse
from apps.sistema.models import NotificacionSistema
from ..models import SolicitudEconomicaLicitacion
from .economia import mercado, serial
from .permisos import exigir_direccion, exigir_permiso
from apps.sistema.services.permisos_service import usuario_tiene_permiso


def estado_economico(e, estudio=None):
    filas, errores, huella = estudio if estudio is not None else mercado(e)
    s = e.solicitudes_economicas.select_related('borrador','liberada','solicitado_por','liberado_por').first()
    vigente = bool(s and not s.invalidada_en and not errores and s.huella_mercado == huella)
    ultima = e.versiones_economicas.first() if vigente and s.liberada_id else None
    liberada = bool(ultima and ultima.pk == s.liberada_id)
    totales = defaultdict(lambda: Decimal(0)); usadas = set()
    for r in filas:
        if 'oferta' not in r: continue
        totales[r['moneda']] += r['importe']
        if r['cotizacion'] not in usadas:
            totales[r['moneda']] += r['envio'] + r['otros']; usadas.add(r['cotizacion'])
    estado = ('DESACTUALIZADA' if s and not vigente else 'LIBERADA' if liberada else
              'EN_ELABORACION' if vigente and s.borrador_id else 'PENDIENTE' if vigente else
              'INCOMPLETA' if errores else 'LISTA')
    return dict(s=s, vigente=vigente, liberada=liberada, estado=estado, errores=errores, huella=huella,
                totales=sorted(totales.items()), partidas=len(filas), seleccionadas=sum('oferta' in r for r in filas), proveedores=len(usadas))


def contexto(e, usuario, estudio=None):
    x = estado_economico(e, estudio)
    x['puede_solicitar'] = (e.estado == 'EN_PREPARACION' and not x['errores'] and not x['vigente']
                             and usuario_tiene_permiso(usuario,'LICITACIONES','ver') and usuario_tiene_permiso(usuario,'LICITACIONES','enviar'))
    x['puede_recalcular'] = (e.estado=='EN_PREPARACION' and x['liberada'] and usuario_tiene_permiso(usuario,'LICITACIONES','ver') and usuario_tiene_permiso(usuario,'LICITACIONES','enviar'))
    return x


def cerrar_avisos(s):
    NotificacionSistema.objects.filter(referencia_id=s.pk, referencia_modelo__startswith='LIC_ECON_').update(activo=False)


def notificar(s, direccion):
    # Avisos individuales: no se amplían los destinatarios de GENERAL ni se cambian permisos.
    e=s.expediente
    if direccion:
        usuarios=get_user_model().objects.filter(is_active=True)
        ruta=reverse('direccion:propuesta_economica_licitacion',kwargs={'uuid':e.uuid})
    else:
        usuarios=get_user_model().objects.filter(is_active=True,pk__in=[s.solicitado_por_id,e.responsable_id])
        ruta=reverse('licitaciones:expediente_economia',kwargs={'uuid':e.uuid})
    for u in usuarios:
        try:
            exigir_direccion(u) if direccion else exigir_permiso(u,'ver')
        except PermissionDenied:
            continue
        NotificacionSistema.objects.get_or_create(
            modulo_destino='DIRECCION' if direccion else 'GENERAL', referencia_id=s.pk,
            referencia_modelo=f'LIC_ECON_{"SOL" if direccion else "LIB"}_{u.pk}',
            defaults=dict(usuario_destino=u, titulo='Propuesta económica pendiente' if direccion else 'Propuesta económica liberada',
                          mensaje=f'{e.folio}: '+('el estudio está listo para elaboración.' if direccion else 'Dirección liberó la versión económica. Integra la revisión final.'),
                          modulo_origen='LICITACIONES' if direccion else 'DIRECCION', tipo='ALERTA', url_destino=ruta+'?embed=1',
                          tab_id=f'lic-econ-{e.pk}',tab_title='Propuesta económica · '+e.folio,tab_icon='bi-calculator'))


def invalidar_si_cambio(e):
    x=estado_economico(e); s=x['s']
    if s and not s.invalidada_en and not x['vigente']:
        s.invalidada_en=timezone.now(); s.save(update_fields=['invalidada_en']); cerrar_avisos(s)
        return True
    return False


def solicitar(e, actor, huella, recalcular_id=""):
    actor=exigir_permiso(actor,'enviar')
    if e.estado!='EN_PREPARACION': raise ValidationError('El expediente no está en preparación.')
    estudio=mercado(e); x=estado_economico(e,estudio)
    if x['errores']: raise ValidationError(x['errores'])
    if huella!=x['huella']: raise ValidationError('La investigación cambió. Revisa las ofertas antes de enviar.')
    if recalcular_id:
        if not x['liberada'] or str(x['s'].pk)!=recalcular_id:
            raise ValidationError('La propuesta cambió. Recarga el expediente antes de solicitar otra versión.')
        anterior=x['s']; anterior.invalidada_en=timezone.now(); anterior.save(update_fields=['invalidada_en']); cerrar_avisos(anterior)
    elif x['vigente']: return x['s'], False
    else: invalidar_si_cambio(e)
    s=SolicitudEconomicaLicitacion.objects.create(expediente=e,huella_mercado=huella,solicitado_por=actor,
        snapshot=serial(dict(filas=estudio[0],totales=dict(x['totales']))))
    notificar(s,True)
    return s,True


def liberar(e, actor, solicitud_id, version_id, huella):
    actor=exigir_direccion(actor)
    x=estado_economico(e); s=x['s']; ultima=e.versiones_economicas.first()
    if e.estado!='EN_PREPARACION' or not x['vigente'] or not s or str(s.pk)!=solicitud_id or x['huella']!=huella:
        raise ValidationError('La solicitud ya no está vigente. Licitaciones debe reenviar el estudio.')
    if s.liberada_id:
        if str(s.liberada_id)==version_id: return False
        raise ValidationError('Esta solicitud ya fue liberada.')
    if not ultima or s.borrador_id!=ultima.pk or str(ultima.pk)!=version_id or ultima.huella_mercado!=huella:
        raise ValidationError('Guarda y revisa la versión económica vigente antes de liberarla.')
    s.liberada=ultima; s.liberado_por=actor; s.liberado_en=timezone.now()
    s.save(update_fields=['liberada','liberado_por','liberado_en']); cerrar_avisos(s); notificar(s,False)
    return True
