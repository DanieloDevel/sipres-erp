"""API central para registrar eventos operativos de SiPREs.

Contrato:

* cada acción que adjunte ``antes``, ``despues``, ``referencias`` o
  ``metadatos`` debe registrar previamente una política de campos permitidos;
* el servicio solo inserta. Nunca actualiza ni elimina eventos;
* los éxitos críticos deben llamarlo dentro de la misma ``transaction.atomic``
  de la operación; los errores deben registrarse desde una transacción nueva,
  después del rollback de la operación original;
* si ``auditoria_obligatoria`` es ``False``, un error de auditoría se devuelve
  al llamador sin ocultar su excepción original mediante
  ``registrar_evento_no_bloqueante``.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
import re
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Model
from django.utils import timezone

from apps.sistema.auditoria_contexto import obtener_contexto_auditoria
from apps.sistema.models import EventoOperativo


class ErrorAuditoriaOperativa(ValidationError):
    pass


class EventoDuplicadoIncompatible(ErrorAuditoriaOperativa):
    pass


@dataclass(frozen=True)
class PoliticaEvento:
    antes: frozenset[str] = field(default_factory=frozenset)
    despues: frozenset[str] = field(default_factory=frozenset)
    referencias: frozenset[str] = field(default_factory=frozenset)
    metadatos: frozenset[str] = field(default_factory=frozenset)
    anidados: dict = field(default_factory=dict)


_POLITICAS_EVENTOS = {}
_CODIGO_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,99}$")
_CLAVES_SENSIBLES = {
    "password", "contrasena", "contraseña", "secret", "secreto", "token",
    "cookie", "authorization", "api_key", "apikey", "session", "hash",
    "clave_privada", "private_key", "cvv", "nip", "firma_binaria",
    "archivo", "binario", "payload_completo", "site_survey_payload",
}
_MAX_PROFUNDIDAD = 4
_MAX_ELEMENTOS = 60
_MAX_TEXTO = 2000


def registrar_politica_evento(accion, *, antes=(), despues=(), referencias=(),
                              metadatos=(), anidados=None):
    """Declara los campos JSON admitidos para una acción de negocio."""
    accion = _codigo(accion, "acción")
    esquemas = {}
    for seccion, contenedores in (anidados or {}).items():
        if seccion not in {"antes", "despues", "referencias", "metadatos"}:
            raise ErrorAuditoriaOperativa("La sección anidada de auditoría no es válida.")
        esquemas[seccion] = {
            str(contenedor): (
                "__CODIGOS_MODULO__"
                if campos == "__CODIGOS_MODULO__"
                else frozenset(campos)
            )
            for contenedor, campos in contenedores.items()
        }
    politica = PoliticaEvento(
        frozenset(antes), frozenset(despues), frozenset(referencias),
        frozenset(metadatos), esquemas,
    )
    anterior = _POLITICAS_EVENTOS.get(accion)
    if anterior and anterior != politica:
        raise ErrorAuditoriaOperativa(
            f"La política de auditoría de {accion} ya fue definida de otra forma."
        )
    _POLITICAS_EVENTOS[accion] = politica
    return politica


def _codigo(valor, etiqueta):
    valor = str(valor or "").strip().upper()
    if not _CODIGO_RE.fullmatch(valor):
        raise ErrorAuditoriaOperativa(f"El código de {etiqueta} no es válido.")
    return valor


def _clave_segura(clave):
    normalizada = str(clave).strip().lower().replace("-", "_")
    return not any(
        sensible in normalizada for sensible in _CLAVES_SENSIBLES
    )


def _valor_json_seguro(valor, *, profundidad=0):
    if profundidad > _MAX_PROFUNDIDAD:
        raise ErrorAuditoriaOperativa("La estructura de auditoría es demasiado profunda.")
    if valor is None or isinstance(valor, (bool, int, float)):
        return valor
    if isinstance(valor, (Decimal, uuid.UUID, date, datetime)):
        return str(valor)
    if isinstance(valor, str):
        if len(valor) > _MAX_TEXTO:
            raise ErrorAuditoriaOperativa("Un texto de auditoría excede el límite permitido.")
        return valor
    if isinstance(valor, Model) or isinstance(valor, (bytes, bytearray, memoryview)):
        raise ErrorAuditoriaOperativa("La auditoría no admite objetos ni datos binarios.")
    if isinstance(valor, (list, tuple)):
        if len(valor) > _MAX_ELEMENTOS:
            raise ErrorAuditoriaOperativa("La lista de auditoría es demasiado grande.")
        return [
            _valor_json_seguro(item, profundidad=profundidad + 1)
            for item in valor
        ]
    if isinstance(valor, dict):
        if len(valor) > _MAX_ELEMENTOS:
            raise ErrorAuditoriaOperativa("El objeto de auditoría es demasiado grande.")
        salida = {}
        for clave, item in valor.items():
            if not isinstance(clave, str) or not _clave_segura(clave):
                raise ErrorAuditoriaOperativa(
                    "La estructura contiene una clave sensible o no válida."
                )
            salida[clave] = _valor_json_seguro(item, profundidad=profundidad + 1)
        return salida
    raise ErrorAuditoriaOperativa("El tipo de dato no está permitido en auditoría.")


def _validar_contenedor_anidado(accion, seccion, contenedor, valor, esquema):
    if not isinstance(valor, dict):
        return _valor_json_seguro(valor)
    if esquema == "__CODIGOS_MODULO__":
        for clave, facultades in valor.items():
            if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,49}", str(clave)):
                raise ErrorAuditoriaOperativa(
                    f"{seccion}.{contenedor} contiene un módulo no válido para {accion}."
                )
            if not isinstance(facultades, (list, tuple)) or any(
                str(item) not in {
                    "ver", "crear", "editar", "eliminar", "autorizar", "enviar",
                    "registrar_entrada_manual", "registrar_pago", "ver_logs_operativos",
                    "administrar_folios",
                    "administrar_emisores", "administrar_configuracion_fiscal",
                    "crear_prefactura", "editar_prefactura",
                    "consultar_todas_prefacturas", "reasignar_prefactura",
                    "confirmar_envio_prefactura",
                    "registrar_aceptacion_prefactura",
                }
                for item in facultades
            ):
                raise ErrorAuditoriaOperativa(
                    f"{seccion}.{contenedor} contiene facultades no autorizadas para {accion}."
                )
        return _valor_json_seguro(valor)
    no_permitidos = set(valor) - set(esquema or ())
    if no_permitidos:
        raise ErrorAuditoriaOperativa(
            f"{seccion}.{contenedor} contiene campos no autorizados para {accion}: "
            + ", ".join(sorted(no_permitidos))
        )
    return _valor_json_seguro(valor)


def _sanitizar_seccion(accion, nombre, valor):
    valor = valor or {}
    if not isinstance(valor, dict):
        raise ErrorAuditoriaOperativa(f"{nombre} debe ser un objeto JSON.")
    politica = _POLITICAS_EVENTOS.get(accion, PoliticaEvento())
    permitidos = getattr(politica, nombre)
    no_permitidos = set(valor) - permitidos
    if no_permitidos:
        raise ErrorAuditoriaOperativa(
            f"{nombre} contiene campos no autorizados para {accion}: "
            + ", ".join(sorted(no_permitidos))
        )
    esquemas = politica.anidados.get(nombre, {})
    salida = {}
    for clave, item in valor.items():
        if isinstance(item, dict):
            if clave not in esquemas:
                raise ErrorAuditoriaOperativa(
                    f"{nombre}.{clave} no tiene una política anidada para {accion}."
                )
            salida[clave] = _validar_contenedor_anidado(
                accion, nombre, clave, item, esquemas[clave]
            )
        else:
            salida[clave] = _valor_json_seguro(item)
    return salida


def _uuid(valor, etiqueta):
    try:
        return valor if isinstance(valor, uuid.UUID) else uuid.UUID(str(valor))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ErrorAuditoriaOperativa(f"{etiqueta} no es un UUID válido.") from exc


def _datos_actor(actor, actor_tipo, actor_identificador, actor_nombre):
    if actor is not None:
        if not getattr(actor, "is_authenticated", False):
            raise ErrorAuditoriaOperativa("El actor humano debe estar autenticado.")
        return (
            actor,
            EventoOperativo.ActorTipo.USUARIO,
            actor.get_username()[:150],
            actor.get_full_name()[:300],
        )
    actor_tipo = actor_tipo or EventoOperativo.ActorTipo.SISTEMA
    if actor_tipo not in EventoOperativo.ActorTipo.values:
        raise ErrorAuditoriaOperativa("El tipo de actor no es válido.")
    identificador = (actor_identificador or (
        "API" if actor_tipo == EventoOperativo.ActorTipo.API else "Sistema"
    )).strip()
    if not identificador:
        raise ErrorAuditoriaOperativa("El actor automático debe tener identificador.")
    return None, actor_tipo, identificador[:150], (actor_nombre or "")[:300]


def _es_compatible(evento, datos):
    comparables = (
        "modulo", "accion", "resultado", "descripcion", "actor_tipo",
        "actor_usuario_id", "actor_username_snapshot", "actor_nombre_snapshot",
        "entidad_tipo", "entidad_id", "entidad_etiqueta", "expediente_id",
        "documento_referencia", "antes", "despues", "referencias", "metadatos",
        "evento_padre_id", "origen",
    )
    return all(getattr(evento, campo) == datos.get(campo) for campo in comparables)


def registrar_evento_operativo(*, modulo, accion, resultado, descripcion,
                               entidad_tipo, entidad_id="", entidad_etiqueta="",
                               actor=None, actor_tipo=None, actor_identificador="",
                               actor_nombre="", expediente_id=None,
                               documento_referencia="", antes=None, despues=None,
                               referencias=None, metadatos=None,
                               correlacion_id=None, evento_padre=None,
                               clave_deduplicacion=None, origen=None,
                               ocurrido_en=None):
    """Inserta un evento y devuelve ``(evento, creado)``.

    El llamador decide la criticidad colocando esta llamada dentro de su propia
    transacción. El servicio nunca transforma una excepción en un falso éxito.
    """
    modulo = _codigo(modulo, "módulo")
    accion = _codigo(accion, "acción")
    entidad_tipo = str(entidad_tipo or "").strip()
    descripcion = str(descripcion or "").strip()
    if not entidad_tipo or len(entidad_tipo) > 150:
        raise ErrorAuditoriaOperativa("La entidad es obligatoria y debe ser válida.")
    if not descripcion or len(descripcion) > 500:
        raise ErrorAuditoriaOperativa("La descripción es obligatoria y debe ser breve.")
    if resultado not in EventoOperativo.Resultado.values:
        raise ErrorAuditoriaOperativa("El resultado del evento no es válido.")
    entidad_id = str(entidad_id or "").strip()
    if len(entidad_id) > 64:
        raise ErrorAuditoriaOperativa("El identificador de entidad es demasiado largo.")

    contexto = obtener_contexto_auditoria()
    # Un actor_tipo explícito permite atribuir el evento a SISTEMA/API aun
    # cuando la operación se origine dentro de una petición autenticada.
    if actor is None and actor_tipo is None:
        actor = contexto.usuario if contexto else None
    actor, actor_tipo, username, nombre = _datos_actor(
        actor, actor_tipo, actor_identificador, actor_nombre,
    )
    origen = origen or (contexto.origen if contexto else EventoOperativo.Origen.PROCESO)
    if origen not in EventoOperativo.Origen.values:
        raise ErrorAuditoriaOperativa("El origen del evento no es válido.")
    correlacion = _uuid(
        correlacion_id or (contexto.correlacion_id if contexto else uuid.uuid4()),
        "La correlación",
    )
    metadatos_limpios = dict(metadatos or {})
    if contexto:
        # Estas claves internas son controladas por el middleware, no por POST.
        if contexto.ruta:
            metadatos_limpios.setdefault("_ruta", contexto.ruta[:500])
        if contexto.metodo:
            metadatos_limpios.setdefault("_metodo", contexto.metodo[:10])
    metadatos_contexto = {
        clave: metadatos_limpios.pop(clave)
        for clave in ("_ruta", "_metodo") if clave in metadatos_limpios
    }
    metadatos_limpios = _sanitizar_seccion(accion, "metadatos", metadatos_limpios)
    metadatos_limpios.update(_valor_json_seguro(metadatos_contexto))

    clave = str(clave_deduplicacion).strip() if clave_deduplicacion else None
    if clave and len(clave) > 180:
        raise ErrorAuditoriaOperativa("La clave de deduplicación es demasiado larga.")
    datos = {
        "ocurrido_en": ocurrido_en or timezone.now(),
        "modulo": modulo,
        "accion": accion,
        "resultado": resultado,
        "descripcion": descripcion,
        "actor_tipo": actor_tipo,
        "actor_usuario": actor,
        "actor_usuario_id": actor.pk if actor else None,
        "actor_username_snapshot": username,
        "actor_nombre_snapshot": nombre,
        "entidad_tipo": entidad_tipo,
        "entidad_id": entidad_id,
        "entidad_etiqueta": str(entidad_etiqueta or "")[:300],
        "expediente_id": expediente_id,
        "documento_referencia": str(documento_referencia or "")[:180],
        "antes": _sanitizar_seccion(accion, "antes", antes),
        "despues": _sanitizar_seccion(accion, "despues", despues),
        "referencias": _sanitizar_seccion(accion, "referencias", referencias),
        "metadatos": metadatos_limpios,
        "correlacion_id": correlacion,
        "evento_padre": evento_padre,
        "evento_padre_id": evento_padre.pk if evento_padre else None,
        "clave_deduplicacion": clave,
        "origen": origen,
    }
    if clave:
        existente = EventoOperativo.objects.filter(clave_deduplicacion=clave).first()
        if existente:
            if not _es_compatible(existente, datos):
                raise EventoDuplicadoIncompatible(
                    "La clave de deduplicación ya fue usada por otro evento."
                )
            return existente, False
    crear = {
        k: v for k, v in datos.items()
        if k not in {"actor_usuario_id", "evento_padre_id"}
    }
    try:
        with transaction.atomic():
            evento = EventoOperativo.objects.create(**crear)
    except IntegrityError:
        if not clave:
            raise
        evento = EventoOperativo.objects.get(clave_deduplicacion=clave)
        if not _es_compatible(evento, datos):
            raise EventoDuplicadoIncompatible(
                "La clave de deduplicación fue utilizada concurrentemente con otros datos."
            )
        return evento, False
    return evento, True


def registrar_evento_no_bloqueante(**datos):
    """Intenta registrar un evento no crítico sin ocultar otra excepción.

    Devuelve ``(evento, creado, error)``. No debe usarse para éxitos críticos,
    que requieren la garantía transaccional de ``registrar_evento_operativo``.
    """
    try:
        evento, creado = registrar_evento_operativo(**datos)
        return evento, creado, None
    except Exception as error:  # el llamador decide cómo reportarlo técnicamente
        return None, False, error
