import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict

from django.conf import settings


TAVILY_SEARCH_URL = "https://api.tavily.com/search"

DOMINIOS_PRIORITARIOS = [
    "sat.gob.mx",
    "tvc.mx",
    "syscom.mx",
    "veinte.mx",
    "gncys.com",
    "facturama.mx",
    "fiscalapi.com",
]


def limpiar_texto(texto):
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def normalizar_clave_sat(valor):
    clave = re.sub(r"\D", "", str(valor or ""))

    if re.fullmatch(r"\d{8}", clave):
        return clave

    return ""


def construir_query_sat(texto_busqueda, tipo_partida=""):
    texto_busqueda = limpiar_texto(texto_busqueda)
    tipo_partida = limpiar_texto(tipo_partida).upper()

    extras = [
        '"clave SAT"',
        "ClaveProdServ",
        "CFDI",
    ]

    if tipo_partida in ["SERVICIO", "MANO_OBRA"]:
        extras.extend([
            "servicio",
            "instalación",
            "mantenimiento",
            "configuración",
        ])

    return f'{texto_busqueda} {" ".join(extras)}'


def llamar_tavily_search(query):
    api_key = limpiar_texto(getattr(settings, "TAVILY_API_KEY", ""))

    if not api_key:
        raise ValueError("No está configurada TAVILY_API_KEY.")

    payload = {
        "query": query,
        "search_depth": "basic",
        "max_results": 10,
        "include_answer": False,
        "include_raw_content": False,
        "include_images": False,
    }

    request = urllib.request.Request(
        TAVILY_SEARCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "SiPREs SAT Search/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            contenido = response.read().decode("utf-8")
            return json.loads(contenido)

    except urllib.error.HTTPError as error:
        try:
            cuerpo = error.read().decode("utf-8")
        except Exception:
            cuerpo = ""

        raise ValueError(
            f"Tavily respondió {error.code}. {cuerpo[:500]}"
        ) from error

    except urllib.error.URLError as error:
        raise ValueError(
            f"No se pudo conectar con Tavily: {error}"
        ) from error

    except json.JSONDecodeError as error:
        raise ValueError(
            "Tavily devolvió una respuesta que no contiene JSON válido."
        ) from error


def extraer_claves_de_texto(texto):
    texto = str(texto or "")
    candidatas = re.findall(r"(?<!\d)(\d{8})(?!\d)", texto)

    claves = []

    for clave in candidatas:
        clave = normalizar_clave_sat(clave)

        if clave and clave not in claves:
            claves.append(clave)

    return claves


def dominio_de_url(url):
    try:
        netloc = urllib.parse.urlparse(url).netloc.lower()
        return netloc.removeprefix("www.")
    except Exception:
        return ""


def calcular_confianza(clave, item, texto_busqueda):
    titulo = limpiar_texto(item.get("title"))
    contenido = limpiar_texto(item.get("content"))
    url = limpiar_texto(item.get("url"))

    texto = f"{titulo} {contenido}".lower()
    dominio = dominio_de_url(url)

    score = 20

    if clave in titulo:
        score += 20

    if clave in contenido:
        score += 15

    if "clave sat" in texto or "clave del sat" in texto:
        score += 25

    if "claveprodserv" in texto or "c_claveprodserv" in texto:
        score += 25

    if "cfdi" in texto:
        score += 10

    if any(
        dominio.endswith(dominio_prioritario)
        for dominio_prioritario in DOMINIOS_PRIORITARIOS
    ):
        score += 10

    palabras_busqueda = {
        palabra.lower()
        for palabra in re.findall(
            r"[a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]+",
            texto_busqueda,
        )
        if len(palabra) >= 5
    }

    coincidencias = sum(
        1
        for palabra in palabras_busqueda
        if palabra in texto
    )

    score += min(coincidencias * 5, 20)

    try:
        relevancia_tavily = float(item.get("score") or 0)
        score += min(round(relevancia_tavily * 10), 10)
    except (TypeError, ValueError):
        pass

    return max(0, min(score, 100))


def descripcion_desde_resultado(clave, item):
    titulo = limpiar_texto(item.get("title"))
    contenido = limpiar_texto(item.get("content"))

    texto = f"{titulo}. {contenido}"

    patrones = [
        rf"(?:Clave(?:\s+del)?\s+SAT|ClaveProdServ)"
        rf"\s*[:\-]?\s*{clave}\s*[.\-:|]?\s*(.+)",

        rf"{clave}\s*[.\-:|]\s*(.+)",
    ]

    for patron in patrones:
        match = re.search(
            patron,
            texto,
            flags=re.IGNORECASE,
        )

        if match:
            descripcion = limpiar_texto(match.group(1))
            descripcion = re.split(
                r"\s{2,}|(?:\.\s)",
                descripcion,
            )[0]

            if descripcion:
                return descripcion[:300]

    if contenido:
        return contenido[:300]

    return titulo[:300] or f"Clave SAT {clave}"


def buscar_claves_sat_tavily(texto_busqueda, tipo_partida=""):
    texto_busqueda = limpiar_texto(texto_busqueda)

    if len(texto_busqueda) < 3:
        return []

    query = construir_query_sat(
        texto_busqueda,
        tipo_partida=tipo_partida,
    )

    data = llamar_tavily_search(query)
    items = data.get("results", []) or []

    resultados_por_clave = defaultdict(
        lambda: {
            "clave": "",
            "descripcion": "",
            "motivo": "",
            "confianza": 0,
            "fuentes": [],
        }
    )

    for item in items:
        titulo = limpiar_texto(item.get("title"))
        contenido = limpiar_texto(item.get("content"))
        url = limpiar_texto(item.get("url"))

        texto_item = f"{titulo} {contenido} {url}"
        claves = extraer_claves_de_texto(texto_item)

        for clave in claves:
            confianza = calcular_confianza(
                clave,
                item,
                texto_busqueda,
            )

            # Evita mostrar números de ocho dígitos sin contexto SAT suficiente.
            if confianza < 45:
                continue

            actual = resultados_por_clave[clave]
            actual["clave"] = clave

            if confianza > actual["confianza"]:
                actual["confianza"] = confianza
                actual["descripcion"] = descripcion_desde_resultado(
                    clave,
                    item,
                )
                actual["motivo"] = (
                    "Clave encontrada en una fuente web relacionada "
                    f"con: {texto_busqueda}."
                )

            if url and url not in actual["fuentes"]:
                actual["fuentes"].append(url)

    resultados = [
        {
            "clave": item["clave"],
            "descripcion": (
                item["descripcion"]
                or f"Clave SAT {item['clave']}"
            ),
            "motivo": item["motivo"],
            "confianza": item["confianza"],
            "fuentes": item["fuentes"][:3],
        }
        for item in resultados_por_clave.values()
        if item["clave"]
    ]

    resultados.sort(
        key=lambda item: item["confianza"],
        reverse=True,
    )

    return resultados[:12]