from django.core.exceptions import RequestDataTooBig
from django.http.request import UnreadablePostError
from django.conf import settings
from django.utils.crypto import constant_time_compare
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import ExpedienteServicio, SiteSurveyEntrada
from apps.ventas.services.site_survey_ingestion import (
    cargar_json_site_survey,
    limites_site_survey,
    crear_site_survey_desde_payload,
    obtener_valor,
    validar_payload_site_survey as validar_payload_compartido,
    vincular_site_survey_a_expediente,
)
from apps.ventas.services.responsables import resolver_cotizador_por_nombre
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo
from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.sistema.services.auditoria_ventas import (
    estado_expediente,
    registrar_evento_ventas,
)


def _auditar_rechazo_site_survey(motivo):
    registrar_evento_operativo(
        modulo="VENTAS", accion="OPERACION_VENTAS_RECHAZADA",
        resultado=EventoOperativo.Resultado.RECHAZADO,
        descripcion="Se rechazó una recepción de Site Survey por API.",
        entidad_tipo="ventas.SiteSurveyEntrada", actor_tipo=EventoOperativo.ActorTipo.API,
        actor_identificador="Integración Site Survey", origen=EventoOperativo.Origen.API,
        metadatos={"operacion": "RECIBIR_SITE_SURVEY", "motivo": motivo},
    )


def validar_api_key(request):
    token_recibido = request.headers.get("X-SIPRES-API-KEY", "").strip()
    token_configurado = getattr(settings, "SITE_SURVEY_API_KEY", "").strip()

    if not getattr(settings, "SIPRES_EXTERNAL_INTEGRATIONS_ENABLED", False):
        return False
    if not token_configurado or token_configurado.upper() == "CAMBIAR_TOKEN_SITE_SURVEY_LOCAL":
        return False

    return constant_time_compare(token_recibido, token_configurado)


def validar_payload_site_survey(payload):
    return validar_payload_compartido(payload)


@csrf_exempt
@require_POST
def recibir_site_survey_api(request):
    if not validar_api_key(request):
        _auditar_rechazo_site_survey("AUTENTICACION_INVALIDA")
        return JsonResponse(
            {
                "ok": False,
                "message": "Token de integración inválido.",
            },
            status=401,
        )

    limite = limites_site_survey().max_bytes
    try:
        # Leer como máximo el límite más un byte, incluso sin Content-Length.
        longitud = request.META.get("CONTENT_LENGTH")
        if longitud and int(longitud) > limite:
            raise RequestDataTooBig()
        contenido = request.read(limite + 1)
        if len(contenido) > limite:
            raise RequestDataTooBig()
        payload = cargar_json_site_survey(contenido.decode("utf-8"))
    except RequestDataTooBig:
        _auditar_rechazo_site_survey("TAMANO_EXCEDIDO")
        return JsonResponse({"ok": False, "message": "El JSON excede el tamaño permitido."}, status=413)
    except (ValueError, RecursionError, UnreadablePostError):
        _auditar_rechazo_site_survey("JSON_INVALIDO")
        return JsonResponse({"ok": False, "message": "JSON inválido."}, status=400)

    errores = validar_payload_site_survey(payload)

    if errores:
        _auditar_rechazo_site_survey("ESTRUCTURA_INVALIDA")
        return JsonResponse(
            {
                "ok": False,
                "message": "Datos incompletos.",
                "errors": errores,
            },
            status=400,
        )

    folio_externo = obtener_valor(payload, "folio_externo")
    sistema_origen = obtener_valor(payload, "sistema_origen")
    expediente_folio = obtener_valor(
        payload, "expediente_sipres_folio", "solicitud_sipres_folio"
    )
    expediente = None

    if expediente_folio:
        expediente = ExpedienteServicio.objects.filter(
            folio=expediente_folio,
            activo=True,
        ).first()
        if not expediente:
            return JsonResponse(
                {
                    "ok": False,
                    "message": "El expediente indicado no existe en SiPREs.",
                    "errors": {"expediente_sipres_folio": "Folio no encontrado."},
                },
                status=400,
            )

    existente = SiteSurveyEntrada.objects.filter(
        sistema_origen=sistema_origen,
        folio_externo=folio_externo,
    ).first()

    if existente:
        return JsonResponse(
            {
                "ok": True,
                "message": "El Site Survey ya había sido recibido.",
                "site_survey_id": existente.pk,
                "folio_externo": existente.folio_externo,
                "estado": existente.estado,
            },
            status=200,
        )

    try:
        with transaction.atomic():
            estado_expediente_anterior = estado_expediente(expediente) if expediente else None
            site_survey = crear_site_survey_desde_payload(
                payload=payload,
                origen=SiteSurveyEntrada.Origen.API,
            )

            if expediente:
                expediente = ExpedienteServicio.objects.select_for_update().get(pk=expediente.pk)
                cotizador = resolver_cotizador_por_nombre(
                    obtener_valor(payload, "cotizador_nombre", "personal.cotizador_nombre")
                )
                resultado_vinculacion = vincular_site_survey_a_expediente(
                    site_survey=site_survey,
                    expediente=expediente,
                    exigir_expediente_elegible=False,
                    cotizador=cotizador if expediente.cotizador_responsable_id is None else None,
                )
                site_survey = resultado_vinculacion["site_survey"]
                expediente = resultado_vinculacion["expediente"]
            registrar_evento_ventas(
                accion="SITE_SURVEY_RECIBIDO",
                descripcion=f"Se recibió el Site Survey {site_survey.folio_externo} por API.",
                actor_tipo=EventoOperativo.ActorTipo.API,
                actor_identificador=site_survey.sistema_origen,
                origen=EventoOperativo.Origen.API,
                entidad_tipo="ventas.SiteSurveyEntrada", entidad_id=site_survey.pk,
                entidad_etiqueta=site_survey.folio_externo,
                documento_referencia=site_survey.folio_externo,
                expediente=expediente,
                despues={"estado": {"codigo": site_survey.estado}},
                referencias={"site_survey_id": site_survey.pk},
                metadatos={"sistema_origen": site_survey.sistema_origen, "folio_externo": site_survey.folio_externo},
                clave_deduplicacion=f"ventas:site-survey:{site_survey.sistema_origen}:{site_survey.folio_externo}:recibido",
            )
            if expediente and estado_expediente_anterior != estado_expediente(expediente):
                registrar_evento_ventas(
                    accion="EXPEDIENTE_ESTADO_CAMBIADO",
                    descripcion="El expediente cambió de estado al recibir el Site Survey.",
                    actor_tipo=EventoOperativo.ActorTipo.API,
                    actor_identificador=site_survey.sistema_origen,
                    origen=EventoOperativo.Origen.API,
                    entidad_tipo="ventas.ExpedienteServicio", entidad_id=expediente.pk,
                    entidad_etiqueta=expediente.folio, expediente=expediente,
                    antes={"estado": estado_expediente_anterior},
                    despues={"estado": estado_expediente(expediente)},
                    referencias={"site_survey_id": site_survey.pk},
                    metadatos={"causa": "SITE_SURVEY_RECIBIDO"},
                )

    except IntegrityError:
        existente = SiteSurveyEntrada.objects.filter(
            sistema_origen=sistema_origen,
            folio_externo=folio_externo,
        ).first()

        if existente:
            return JsonResponse(
                {
                    "ok": True,
                    "message": "El Site Survey ya había sido recibido.",
                    "site_survey_id": existente.pk,
                    "folio_externo": existente.folio_externo,
                    "estado": existente.estado,
                },
                status=200,
            )

        return JsonResponse(
            {
                "ok": False,
                "message": "No se pudo guardar el Site Survey.",
            },
            status=500,
        )

    notificar_evento_flujo(
        evento="SITE_SURVEY_RECIBIDO",
        referencia_id=site_survey.pk,
        titulo="Nuevo Site Survey recibido",
        mensaje=(
            f"{site_survey.folio_externo} · {site_survey.cliente_nombre} · "
            f"{site_survey.titulo_proyecto}"
        ),
        modulo_origen="SITE SURVEY",
        modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        url_destino=f"/ventas/site-surveys/{site_survey.pk}/?embed=1",
        tab_id=f"site-survey-{site_survey.pk}",
        tab_title="Ventas - Site Survey",
        tab_icon="bi-clipboard-data",
    )

    return JsonResponse(
        {
            "ok": True,
            "message": "Site Survey recibido correctamente.",
            "site_survey_id": site_survey.pk,
            "folio_externo": site_survey.folio_externo,
            "estado": site_survey.estado,
        },
        status=201,
    )
