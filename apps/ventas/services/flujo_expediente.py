from django.core.exceptions import ValidationError

from apps.ventas.models import ExpedienteServicio
from apps.ventas.services.responsables import obtener_cotizadores_ventas


ESTADOS_LEVANTAMIENTO = {
    ExpedienteServicio.EstadoExpediente.SOLICITUD_RECIBIDA,
    ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
    ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO,
    ExpedienteServicio.EstadoExpediente.SITE_SURVEY_VALIDADO,
}


def validar_expediente_para_cotizar(expediente):
    """Requisitos comunes a ambas entradas de creación de cotizaciones."""
    if not expediente.activo or expediente.estado in {
        ExpedienteServicio.EstadoExpediente.CANCELADO,
        ExpedienteServicio.EstadoExpediente.CERRADO,
    }:
        raise ValidationError("El expediente está cerrado, cancelado o inactivo.")
    if expediente.requiere_site_survey or not expediente.site_survey_externo_id:
        raise ValidationError("Primero debe validarse el Site Survey del expediente.")
    if not obtener_cotizadores_ventas().filter(
        pk=expediente.cotizador_responsable_id
    ).exists():
        raise ValidationError("Asigna un cotizador responsable vigente al expediente.")


def marcar_expediente_cotizado(expediente):
    # Una cotización adicional no reinicia una operación o visita existente.
    if expediente.estado in ESTADOS_LEVANTAMIENTO | {
        ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        ExpedienteServicio.EstadoExpediente.COTIZADO,
    }:
        expediente.estado = ExpedienteServicio.EstadoExpediente.COTIZADO
        expediente.save(update_fields=["estado", "actualizado_en"])
