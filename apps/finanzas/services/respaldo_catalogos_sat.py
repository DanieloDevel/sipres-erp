"""Respaldo local por lote promovido, no certificación de origen oficial."""
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from ..models import LoteCatalogoSAT, RegistroCatalogoSATStaging


def registros_elegibles(tipo, fecha=None):
    """None solo si no hay lote promovido; queryset vacío si solo hay futuros."""
    fecha = fecha or timezone.localdate()
    promovidos = LoteCatalogoSAT.objects.filter(tipo=tipo, estado=LoteCatalogoSAT.Estado.PROMOVIDO)
    lote = promovidos.filter(fecha_publicacion__lte=fecha).order_by('-fecha_publicacion', '-pk').values_list('pk', flat=True).first()
    if lote is None:
        return RegistroCatalogoSATStaging.objects.none() if promovidos.exists() else None
    return RegistroCatalogoSATStaging.objects.filter(lote_id=lote, valido=True).filter(
        Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=fecha),
        Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=fecha),
    )


def respaldo_concepto(clave, unidad):
    fecha = timezone.localdate()
    salida = {}
    for nombre, tipo, codigo in (("producto_servicio", LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, clave),
                                  ("unidad", LoteCatalogoSAT.Tipo.CLAVE_UNIDAD, unidad)):
        registros = registros_elegibles(tipo, fecha)
        if registros is None:
            continue  # No inventar procedencia; ausencia = pendiente.
        registro = registros.filter(clave=codigo).select_related('lote').first()
        if registro is None:
            raise ValidationError(f"La clave {codigo} no pertenece al lote fiscal aplicable.")
        lote = registro.lote
        salida[nombre] = {"lote_id": lote.pk, "registro_id": registro.pk,
            "clave": registro.clave, "descripcion": registro.descripcion,
            "version_fuente": lote.version_fuente, "sha256": lote.sha256,
            "origen_url_declarado": lote.origen_url,
            "fecha_publicacion": lote.fecha_publicacion.isoformat(),
            "fecha_inicio_vigencia": registro.fecha_inicio_vigencia.isoformat() if registro.fecha_inicio_vigencia else None,
            "fecha_fin_vigencia": registro.fecha_fin_vigencia.isoformat() if registro.fecha_fin_vigencia else None,
            "fecha_validacion": fecha.isoformat()}
    return salida
