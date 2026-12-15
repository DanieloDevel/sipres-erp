"""UX-33. Avisos personales de garantías, sin cambiar datos contractuales."""
from datetime import timedelta
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from ..models import GarantiaLicitacion

PREFIJO = 'LIC_GAR_'


def sincronizar(usuario):
    if not usuario.is_authenticated or not usuario.is_active:
        return
    avisos = NotificacionSistema.objects.filter(usuario_destino=usuario,
        modulo_destino='GENERAL', referencia_modelo__startswith=PREFIJO)
    if not usuario_tiene_permiso(usuario, 'LICITACIONES', 'ver'):
        avisos.filter(activo=True).update(activo=False)
        return
    hoy = timezone.localdate()
    vigentes = GarantiaLicitacion.objects.filter(sustituida_por__isnull=True,
        inicio__lte=hoy, fin__lte=hoy+timedelta(days=30)).select_related('contrato__expediente')
    activos=[]
    with transaction.atomic():
        for g in vigentes:
            vencida=g.fin<hoy
            # Una alerta por fase y versión; leerla no la vuelve a activar.
            clave=f'{PREFIJO}{"VENCIDA" if vencida else "30D"}_{usuario.pk}'
            obj,_=NotificacionSistema.objects.get_or_create(modulo_destino='GENERAL',
                referencia_modelo=clave, referencia_id=g.pk, defaults=dict(
                usuario_destino=usuario, modulo_origen='LICITACIONES',
                titulo='Licitaciones · Garantía vencida' if vencida else 'Licitaciones · Garantía por vencer',
                mensaje=f'{g.expediente.folio} · {g.nombre}. Vencimiento: {g.fin:%d/%m/%Y}.',
                tipo='ADVERTENCIA' if vencida else 'ALERTA',
                url_destino=reverse('licitaciones:garantias')+'?embed=1',
                tab_id='licitaciones-garantias',tab_title='Garantías de licitaciones',tab_icon='bi-shield-check'))
            activos.append(obj.pk)
            if not obj.activo and not obj.leida:
                # Recuperar únicamente avisos aún pertinentes tras cambios de permisos.
                avisos.filter(pk=obj.pk,activo=False,leida=False).update(activo=True)
        avisos.filter(activo=True).exclude(pk__in=activos).update(activo=False)
