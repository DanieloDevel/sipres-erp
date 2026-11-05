from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.sistema.services.auditoria_ventas import registrar_evento_ventas
from apps.ventas.models import SiteSurveyEntrada
from apps.ventas.services.bandeja_cotizador import puede_gestionar_site_surveys
from apps.ventas.services.responsables import obtener_cotizadores_ventas


@dataclass(frozen=True)
class ResultadoAsignacionSiteSurvey:
    site_survey: SiteSurveyEntrada
    cambiado: bool
    cotizador_anterior_id: int | None


@transaction.atomic
def asignar_cotizador_site_survey(*, site_survey_id, cotizador_id, actor, comentario=""):
    if not puede_gestionar_site_surveys(actor):
        raise PermissionDenied("Solo la coordinación de Ventas puede asignar Site Surveys.")

    comentario = str(comentario or "").strip()
    if len(comentario) > 500:
        raise ValidationError("El comentario no puede exceder 500 caracteres.")

    site_survey = (
        SiteSurveyEntrada.objects.select_for_update()
        .select_related("cotizador_asignado", "expediente")
        .filter(pk=site_survey_id, activo=True)
        .first()
    )
    if not site_survey:
        raise ValidationError("El Site Survey no existe o ya no está activo.")
    if site_survey.estado == SiteSurveyEntrada.Estado.DESCARTADO:
        raise ValidationError("No se puede asignar un Site Survey descartado.")

    cotizador = obtener_cotizadores_ventas().filter(pk=cotizador_id).first()
    if not cotizador:
        raise ValidationError("Selecciona un cotizador de Ventas activo y autorizado.")

    anterior_id = site_survey.cotizador_asignado_id
    if anterior_id == cotizador.pk:
        return ResultadoAsignacionSiteSurvey(site_survey, False, anterior_id)

    momento = timezone.now()
    site_survey.cotizador_asignado = cotizador
    site_survey.asignado_por = actor
    site_survey.asignado_en = momento
    site_survey.comentario_asignacion = comentario
    site_survey.save(update_fields=[
        "cotizador_asignado", "asignado_por", "asignado_en",
        "comentario_asignacion", "actualizado_en",
    ])

    registrar_evento_ventas(
        accion="SITE_SURVEY_COTIZADOR_ASIGNADO",
        descripcion=(
            f"Se {'reasignó' if anterior_id else 'asignó'} el Site Survey "
            f"{site_survey.folio_externo} a un cotizador de Ventas."
        ),
        actor=actor,
        expediente=site_survey.expediente,
        entidad_tipo="ventas.SiteSurveyEntrada",
        entidad_id=site_survey.pk,
        entidad_etiqueta=site_survey.folio_externo,
        documento_referencia=site_survey.folio_externo,
        antes={"atributos": {"cotizador_id": anterior_id}},
        despues={"atributos": {"cotizador_id": cotizador.pk}},
        referencias={
            "site_survey_id": site_survey.pk,
            "cotizador_anterior_id": anterior_id,
            "cotizador_nuevo_id": cotizador.pk,
        },
        metadatos={"tipo_asignacion": "REASIGNACION" if anterior_id else "ASIGNACION"},
    )
    return ResultadoAsignacionSiteSurvey(site_survey, True, anterior_id)
