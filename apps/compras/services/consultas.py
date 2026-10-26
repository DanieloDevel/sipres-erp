from django.db.models import Q

from ..models import SolicitudCompra


def solicitudes_reabastecimiento_queryset():
    """Consulta pública de seguimiento para Almacén, siempre de solo lectura."""
    return SolicitudCompra.objects.filter(
        activo=True,
        origen=SolicitudCompra.Origen.REABASTECIMIENTO,
    ).select_related(
        "solicitada_por", "almacen_solicitante",
    ).prefetch_related(
        "partidas__producto", "partidas__revisada_por",
        "partidas__destinos__almacen_destino",
    )


def filtrar_solicitudes_reabastecimiento(queryset, *, busqueda="", estado="", fecha_desde=None,
                                          fecha_hasta=None):
    if busqueda:
        queryset = queryset.filter(
            Q(folio__icontains=busqueda)
            | Q(partidas__descripcion_snapshot__icontains=busqueda)
            | Q(partidas__producto__codigo__icontains=busqueda)
            | Q(partidas__producto__nombre__icontains=busqueda)
        ).distinct()
    if estado in SolicitudCompra.Estado.values:
        queryset = queryset.filter(estado=estado)
    if fecha_desde:
        queryset = queryset.filter(creado_en__date__gte=fecha_desde)
    if fecha_hasta:
        queryset = queryset.filter(creado_en__date__lte=fecha_hasta)
    return queryset
