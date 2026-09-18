import unicodedata

from apps.recursos_humanos.models import Trabajador


def tecnicos_instaladores_activos():
    return (
        Trabajador.objects.select_related("area", "puesto")
        .filter(
            activo=True,
            fecha_baja__isnull=True,
            area__activa=True,
            area__nombre__iexact="Técnicos",
            puesto__activo=True,
            puesto__nombre__iexact="Operativo de área",
        )
        .exclude(
            estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        )
        .order_by("apellido_paterno", "apellido_materno", "nombre")
    )


def _normalizar_nombre(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "").strip().casefold())
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split())


def resolver_tecnico_instalador(trabajador_id=None, nombre=None):
    candidatos = tecnicos_instaladores_activos()
    if trabajador_id:
        return candidatos.filter(pk=trabajador_id).first()
    buscado = _normalizar_nombre(nombre)
    coincidencias = [t for t in candidatos if _normalizar_nombre(t.nombre_completo) == buscado]
    return coincidencias[0] if len(coincidencias) == 1 else None
