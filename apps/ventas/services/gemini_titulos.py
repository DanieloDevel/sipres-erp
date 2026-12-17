"""Sugerencias no persistentes para títulos técnicos de cotización."""

import json
import hashlib
import logging
import re
import socket
import time
import unicodedata
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, HTTPRedirectHandler, build_opener

from django.conf import settings
from django.core.cache import cache


class ErrorGeminiTitulos(Exception):
    """Error controlado del proveedor o de su respuesta."""


class CuotaGeminiTitulos(ErrorGeminiTitulos):
    """La cuota del proveedor no permite procesar la solicitud."""


class _ErrorHTTPProveedor(Exception):
    def __init__(self, codigo, detalle, diagnostico="", retry_after=None):
        self.codigo = codigo
        self.detalle = detalle
        self.diagnostico = diagnostico
        self.retry_after = retry_after
        super().__init__(f"HTTP {codigo}")


logger = logging.getLogger(__name__)
MODELOS_PREFERIDOS = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
)


PROMPT = """Mejora el título y la descripción técnica de un material cotizable.
Devuelve exclusivamente JSON válido con esta forma:
{{"titulo": "...", "descripcion": "..."}}.

Reglas obligatorias:
- El título debe ser técnico-comercial, claro, breve y natural, máximo 180 caracteres.
- La descripción debe ser técnica, detallada y legible, sin publicidad ni precios.
- Conserva tipo, marca, línea, modelo exacto, cantidades, dimensiones, voltajes,
  capacidades, unidades y todas las características distintivas presentes.
- Conserva literalmente números, modelos y unidades; no conviertas ni alteres valores.
- No inventes, completes ni infieras información ausente.
- Elimina solamente publicidad, redundancias y detalles secundarios no distintivos.
- Ante la duda, conserva el dato.
- Deben permanecer estos datos críticos detectados: {criticos}.
- Usa únicamente los datos proporcionados y, cuando esté habilitada, información
  respaldada por los resultados de búsqueda. No uses conocimiento no respaldado.
- No incluyas citas, URLs ni una sección de fuentes dentro de los textos.

Título original:
{titulo}

Descripción original:
{descripcion}

Datos técnicos disponibles en SiPREs:
{datos_producto}

Identificación para búsqueda: {identificacion}
Prioriza ficha oficial del fabricante; como segunda opción, Syscom u otro proveedor técnico confiable.
"""

UNIDADES = (
    r"mm|cm|m|km|awg|v|vac|vdc|a|ma|w|kw|va|kva|mah|ah|"
    r"kbps|mbps|gbps|gb/s|mhz|ghz|mp|tb|gb|mb|u|pulgadas?|canales?|"
    r"puertos?|piezas?|pzas?|unidades?|bah[ií]as?"
)
TERMINOS_DISTINTIVOS = (
    "poe", "wifi", "wi-fi", "mimo", "rj45", "sata", "micrófono",
    "microfono", "blindado", "blindada", "cat 5", "cat 5e", "cat 6",
    "cat 6a", "4k", "8k", "ir", "uplink", "doble banda",
)


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip()


def extraer_datos_criticos(titulo):
    """Extrae conservadoramente valores verificables sin conocer la categoría."""
    encontrados = []
    patrones = [
        rf"\b\d+(?:[.,]\d+)?(?:\s*[x×]\s*\d+(?:[.,]\d+)?)+(?:\s*(?:{UNIDADES}))?\b",
        rf"\b\d+(?:/\d+)+\s*(?:{UNIDADES})\b",
        rf"\b\d+(?:[.,]\d+)?\s*(?:{UNIDADES})\b",
        r"\b(?=[A-Za-z0-9./_-]*[A-Za-z])(?=[A-Za-z0-9./_-]*\d)[A-Za-z0-9]+(?:[./_-][A-Za-z0-9]+)+\b",
        r"\b(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{4,}\b",
    ]
    for patron in patrones:
        encontrados.extend(re.findall(patron, titulo, flags=re.IGNORECASE))
    # Marcas y líneas suelen conservar capitalización propia. Se omite la
    # primera palabra para no convertir el tipo genérico en una falsa marca.
    for coincidencia in re.finditer(r"\b[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+\b", titulo):
        if coincidencia.start() > 0:
            encontrados.append(coincidencia.group(0))
    normalizado = _normalizar(titulo)
    for termino in TERMINOS_DISTINTIVOS:
        if _normalizar(termino) in normalizado:
            encontrados.append(termino)
    resultado = []
    vistos = set()
    for valor in encontrados:
        valor = re.sub(r"\s+", " ", str(valor)).strip(" ,.;")
        clave = _normalizar(valor)
        if valor and clave not in vistos:
            vistos.add(clave)
            resultado.append(valor)
    return resultado


def detectar_omisiones(original, propuesta):
    propuesta_normalizada = _normalizar(propuesta)
    return [
        valor for valor in extraer_datos_criticos(original)
        if _normalizar(valor) not in propuesta_normalizada
    ]


# Límites locales; no se modifica la clave ni se contactan otros destinos.
_MAX_RESPUESTA = 2 * 1024 * 1024
_MAX_ERROR = 64 * 1024


class _SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, timeout):
    return build_opener(_SinRedirecciones()).open(request, timeout=timeout)


def _leer_json_acotado(stream, limite):
    contenido = stream.read(limite + 1)
    if len(contenido) > limite:
        raise ValueError("Respuesta demasiado grande")
    datos = json.loads(contenido.decode("utf-8"))
    if not isinstance(datos, dict):
        raise ValueError("Respuesta sin objeto JSON")
    return datos


def _leer_error_http(exc, clave=""):
    try:
        datos = _leer_json_acotado(exc, _MAX_ERROR)
        mensaje = datos.get("error", {}).get("message", "")
        diagnostico = json.dumps(datos.get("error", {}), ensure_ascii=False)
    except (ValueError, UnicodeDecodeError, AttributeError, RecursionError, OSError):
        mensaje = ""
        diagnostico = ""
    # Nunca registramos cabeceras, URL ni credenciales del request.
    detalle = str(mensaje or f"HTTP {exc.code}")
    if clave:
        detalle = detalle.replace(clave, "[CREDENCIAL_OCULTA]")
        diagnostico = diagnostico.replace(clave, "[CREDENCIAL_OCULTA]")
    detalle = re.sub(
        r"(?i)(api[_-]?key|authorization)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[CREDENCIAL_OCULTA]",
        detalle,
    )
    diagnostico = re.sub(
        r"(?i)(api[_-]?key|authorization)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[CREDENCIAL_OCULTA]",
        diagnostico,
    )
    return detalle[:300], diagnostico[:1200]


def _solicitar_json(url, clave, timeout, payload=None):
    request = Request(
        url,
        data=(json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload else None),
        headers={"Content-Type": "application/json", "x-goog-api-key": clave},
        method="POST" if payload else "GET",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return _leer_json_acotado(response, _MAX_RESPUESTA)
    except HTTPError as exc:
        detalle, diagnostico = _leer_error_http(exc, clave)
        retry_after = None
        retry_header = ""
        try:
            retry_header = exc.headers.get("Retry-After", "")
            retry_after = int(retry_header)
        except (TypeError, ValueError, AttributeError):
            if retry_header:
                try:
                    retry_after = max(
                        1,
                        int(parsedate_to_datetime(retry_header).timestamp() - time.time()),
                    )
                except (TypeError, ValueError, OverflowError):
                    pass
        if retry_after is None:
            retry_info = re.search(
                r'"retryDelay"\s*:\s*"(\d+)(?:\.\d+)?s"',
                diagnostico,
            )
            if retry_info:
                retry_after = int(retry_info.group(1))
        raise _ErrorHTTPProveedor(
            exc.code,
            detalle,
            diagnostico=diagnostico,
            retry_after=retry_after,
        ) from None
    except (URLError, TimeoutError, socket.timeout):
        raise ErrorGeminiTitulos(
            "Gemini no respondió dentro del tiempo disponible. Intenta nuevamente."
        ) from None
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise ErrorGeminiTitulos("Gemini devolvió una respuesta inválida.") from None


def _modelos_accesibles(clave, timeout):
    datos = _solicitar_json(
        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
        clave,
        timeout,
    )
    modelos = datos.get("models", [])
    if not isinstance(modelos, list):
        raise ErrorGeminiTitulos("Gemini devolvió una respuesta inválida.")
    return {
        item["name"].removeprefix("models/")
        for item in modelos
        if isinstance(item, dict) and isinstance(item.get("name"), str)
        and isinstance(item.get("supportedGenerationMethods"), list)
        and "generateContent" in item["supportedGenerationMethods"]
    }


def _seleccionar_modelo_alternativo(disponibles):
    for modelo in MODELOS_PREFERIDOS:
        if modelo in disponibles:
            return modelo
    candidatos = [
        modelo for modelo in disponibles
        if "flash" in modelo.casefold()
        and "pro" not in modelo.casefold()
        and not any(x in modelo.casefold() for x in ("image", "live", "tts", "embedding"))
    ]
    candidatos.sort(key=lambda modelo: ("flash-lite" not in modelo.casefold(), modelo))
    if candidatos:
        return candidatos[0]
    raise ErrorGeminiTitulos(
        "No hay un modelo Gemini Flash compatible disponible para esta cuenta."
    )


def _generar_con_modelo(modelo, clave, timeout, payload):
    return _solicitar_json(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(modelo.removeprefix('models/'), safe='')}:generateContent",
        clave,
        timeout,
        payload,
    )


def _es_modelo_no_disponible(error):
    if error.codigo == 404:
        return True
    detalle = error.detalle.casefold()
    return error.codigo == 400 and any(
        texto in detalle
        for texto in ("not found", "not supported", "not available", "no longer")
    )


def _es_cuota_busqueda(error):
    if error.codigo != 429:
        return False
    diagnostico = f"{error.detalle} {error.diagnostico}".casefold()
    return any(
        marcador in diagnostico
        for marcador in (
            "google_search",
            "google search",
            "grounding",
            "grounded",
            "grounded content",
            "grounded_generate_content",
            "web_grounding",
            "search quer",
            "search_requests",
        )
    )


def _mensaje_cuota(error):
    if error.retry_after is not None and error.retry_after > 0:
        return (
            "Gemini aplicó un límite temporal. "
            f"Intenta nuevamente en {error.retry_after} segundos."
        )
    return "Gemini aplicó un límite temporal de uso. Intenta más tarde."


def _registrar_cooldown_modelo(modelo, error):
    # No inventamos una espera de 30 s: solo bloqueamos cuando el proveedor
    # entrega explícitamente Retry-After.
    if not error.retry_after or error.retry_after <= 0:
        return
    espera = min(error.retry_after, 300)
    cache.set(
        f"ventas:gemini:cooldown:{modelo}",
        time.time() + espera,
        timeout=espera,
    )


def _payload_sin_busqueda(payload):
    limpio = json.loads(json.dumps(payload))
    limpio.pop("tools", None)
    limpio["generationConfig"]["responseMimeType"] = "application/json"
    limpio["contents"][0]["parts"][0]["text"] += (
        "\nLa búsqueda externa no está disponible para esta solicitud. "
        "No agregues ninguna especificación que no aparezca en los datos proporcionados."
    )
    return limpio


def _generar_controlado(modelo, clave, timeout, payload):
    try:
        return _generar_con_modelo(modelo, clave, timeout, payload), False
    except _ErrorHTTPProveedor as exc:
        if not payload.get("tools") or not _es_cuota_busqueda(exc):
            raise
        logger.warning(
            "Cuota independiente de búsqueda Gemini; se continúa sin grounding "
            "(http=%s retry_after=%s): %s | %s",
            exc.codigo,
            exc.retry_after,
            exc.detalle,
            exc.diagnostico,
        )
        # No repetimos la llamada con búsqueda: se realiza una única generación
        # sin herramienta y se informa expresamente que no existen fuentes.
        return _generar_con_modelo(
            modelo,
            clave,
            timeout,
            _payload_sin_busqueda(payload),
        ), True


def _extraer_fuentes(respuesta):
    fuentes = []
    vistos = set()
    try:
        chunks = respuesta["candidates"][0].get("groundingMetadata", {}).get(
            "groundingChunks", []
        )
    except (KeyError, IndexError, TypeError, AttributeError):
        chunks = []
    if not isinstance(chunks, list):
        return []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        web = chunk.get("web") or {}
        if not isinstance(web, dict):
            continue
        url = str(web.get("uri") or "").strip()
        titulo = str(web.get("title") or "Fuente consultada").strip()
        if url.startswith("https://") and url not in vistos:
            vistos.add(url)
            fuentes.append({"titulo": titulo[:180], "url": url})
    return fuentes[:8]


def _sugerir_textos(
    titulo,
    descripcion="",
    datos_producto=None,
    identificacion=None,
    exigir_descripcion=True,
):
    titulo = re.sub(r"\s+", " ", str(titulo or "")).strip()
    if not titulo:
        raise ErrorGeminiTitulos("Escribe un título antes de solicitar una mejora.")
    if len(titulo) > 180:
        raise ErrorGeminiTitulos("El título original excede el máximo de 180 caracteres.")
    descripcion = str(descripcion or "").strip()
    if len(descripcion) > 10000:
        raise ErrorGeminiTitulos("La descripción es demasiado extensa para procesarla.")

    datos_producto = {
        clave: str(valor).strip()
        for clave, valor in (datos_producto or {}).items()
        if valor not in (None, "")
    }
    marca = str((identificacion or {}).get("marca") or "").strip()
    modelo_producto = str((identificacion or {}).get("modelo") or "").strip()
    busqueda_habilitada = bool(marca and modelo_producto)

    clave = getattr(settings, "GEMINI_API_KEY", "").strip()
    if not getattr(settings, "SIPRES_EXTERNAL_INTEGRATIONS_ENABLED", False) or not clave:
        raise ErrorGeminiTitulos("Gemini no está configurado en este entorno.")
    modelo = getattr(settings, "GEMINI_TITULOS_MODEL", "gemini-3.5-flash-lite")
    timeout = float(getattr(settings, "GEMINI_TITULOS_TIMEOUT", 15))
    cooldown_key = f"ventas:gemini:cooldown:{modelo}"
    cooldown_hasta = cache.get(cooldown_key)
    espera_activa = max(0, int(cooldown_hasta - time.time() + 0.999)) if cooldown_hasta else 0
    if espera_activa > 0:
        raise CuotaGeminiTitulos(
            "Gemini mantiene un límite temporal activo. "
            f"Intenta nuevamente en {espera_activa} segundos."
        )
    if cooldown_hasta:
        cache.delete(cooldown_key)
    criticos = extraer_datos_criticos(
        " ".join([titulo, descripcion, *datos_producto.values()])
    )
    payload = {
        "contents": [{"parts": [{"text": PROMPT.format(
            titulo=titulo,
            descripcion=descripcion or "Sin descripción capturada.",
            criticos=json.dumps(criticos, ensure_ascii=False),
            datos_producto=json.dumps(datos_producto, ensure_ascii=False),
            identificacion=(
                f"{marca} {modelo_producto} (coincidencia exacta obligatoria)"
                if busqueda_habilitada else
                "No hay marca y modelo inequívocos; no completar especificaciones externas."
            ),
        )}]}],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 1400,
        },
    }
    if busqueda_habilitada:
        payload["tools"] = [{"google_search": {}}]
    else:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    clave_cache = "ventas:gemini-textos:v2:" + hashlib.sha256(
        json.dumps(
            {
                "titulo": titulo,
                "descripcion": descripcion,
                "datos": datos_producto,
                "identificacion": identificacion or {},
                "modelo": modelo,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    resultado_cache = cache.get(clave_cache)
    if resultado_cache is not None:
        return resultado_cache

    degradado_sin_busqueda = False
    try:
        respuesta, degradado_sin_busqueda = _generar_controlado(
            modelo, clave, timeout, payload
        )
    except _ErrorHTTPProveedor as exc:
        if exc.codigo == 429:
            logger.warning(
                "Cuota Gemini no atribuible a búsqueda "
                "(http=%s retry_after=%s): %s | %s",
                exc.codigo,
                exc.retry_after,
                exc.detalle,
                exc.diagnostico,
            )
            _registrar_cooldown_modelo(modelo, exc)
            raise CuotaGeminiTitulos(_mensaje_cuota(exc)) from None
        if not _es_modelo_no_disponible(exc):
            logger.warning("Gemini rechazó la generación (%s): %s", exc.codigo, exc.detalle)
            raise ErrorGeminiTitulos(
                "Gemini no pudo procesar la solicitud en este momento."
            ) from None
        logger.info("Modelo Gemini no disponible (%s): %s", exc.codigo, exc.detalle)
        try:
            modelo = _seleccionar_modelo_alternativo(
                _modelos_accesibles(clave, timeout)
            )
            respuesta, degradado_sin_busqueda = _generar_controlado(
                modelo, clave, timeout, payload
            )
        except _ErrorHTTPProveedor as alternativo:
            if alternativo.codigo == 429:
                _registrar_cooldown_modelo(modelo, alternativo)
                raise CuotaGeminiTitulos(_mensaje_cuota(alternativo)) from None
            logger.warning(
                "Gemini falló con el modelo alternativo (%s): %s",
                alternativo.codigo,
                alternativo.detalle,
            )
            raise ErrorGeminiTitulos(
                "Gemini no pudo procesar la solicitud en este momento."
            ) from None

    try:
        texto = respuesta["candidates"][0]["content"]["parts"][0]["text"]
        texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip(), flags=re.I)
        inicio, fin = texto.find("{"), texto.rfind("}")
        if inicio < 0 or fin < inicio:
            raise ValueError("Respuesta sin objeto JSON")
        contenido = json.loads(texto[inicio:fin + 1])
        if not isinstance(contenido, dict) or not isinstance(contenido.get("titulo"), str):
            raise ValueError("Título inválido")
        descripcion_recibida = contenido.get("descripcion")
        if descripcion_recibida is not None and not isinstance(descripcion_recibida, str):
            raise ValueError("Descripción inválida")
        propuesta = contenido["titulo"].strip()
        descripcion_propuesta = (descripcion_recibida or "").strip()
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError):
        raise ErrorGeminiTitulos("Gemini devolvió una respuesta inválida.") from None
    propuesta = re.sub(r"\s+", " ", propuesta)
    if not propuesta:
        raise ErrorGeminiTitulos("Gemini no generó una propuesta utilizable.")
    if len(propuesta) > 180:
        raise ErrorGeminiTitulos(
            "La propuesta supera 180 caracteres; no fue truncada para evitar perder datos."
        )
    if exigir_descripcion and not descripcion_propuesta:
        raise ErrorGeminiTitulos("Gemini no generó una descripción técnica utilizable.")
    if len(descripcion_propuesta) > 5000:
        raise ErrorGeminiTitulos(
            "La descripción propuesta es demasiado extensa; no fue truncada."
        )
    fuentes = (
        _extraer_fuentes(respuesta)
        if busqueda_habilitada and not degradado_sin_busqueda
        else []
    )
    texto_tecnico_original = " ".join(
        [titulo, descripcion, *datos_producto.values()]
    )
    texto_tecnico_propuesto = f"{propuesta} {descripcion_propuesta}"
    omisiones = detectar_omisiones(texto_tecnico_original, texto_tecnico_propuesto)
    titulo_normalizado = _normalizar(propuesta)
    for etiqueta, valor in (("marca", marca), ("modelo", modelo_producto)):
        if valor and _normalizar(valor) not in titulo_normalizado:
            omisiones.append(f"{etiqueta}: {valor}")
    omisiones = list(dict.fromkeys(omisiones))
    advertencias = []
    if not busqueda_habilitada:
        advertencias.append(
            "No se buscaron características adicionales porque faltan marca y modelo inequívocos."
        )
    elif degradado_sin_busqueda:
        advertencias.append(
            "La cuota de búsqueda externa no estaba disponible; no se agregaron características sin verificar."
        )
    elif not fuentes:
        advertencias.append(
            "No se obtuvieron fuentes verificables; la propuesta usa únicamente la información disponible."
        )
    resultado = {
        "original": titulo,
        "propuesta": propuesta,
        "descripcion_original": descripcion,
        "descripcion_propuesta": descripcion_propuesta or descripcion,
        "omisiones": omisiones,
        "advertencias": advertencias,
        "fuentes": fuentes,
        "modelo": modelo,
    }
    cache.set(
        clave_cache,
        resultado,
        timeout=int(getattr(settings, "GEMINI_TITULOS_CACHE_SECONDS", 600)),
    )
    return resultado


def sugerir_textos(titulo, descripcion, datos_producto=None, identificacion=None):
    return _sugerir_textos(
        titulo,
        descripcion,
        datos_producto=datos_producto,
        identificacion=identificacion,
        exigir_descripcion=True,
    )


def sugerir_titulo(titulo):
    """Compatibilidad para consumidores y pruebas del flujo inicial."""
    return _sugerir_textos(titulo, exigir_descripcion=False)
