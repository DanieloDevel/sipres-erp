import hashlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.dateparse import parse_date, parse_time

from apps.recursos_humanos.services.instaladores_service import (
    resolver_persona_instaladora,
    resolver_tecnico_instalador,
)
from apps.ventas.models import (
    ExpedienteServicio,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
)


DEFAULT_MAX_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_DEPTH = 12
DEFAULT_MAX_PROPOSALS = 500


@dataclass(frozen=True)
class SiteSurveyLimits:
    max_bytes: int
    max_depth: int
    max_proposals: int


def limites_site_survey():
    return SiteSurveyLimits(
        max_bytes=int(getattr(settings, "SITE_SURVEY_IMPORT_MAX_BYTES", DEFAULT_MAX_BYTES)),
        max_depth=int(getattr(settings, "SITE_SURVEY_IMPORT_MAX_DEPTH", DEFAULT_MAX_DEPTH)),
        max_proposals=int(
            getattr(settings, "SITE_SURVEY_IMPORT_MAX_PROPOSALS", DEFAULT_MAX_PROPOSALS)
        ),
    )


def obtener_valor(data, *paths, default=""):
    for path in paths:
        actual = data
        for parte in path.split("."):
            if not isinstance(actual, dict):
                actual = None
                break
            actual = actual.get(parte)
        if actual not in (None, ""):
            return actual
    return default


def limpiar_decimal(valor):
    if valor in (None, ""):
        return None
    try:
        numero = Decimal(str(valor))
        return numero if numero.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _rechazar_constante_json(valor):
    raise ValueError("El JSON contiene un número no finito.")


def _float_json_finito(valor):
    numero = float(valor)
    if not math.isfinite(numero):
        raise ValueError("El JSON contiene un número no finito.")
    return numero


def cargar_json_site_survey(contenido):
    """Contrato JSON estricto; el llamador limita los bytes antes de leer."""
    return json.loads(contenido, parse_constant=_rechazar_constante_json,
                      parse_float=_float_json_finito)


def _profundidad_y_nodos(valor, *, max_depth, max_nodes):
    # Recorrido iterativo acotado: no descender en estructuras rechazadas.
    pendientes = [(valor, 1)]
    profundidad = nodos = 0
    while pendientes:
        actual, nivel = pendientes.pop()
        profundidad = max(profundidad, nivel)
        nodos += 1
        if nivel > max_depth or nodos > max_nodes:
            return profundidad, nodos
        hijos = actual.values() if isinstance(actual, dict) else actual if isinstance(actual, list) else ()
        if nodos + len(pendientes) + len(hijos) > max_nodes:
            return profundidad, max_nodes + 1
        pendientes.extend((hijo, nivel + 1) for hijo in hijos)
    return profundidad, nodos


def _contar_propuestas(valor):
    if isinstance(valor, list):
        return sum(_contar_propuestas(item) for item in valor)
    if not isinstance(valor, dict):
        return int(isinstance(valor, str) and bool(valor.strip()))
    descriptores = {
        "nombre", "concepto", "descripcion", "detalle", "material", "servicio", "texto", "item"
    }
    actual = 1 if any(valor.get(campo) not in (None, "") for campo in descriptores) else 0
    return actual + sum(_contar_propuestas(item) for item in valor.values())


def _validar_conceptos_estructurados(valor, errores, ruta="propuestas"):
    """Valida cantidades declaradas sin imponer un esquema al contrato flexible."""
    if isinstance(valor, list):
        for indice, item in enumerate(valor):
            _validar_conceptos_estructurados(item, errores, f"{ruta}.{indice}")
        return
    if not isinstance(valor, dict):
        return
    for clave_cantidad in ("cantidad", "qty"):
        if clave_cantidad in valor and valor[clave_cantidad] not in (None, ""):
            cantidad = limpiar_decimal(valor[clave_cantidad])
            if cantidad is None or cantidad <= 0:
                errores[f"{ruta}.{clave_cantidad}"] = "Debe ser una cantidad numérica mayor que cero."
    for clave_texto, limite in (
        ("nombre", 500), ("concepto", 500), ("descripcion", 2000),
        ("detalle", 2000), ("material", 500), ("servicio", 500),
        ("texto", 2000), ("item", 500), ("unidad", 80),
    ):
        if clave_texto in valor and valor[clave_texto] not in (None, ""):
            dato = valor[clave_texto]
            if not isinstance(dato, str):
                errores[f"{ruta}.{clave_texto}"] = "Debe ser texto."
            elif len(dato.strip()) > limite:
                errores[f"{ruta}.{clave_texto}"] = f"No puede exceder {limite} caracteres."
    for clave, item in valor.items():
        if isinstance(item, (dict, list)):
            _validar_conceptos_estructurados(item, errores, f"{ruta}.{clave}")


def _validar_texto(errores, payload, paths, etiqueta, max_length=None, obligatorio=False):
    valor = obtener_valor(payload, *paths)
    if obligatorio and valor in (None, ""):
        errores[etiqueta] = "Este campo es obligatorio."
        return valor
    if valor not in (None, "") and not isinstance(valor, str):
        errores[etiqueta] = "Debe ser texto."
        return valor
    if isinstance(valor, str) and max_length and len(valor.strip()) > max_length:
        errores[etiqueta] = f"No puede exceder {max_length} caracteres."
    return valor


def validar_payload_site_survey(payload, *, limits=None):
    limits = limits or limites_site_survey()
    errores = {}
    if not isinstance(payload, dict):
        return {"__root__": "El JSON debe contener un objeto en su nivel principal."}

    profundidad, nodos = _profundidad_y_nodos(
        payload, max_depth=limits.max_depth, max_nodes=limits.max_proposals * 30
    )
    if profundidad > limits.max_depth:
        errores["__root__"] = f"El JSON excede la profundidad máxima de {limits.max_depth} niveles."
    if nodos > limits.max_proposals * 30:
        errores["__root_size__"] = "El JSON contiene demasiados elementos para procesarse de forma segura."

    if errores:
        return errores

    _validar_texto(errores, payload, ("folio_externo",), "folio_externo", 80, True)
    _validar_texto(errores, payload, ("sistema_origen",), "sistema_origen", 120, True)
    _validar_texto(errores, payload, ("titulo_proyecto",), "titulo_proyecto", 255, True)
    _validar_texto(
        errores, payload, ("cliente_nombre", "cliente.nombre"), "cliente.nombre", 180, True
    )
    _validar_texto(
        errores, payload, ("cliente_direccion", "cliente.direccion"), "cliente.direccion", obligatorio=True
    )
    _validar_texto(errores, payload, ("cliente_telefono", "cliente.telefono"), "cliente.telefono", 50)
    _validar_texto(errores, payload, ("cliente_contacto", "cliente.contacto"), "cliente.contacto", 180)
    _validar_texto(errores, payload, ("ciudad", "cliente.ciudad"), "cliente.ciudad", 120)

    for contenedor in ("cliente", "control_tiempo", "ubicacion_gps", "personal", "levantamiento", "finalizacion"):
        if contenedor in payload and payload[contenedor] is not None and not isinstance(payload[contenedor], dict):
            errores[contenedor] = "Debe ser un objeto JSON."

    descripcion = _validar_texto(
        errores, payload, ("descripcion", "levantamiento.descripcion"), "levantamiento.descripcion"
    )
    lluvia = _validar_texto(
        errores, payload, ("lluvia_ideas", "levantamiento.lluvia_ideas"), "levantamiento.lluvia_ideas"
    )
    materiales = _validar_texto(
        errores,
        payload,
        ("materiales_sugeridos", "levantamiento.materiales_sugeridos"),
        "levantamiento.materiales_sugeridos",
    )
    servicios = _validar_texto(
        errores,
        payload,
        ("servicios_propuestos", "levantamiento.servicios_propuestos"),
        "levantamiento.servicios_propuestos",
    )
    propuestas = payload.get("propuestas") or []
    if propuestas and not isinstance(propuestas, (list, dict, str)):
        errores["propuestas"] = "Debe ser una lista, objeto o texto."
    if _contar_propuestas(propuestas) > limits.max_proposals:
        errores["propuestas"] = f"No puede contener más de {limits.max_proposals} conceptos."
    _validar_conceptos_estructurados(propuestas, errores)
    if not descripcion and not lluvia:
        errores["levantamiento.descripcion"] = "Debe enviarse una descripción técnica o lluvia de ideas."
    if not materiales and not servicios and not propuestas:
        errores["levantamiento.materiales_servicios"] = "Debe enviarse materiales, servicios o propuestas."

    fotos = payload.get("fotos") or []
    if fotos and not isinstance(fotos, list):
        errores["fotos"] = "Debe ser una lista."
    instaladores = obtener_valor(payload, "personal.instaladores", "instaladores", default=[])
    if instaladores and not isinstance(instaladores, list):
        errores["personal.instaladores"] = "Debe ser una lista."
    elif isinstance(instaladores, list):
        for indice, instalador in enumerate(instaladores):
            if not isinstance(instalador, (dict, str)):
                errores[f"personal.instaladores.{indice}"] = "Debe ser texto u objeto."
            elif isinstance(instalador, dict):
                nombre = instalador.get("nombre") or instalador.get("nombre_completo") or ""
                if nombre and (not isinstance(nombre, str) or len(nombre.strip()) > 255):
                    errores[f"personal.instaladores.{indice}.nombre"] = "Debe ser texto de hasta 255 caracteres."

    for campo, paths, parser in (
        ("fecha", ("fecha", "control_tiempo.fecha"), parse_date),
        ("hora_inicio", ("hora_inicio", "control_tiempo.hora_inicio"), parse_time),
        ("hora_fin", ("hora_fin", "control_tiempo.hora_fin"), parse_time),
    ):
        valor = obtener_valor(payload, *paths)
        if valor not in (None, ""):
            if not isinstance(valor, str):
                errores[campo] = "Debe enviarse como texto en formato ISO."
            else:
                try:
                    valido = parser(valor)
                except ValueError:
                    valido = None
                if valido is None:
                    errores[campo] = "El formato no es válido."

    for campo, paths, minimo, maximo in (
        ("lat", ("lat", "ubicacion_gps.lat"), Decimal("-90"), Decimal("90")),
        ("lng", ("lng", "ubicacion_gps.lng"), Decimal("-180"), Decimal("180")),
    ):
        valor = obtener_valor(payload, *paths)
        if valor not in (None, ""):
            decimal = limpiar_decimal(valor)
            if decimal is None or decimal < minimo or decimal > maximo:
                errores[campo] = f"Debe estar entre {minimo} y {maximo}."
    return errores


def huella_payload(payload):
    serializado = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serializado.encode("utf-8")).hexdigest()


def payloads_identicos(primero, segundo):
    return huella_payload(primero or {}) == huella_payload(segundo or {})


@transaction.atomic
def vincular_site_survey_a_expediente(
    *,
    site_survey,
    expediente,
    exigir_expediente_elegible=True,
    cotizador=None,
):
    """Vincula sin alterar el payload original y sincroniza el flujo del expediente.

    La fila de ambos documentos se bloquea para impedir que dos solicitudes asignen
    simultáneamente un mismo Site Survey a expedientes diferentes.
    """
    from apps.ventas.services.flujo_expediente import ESTADOS_LEVANTAMIENTO

    site_survey = SiteSurveyEntrada.objects.select_for_update().get(pk=site_survey.pk)
    expediente = (
        ExpedienteServicio.objects.select_for_update()
        .select_related("cliente")
        .get(pk=expediente.pk)
    )

    if not site_survey.activo:
        raise ValidationError("El Site Survey está inactivo y no puede vincularse.")
    if not expediente.activo:
        raise ValidationError("El expediente está inactivo y no puede recibir un Site Survey.")
    if exigir_expediente_elegible and (
        not expediente.requiere_site_survey
        or expediente.estado not in ESTADOS_LEVANTAMIENTO
    ):
        raise ValidationError(
            "El expediente ya no se encuentra en una etapa que permita recibir un Site Survey."
        )
    if site_survey.expediente_id and site_survey.expediente_id != expediente.pk:
        raise ValidationError(
            "El Site Survey ya está vinculado a otro expediente y no puede reasignarse."
        )

    expediente_anterior_id = site_survey.expediente_id
    cliente_anterior_id = site_survey.cliente_vinculado_id
    estado_expediente_anterior = expediente.estado
    campos_site_survey = []
    campos_expediente = []

    if site_survey.expediente_id != expediente.pk:
        site_survey.expediente = expediente
        campos_site_survey.append("expediente")
    if site_survey.cliente_vinculado_id != expediente.cliente_id:
        site_survey.cliente_vinculado = expediente.cliente
        campos_site_survey.append("cliente_vinculado")
    if campos_site_survey:
        site_survey.save(update_fields=[*campos_site_survey, "actualizado_en"])

    if expediente.estado in ESTADOS_LEVANTAMIENTO:
        if expediente.site_survey_externo_id != site_survey.folio_externo:
            expediente.site_survey_externo_id = site_survey.folio_externo
            campos_expediente.append("site_survey_externo_id")
        if expediente.site_survey_estado != "Recibido - pendiente de revisión":
            expediente.site_survey_estado = "Recibido - pendiente de revisión"
            campos_expediente.append("site_survey_estado")
        if expediente.estado != ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO:
            expediente.estado = ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO
            campos_expediente.append("estado")
        # El proveedor externo no puede sobrescribir una asignación vigente de Jefatura.
        if cotizador and expediente.cotizador_responsable_id is None:
            expediente.cotizador_responsable = cotizador
            campos_expediente.append("cotizador_responsable")
        if campos_expediente:
            expediente.save(update_fields=[*campos_expediente, "actualizado_en"])

    return {
        "site_survey": site_survey,
        "expediente": expediente,
        "expediente_anterior_id": expediente_anterior_id,
        "cliente_anterior_id": cliente_anterior_id,
        "estado_expediente_anterior": estado_expediente_anterior,
        "vinculo_cambiado": bool(campos_site_survey),
        "expediente_actualizado": bool(campos_expediente),
    }


def extraer_instaladores(payload):
    valores = obtener_valor(payload, "personal.instaladores", "instaladores", default=[])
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
        persona = resolver_persona_instaladora(None, nombre)
        trabajador = None
        if not persona:
            trabajador = resolver_tecnico_instalador(trabajador_id, nombre)
            persona = getattr(trabajador, "identidad_operativa", None) if trabajador else None
        if (persona or trabajador) and not nombre:
            nombre = (persona or trabajador).nombre_completo
        if nombre:
            resultado.append((persona, trabajador, nombre, identificador))
    return resultado


@transaction.atomic
def crear_site_survey_desde_payload(
    *, payload, origen, expediente=None, cotizacion=None, archivo_original=None
):
    fecha = obtener_valor(payload, "fecha", "control_tiempo.fecha")
    hora_inicio = obtener_valor(payload, "hora_inicio", "control_tiempo.hora_inicio")
    hora_fin = obtener_valor(payload, "hora_fin", "control_tiempo.hora_fin")
    site_survey = SiteSurveyEntrada.objects.create(
        origen=origen,
        sistema_origen=obtener_valor(payload, "sistema_origen"),
        folio_externo=obtener_valor(payload, "folio_externo"),
        titulo_proyecto=obtener_valor(payload, "titulo_proyecto"),
        cliente_nombre=obtener_valor(payload, "cliente_nombre", "cliente.nombre"),
        cliente_direccion=obtener_valor(payload, "cliente_direccion", "cliente.direccion"),
        cliente_telefono=obtener_valor(payload, "cliente_telefono", "cliente.telefono") or None,
        cliente_contacto=obtener_valor(payload, "cliente_contacto", "cliente.contacto") or None,
        ciudad=obtener_valor(payload, "ciudad", "cliente.ciudad") or None,
        fecha=parse_date(fecha) if fecha else None,
        hora_inicio=parse_time(hora_inicio) if hora_inicio else None,
        hora_fin=parse_time(hora_fin) if hora_fin else None,
        lat=limpiar_decimal(obtener_valor(payload, "lat", "ubicacion_gps.lat")),
        lng=limpiar_decimal(obtener_valor(payload, "lng", "ubicacion_gps.lng")),
        proyectista=obtener_valor(payload, "proyectista", "personal.proyectista") or None,
        tecnico_nombre=obtener_valor(payload, "tecnico_nombre", "personal.tecnico_nombre") or None,
        cotizador_nombre=obtener_valor(payload, "cotizador_nombre", "personal.cotizador_nombre") or None,
        lluvia_ideas=obtener_valor(payload, "lluvia_ideas", "levantamiento.lluvia_ideas") or None,
        descripcion=obtener_valor(payload, "descripcion", "levantamiento.descripcion") or None,
        materiales_sugeridos=obtener_valor(
            payload, "materiales_sugeridos", "levantamiento.materiales_sugeridos"
        ) or None,
        servicios_propuestos=obtener_valor(
            payload, "servicios_propuestos", "levantamiento.servicios_propuestos"
        ) or None,
        elaboro_proyectista=obtener_valor(
            payload, "elaboro_proyectista", "finalizacion.elaboro_proyectista"
        ) or None,
        elaboro_nombre=obtener_valor(payload, "elaboro_nombre", "finalizacion.elaboro_nombre") or None,
        fotos_json=payload.get("fotos") or [],
        propuestas_json=payload.get("propuestas") or [],
        datos_originales_json=payload,
        archivo_original=archivo_original,
        cliente_vinculado=expediente.cliente if expediente else None,
        expediente=expediente,
        cotizacion=cotizacion,
        estado=(
            SiteSurveyEntrada.Estado.COTIZACION_GENERADA
            if cotizacion else SiteSurveyEntrada.Estado.RECIBIDO
        ),
    )
    SiteSurveyInstaladorAsignado.objects.bulk_create(
        [
            SiteSurveyInstaladorAsignado(
                site_survey=site_survey,
                persona_operativa=persona,
                trabajador=persona.trabajador if persona and persona.trabajador_id else trabajador,
                nombre_snapshot=nombre,
                identificador_externo=identificador or None,
            )
            for persona, trabajador, nombre, identificador in extraer_instaladores(payload)
        ]
    )
    return site_survey
