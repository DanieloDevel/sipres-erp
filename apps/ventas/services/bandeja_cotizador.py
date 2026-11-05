"""Alcance de trabajo de Ventas: asignación, creación y supervisión.

No sustituye los permisos por módulo; se aplica además de ellos.
"""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.db.models import Q

from apps.sistema.models import RolSistema
from apps.sistema.services.permisos_service import (
    obtener_perfil_usuario,
    roles_efectivos_perfil,
    usuario_tiene_permiso,
)
from apps.ventas.models import Cotizacion, CotizacionDetalle, ExpedienteServicio


def es_coordinacion_ventas(usuario):
    """Coordinación comercial derivada de la jerarquía efectiva, no de usuarios."""
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return False
    if usuario.is_superuser:
        return True
    perfil = obtener_perfil_usuario(usuario)
    return any(
        rol.area == RolSistema.AreaSistema.VENTAS
        and rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
        for rol in roles_efectivos_perfil(perfil)
    )


def es_jefatura_ventas(usuario):
    """Alias histórico conservado para consumidores existentes."""
    return es_coordinacion_ventas(usuario)


def puede_gestionar_site_surveys(usuario):
    """Permiso puntual de recepción y reparto; NO implica jefatura de Ventas."""
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return False
    if es_coordinacion_ventas(usuario):
        return True
    return bool(
        usuario_tiene_permiso(usuario, "VENTAS", "ver")
        and usuario.has_perm("ventas.gestionar_site_surveys")
    )


def cotizaciones_alcance(usuario, queryset=None):
    queryset = queryset if queryset is not None else Cotizacion.objects.all()
    if es_jefatura_ventas(usuario):
        return queryset
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return queryset.none()
    # El creador conserva seguimiento de su serie aunque coordinación reasigne
    # el expediente o se hayan producido versiones posteriores.
    series_creadas = Cotizacion.objects.filter(
        creada_por=usuario, activo=True
    ).exclude(consecutivo__isnull=True).values("consecutivo")
    return queryset.filter(
        Q(expediente__cotizador_responsable=usuario)
        | Q(creada_por=usuario)
        | Q(consecutivo__in=series_creadas)
    )


def puede_ver_expediente_cotizador(usuario, expediente):
    if es_jefatura_ventas(usuario):
        return True
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return False
    return (
        expediente.cotizador_responsable_id == usuario.pk
        or expediente.cotizaciones.filter(creada_por=usuario, activo=True).exists()
    )


def proteger_cotizacion_trabajo(vista, *, tipo="cotizacion"):
    """Protección adicional sobre las rutas comerciales de trabajo propio.

    No se envuelve la consulta transversal ni las etapas de revisión de otras áreas.
    """
    @wraps(vista)
    def protegida(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return vista(request, *args, **kwargs)  # login_required original
        pk = kwargs.get("pk")
        if tipo == "pdf":
            from apps.sistema.services.permisos_service import usuario_tiene_permiso
            if usuario_tiene_permiso(request.user, "PROYECTOS", "ver") or usuario_tiene_permiso(request.user, "DIRECCION", "ver"):
                return vista(request, *args, **kwargs)
        if tipo == "detalle":
            cotizacion_id = CotizacionDetalle.objects.filter(pk=pk).values_list(
                "cotizacion_id", flat=True
            ).first()
            permitido = bool(cotizacion_id and cotizaciones_alcance(
                request.user, Cotizacion.objects.filter(pk=cotizacion_id)
            ).exists())
        elif tipo == "versiones":
            permitido = cotizaciones_alcance(
                request.user, Cotizacion.objects.filter(
                    consecutivo=kwargs.get("consecutivo"), activo=True
                )
            ).exists()
        else:
            permitido = cotizaciones_alcance(
                request.user, Cotizacion.objects.filter(pk=pk, activo=True)
            ).exists()
        if not permitido:
            raise PermissionDenied("La cotización no pertenece a tu bandeja de trabajo.")
        return vista(request, *args, **kwargs)
    return protegida


def proteger_site_survey_trabajo(vista):
    from apps.ventas.models import SiteSurveyEntrada

    @wraps(vista)
    def protegida(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return vista(request, *args, **kwargs)
        if not es_coordinacion_ventas(request.user):
            survey = SiteSurveyEntrada.objects.select_related("expediente").filter(
                pk=kwargs.get("pk"), activo=True
            ).first()
            es_gestor = puede_gestionar_site_surveys(request.user)
            propio = bool(
                survey and (
                    puede_ver_expediente_cotizador(request.user, survey.expediente)
                    if survey.expediente_id
                    else survey.cotizador_asignado_id == request.user.pk
                )
            )
            # El gestor prepara levantamientos SIN expediente hasta asignarlos al
            # crear uno. Un permiso de reparto NO habilita cotizar ni modificar
            # expedientes de terceros después de su distribución.
            preparacion = {
                "site_survey_marcar_revisado", "site_survey_registrar_cliente",
                "site_survey_vincular_cliente", "site_survey_crear_expediente",
            }
            preparable = bool(
                survey and es_gestor and survey.expediente_id is None
                and survey.estado != SiteSurveyEntrada.Estado.DESCARTADO
                and vista.__name__ in preparacion
            )
            consulta = bool(
                survey and es_gestor and vista.__name__ == "site_survey_detail"
                and request.method in {"GET", "HEAD"}
            )
            if not (propio or preparable or consulta):
                raise PermissionDenied("El Site Survey no pertenece a tus trabajos ni a tu bandeja de preparación.")
        return vista(request, *args, **kwargs)
    return protegida
