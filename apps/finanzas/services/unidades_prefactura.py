"""Elegibilidad fiscal de unidades para ambas modalidades de prefactura."""
from django.db.models import Q, Subquery
from django.utils import timezone
from apps.ventas.models import UnidadSAT
from ..models import LoteCatalogoSAT, RegistroCatalogoSATStaging


def unidades_para_prefactura(fecha=None):
    """Referencia local promovida; activo solo como compatibilidad sin lote.

    No certifica procedencia oficial ni modifica el catálogo comercial.
    """
    fecha = fecha or timezone.localdate()
    promovidos = LoteCatalogoSAT.objects.filter(
        tipo=LoteCatalogoSAT.Tipo.CLAVE_UNIDAD,
        estado=LoteCatalogoSAT.Estado.PROMOVIDO,
    )
    lote = promovidos.filter(fecha_publicacion__lte=fecha).order_by(
        '-fecha_publicacion', '-pk').values('pk').first()
    if lote is None:
        if promovidos.exists():
            return UnidadSAT.objects.none()
        return UnidadSAT.objects.filter(activo=True).order_by('clave')
    codigos = RegistroCatalogoSATStaging.objects.filter(
        lote_id=lote['pk'], valido=True,
    ).filter(
        Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=fecha),
        Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=fecha),
    ).order_by().values('clave')
    return UnidadSAT.objects.filter(clave__in=Subquery(codigos)).order_by('clave')
