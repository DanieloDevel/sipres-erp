import json
import re
import urllib.parse
import urllib.request
from collections import defaultdict

from django.conf import settings


DOMINIOS_PRIORITARIOS = [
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
        "clave SAT",
        "c_ClaveProdServ",
        "CFDI 4.0",
    ]

    if tipo_partida in ["SERVICIO", "MANO_OBRA"]:
        extras.extend([
            "servicio",
            "instalación",
            "mantenimiento",
            "configuración",
        ])

    return f'{texto_busqueda} {" ".join(extras)}'


def llamar_google_custom_search(query):
    if not settings.GOOGLE_CSE_API_KEY:
        raise ValueError("No está configurada GOOGLE_CSE_API_KEY.")

    if not settings.GOOGLE_CSE_ID:
        raise ValueError("No está configurada GOOGLE_CSE_ID.")

    params = {
        "key": settings.GOOGLE_CSE_API_KEY,
        "cx": settings.GOOGLE_CSE_ID,
        "q": query,
        "num": 10,
        "hl": "es",
        "gl": "mx",
    }

    url = "https://customsearch.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SiPREs SAT Search/1.0",
            "Accept": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = response.read().decode("utf-8")
            return json.loads(data)

    except urllib.error.HTTPError as error:
        try:
            cuerpo = error.read().decode("utf-8")
        except Exception:
            cuerpo = ""

        raise ValueError(
            f"Google Custom Search respondió {error.code}. {cuerpo[:500]}"
        )

    except urllib.error.URLError as error:
        raise ValueError(f"No se pudo conectar con Google Custom Search: {error}")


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
        return netloc.replace("www.", "")
    except Exception:
        return ""


def calcular_confianza(clave, item, texto_busqueda):
    titulo = limpiar_texto(item.get("title"))
    snippet = limpiar_texto(item.get("snippet"))
    link = limpiar_texto(item.get("link"))

    texto = f"{titulo} {snippet}".lower()
    dominio = dominio_de_url(link)

    score = 45

    if clave in titulo:
        score += 25

    if clave in snippet:
        score += 20

    if "clave sat" in texto:
        score += 12

    if "claveprodserv" in texto or "c_claveprodserv" in texto:
        score += 16

    if "cfdi" in texto:
        score += 8

    if any(dominio.endswith(dominio_prioritario) for dominio_prioritario in DOMINIOS_PRIORITARIOS):
        score += 12

    palabras_busqueda = {
        palabra.lower()
        for palabra in re.findall(r"[a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]+", texto_busqueda)
        if len(palabra) >= 5
    }

    coincidencias = 0

    for palabra in palabras_busqueda:
        if palabra in texto:
            coincidencias += 1

    score += min(coincidencias * 5, 20)

    return max(0, min(score, 100))


def descripcion_desde_resultado(clave, item):
    titulo = limpiar_texto(item.get("title"))
    snippet = limpiar_texto(item.get("snippet"))

    patrones = [
        rf"{clave}\s*[-|:]\s*(.+)",
        rf"Clave\s*SAT\s*{clave}\s*[-|:]\s*(.+)",
    ]

    texto = f"{titulo}. {snippet}"

    for patron in patrones:
        match = re.search(patron, texto, flags=re.IGNORECASE)

        if match:
            descripcion = limpiar_texto(match.group(1))
            descripcion = re.split(r"\s{2,}|\. ", descripcion)[0]
            return descripcion[:300]

    if snippet:
        return snippet[:300]

    return titulo[:300] or f"Clave SAT {clave}"


def buscar_claves_sat_google(texto_busqueda, tipo_partida=""):
    texto_busqueda = limpiar_texto(texto_busqueda)

    if len(texto_busqueda) < 3:
        return []

    query = construir_query_sat(texto_busqueda, tipo_partida=tipo_partida)
    data = llamar_google_custom_search(query)

    items = data.get("items", []) or []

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
        snippet = limpiar_texto(item.get("snippet"))
        link = limpiar_texto(item.get("link"))

        texto_item = f"{titulo} {snippet} {link}"
        claves = extraer_claves_de_texto(texto_item)

        for clave in claves:
            score = calcular_confianza(clave, item, texto_busqueda)

            actual = resultados_por_clave[clave]
            actual["clave"] = clave

            if score > actual["confianza"]:
                actual["confianza"] = score
                actual["descripcion"] = descripcion_desde_resultado(clave, item)
                actual["motivo"] = (
                    f"Clave encontrada en resultado web relacionado con: {texto_busqueda}."
                )

            if link and link not in actual["fuentes"]:
                actual["fuentes"].append(link)

    resultados = list(resultados_por_clave.values())

    resultados = [
        {
            "clave": item["clave"],
            "descripcion": item["descripcion"] or f"Clave SAT {item['clave']}",
            "motivo": item["motivo"],
            "confianza": item["confianza"],
            "fuentes": item["fuentes"][:3],
        }
        for item in resultados
        if item["clave"]
    ]

    resultados.sort(key=lambda item: item["confianza"], reverse=True)

    return resultados[:8]