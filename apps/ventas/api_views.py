import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import ExpedienteServicio, SiteSurveyEntrada, SiteSurveyInstaladorAsignado
from apps.recursos_humanos.services.instaladores_service import resolver_tecnico_instalador
from apps.ventas.services.responsables import resolver_cotizador_por_nombre
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo


def obtener_valor(data, *paths, default=""):
    for path in paths:
        actual = data

        for parte in path.split("."):
            if not isinstance(actual, dict):
                actual = None
                break

            actual = actual.get(parte)

        if actual not in [None, ""]:
            return actual

    return default


def limpiar_decimal(valor):
    if valor in [None, ""]:
        return None

    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return None


def extraer_instaladores(payload):
    personal = payload.get("personal") or {}
    valores = personal.get("instaladores") or payload.get("instaladores") or []
    if not valores:
        legado = obtener_valor(payload, "tecnico_nombre", "personal.tecnico_nombre")
        valores = [legado] if legado else []
    resultado = []
    for valor in valores:
        if isinstance(valor, dict):
            nombre = str(valor.get("nombre") or valor.get("nombre_completo") or "").strip()
            trabajador_id = valor.get("trabajador_id") or valor.get("id")
            identificador = valor.get("identificador_externo") or valor.get("external_id")
        else:
            nombre = str(valor or "").strip()
            trabajador_id = None
            identificador = None
        trabajador = resolver_tecnico_instalador(trabajador_id, nombre)
        if trabajador and not nombre:
            nombre = trabajador.nombre_completo
        if nombre:
            resultado.append((trabajador, nombre, identificador))
    return resultado


def validar_api_key(request):
    token_recibido = request.headers.get("X-SIPRES-API-KEY", "").strip()
    token_configurado = getattr(settings, "SITE_SURVEY_API_KEY", "").strip()

    if not token_configurado:
        return False

    return token_recibido == token_configurado


def validar_payload_site_survey(payload):
    errores = {}

    titulo = obtener_valor(payload, "titulo_proyecto")
    cliente_nombre = obtener_valor(payload, "cliente_nombre", "cliente.nombre")
    cliente_direccion = obtener_valor(payload, "cliente_direccion", "cliente.direccion")
    folio_externo = obtener_valor(payload, "folio_externo")
    sistema_origen = obtener_valor(payload, "sistema_origen")
    descripcion = obtener_valor(payload, "descripcion", "levantamiento.descripcion")
    lluvia_ideas = obtener_valor(payload, "lluvia_ideas", "levantamiento.lluvia_ideas")
    materiales = obtener_valor(
        payload,
        "materiales_sugeridos",
        "levantamiento.materiales_sugeridos",
    )
    servicios = obtener_valor(
        payload,
        "servicios_propuestos",
        "levantamiento.servicios_propuestos",
    )
    propuestas = payload.get("propuestas") or []

    if not folio_externo:
        errores["folio_externo"] = "Este campo es obligatorio."

    if not sistema_origen:
        errores["sistema_origen"] = "Este campo es obligatorio."

    if not titulo:
        errores["titulo_proyecto"] = "Este campo es obligatorio."

    if not cliente_nombre:
        errores["cliente.nombre"] = "Este campo es obligatorio."

    if not cliente_direccion:
        errores["cliente.direccion"] = "Este campo es obligatorio."

    if not descripcion and not lluvia_ideas:
        errores["levantamiento.descripcion"] = (
            "Debe enviarse una descripción técnica o lluvia de ideas."
        )

    if not materiales and not servicios and not propuestas:
        errores["levantamiento.materiales_servicios"] = (
            "Debe enviarse materiales, servicios o propuestas."
        )

    return errores


@csrf_exempt
@require_POST
def recibir_site_survey_api(request):
    if not validar_api_key(request):
        return JsonResponse(
            {
                "ok": False,
                "message": "Token de integración inválido.",
            },
            status=401,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse(
            {
                "ok": False,
                "message": "JSON inválido.",
            },
            status=400,
        )

    errores = validar_payload_site_survey(payload)

    if errores:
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

    cliente = payload.get("cliente") or {}
    control_tiempo = payload.get("control_tiempo") or {}
    ubicacion_gps = payload.get("ubicacion_gps") or {}
    personal = payload.get("personal") or {}
    levantamiento = payload.get("levantamiento") or {}
    finalizacion = payload.get("finalizacion") or {}

    fecha_valor = obtener_valor(payload, "fecha", "control_tiempo.fecha")
    hora_inicio_valor = obtener_valor(payload, "hora_inicio", "control_tiempo.hora_inicio")
    hora_fin_valor = obtener_valor(payload, "hora_fin", "control_tiempo.hora_fin")

    try:
        with transaction.atomic():
            site_survey = SiteSurveyEntrada.objects.create(
                origen=SiteSurveyEntrada.Origen.API,
                sistema_origen=sistema_origen,
                folio_externo=folio_externo,
                titulo_proyecto=obtener_valor(payload, "titulo_proyecto"),

                cliente_nombre=obtener_valor(
                    payload,
                    "cliente_nombre",
                    "cliente.nombre",
                ),
                cliente_direccion=obtener_valor(
                    payload,
                    "cliente_direccion",
                    "cliente.direccion",
                ),
                cliente_telefono=obtener_valor(
                    payload,
                    "cliente_telefono",
                    "cliente.telefono",
                ),
                cliente_contacto=obtener_valor(
                    payload,
                    "cliente_contacto",
                    "cliente.contacto",
                ),
                ciudad=obtener_valor(
                    payload,
                    "ciudad",
                    "cliente.ciudad",
                ),

                fecha=parse_date(str(fecha_valor)) if fecha_valor else None,
                hora_inicio=parse_time(str(hora_inicio_valor)) if hora_inicio_valor else None,
                hora_fin=parse_time(str(hora_fin_valor)) if hora_fin_valor else None,

                lat=limpiar_decimal(
                    obtener_valor(payload, "lat", "ubicacion_gps.lat")
                ),
                lng=limpiar_decimal(
                    obtener_valor(payload, "lng", "ubicacion_gps.lng")
                ),

                proyectista=obtener_valor(
                    payload,
                    "proyectista",
                    "personal.proyectista",
                ),
                tecnico_nombre=obtener_valor(
                    payload,
                    "tecnico_nombre",
                    "personal.tecnico_nombre",
                ),
                cotizador_nombre=obtener_valor(
                    payload,
                    "cotizador_nombre",
                    "personal.cotizador_nombre",
                ),

                lluvia_ideas=obtener_valor(
                    payload,
                    "lluvia_ideas",
                    "levantamiento.lluvia_ideas",
                ),
                descripcion=obtener_valor(
                    payload,
                    "descripcion",
                    "levantamiento.descripcion",
                ),
                materiales_sugeridos=obtener_valor(
                    payload,
                    "materiales_sugeridos",
                    "levantamiento.materiales_sugeridos",
                ),
                servicios_propuestos=obtener_valor(
                    payload,
                    "servicios_propuestos",
                    "levantamiento.servicios_propuestos",
                ),

                elaboro_proyectista=obtener_valor(
                    payload,
                    "elaboro_proyectista",
                    "finalizacion.elaboro_proyectista",
                ),
                elaboro_nombre=obtener_valor(
                    payload,
                    "elaboro_nombre",
                    "finalizacion.elaboro_nombre",
                ),

                fotos_json=payload.get("fotos") or [],
                propuestas_json=payload.get("propuestas") or [],
                datos_originales_json=payload,
                cliente_vinculado=expediente.cliente if expediente else None,
                expediente=expediente,
                estado=SiteSurveyEntrada.Estado.RECIBIDO,
            )
            for trabajador, nombre, identificador in extraer_instaladores(payload):
                SiteSurveyInstaladorAsignado.objects.create(
                    site_survey=site_survey,
                    trabajador=trabajador,
                    nombre_snapshot=nombre,
                    identificador_externo=identificador or None,
                )

            if expediente:
                from .services.flujo_expediente import ESTADOS_LEVANTAMIENTO
                expediente = ExpedienteServicio.objects.select_for_update().get(pk=expediente.pk)
            if expediente and expediente.estado in ESTADOS_LEVANTAMIENTO:
                cotizador = resolver_cotizador_por_nombre(
                    obtener_valor(payload, "cotizador_nombre", "personal.cotizador_nombre")
                )
                expediente.site_survey_externo_id = site_survey.folio_externo
                expediente.site_survey_estado = "Recibido - pendiente de revisión"
                expediente.estado = ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO
                if cotizador:
                    expediente.cotizador_responsable = cotizador
                expediente.save(update_fields=[
                    "site_survey_externo_id",
                    "site_survey_estado",
                    "estado",
                    "cotizador_responsable",
                    "actualizado_en",
                ])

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
