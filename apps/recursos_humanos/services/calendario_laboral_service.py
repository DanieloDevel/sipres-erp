from django.db.models import Q

from apps.recursos_humanos.models import DiaNoLaborable


def obtener_dia_no_laborable_trabajador(trabajador, fecha):
    """Devuelve el día activo que exime específicamente al trabajador."""
    if not trabajador or not fecha:
        return None

    alcance_empresa = Q(empresa__isnull=True)
    if trabajador.empresa_id:
        alcance_empresa |= Q(empresa_id=trabajador.empresa_id)

    return (
        DiaNoLaborable.objects.filter(
            activo=True,
            fecha_inicio__lte=fecha,
            fecha_fin__gte=fecha,
        )
        .filter(alcance_empresa)
        .filter(
            Q(alcance=DiaNoLaborable.Alcance.GLOBAL)
            | Q(
                alcance=DiaNoLaborable.Alcance.TRABAJADORES,
                trabajadores=trabajador,
            )
        )
        .order_by("empresa", "fecha_inicio", "pk")
        .first()
    )


def es_no_laborable_para_trabajador(trabajador, fecha):
    return obtener_dia_no_laborable_trabajador(trabajador, fecha) is not None
