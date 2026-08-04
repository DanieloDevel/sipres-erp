import json
import re

from django.conf import settings
from google import genai
from google.genai import types


def extraer_json_de_respuesta(texto):
    texto = str(texto or "").strip()

    texto = texto.replace("```json", "").replace("```", "").strip()

    inicio = texto.find("[")
    fin = texto.rfind("]")

    if inicio == -1 or fin == -1 or fin <= inicio:
        inicio_obj = texto.find("{")
        fin_obj = texto.rfind("}")

        if inicio_obj == -1 or fin_obj == -1 or fin_obj <= inicio_obj:
            return []

        data = json.loads(texto[inicio_obj : fin_obj + 1])

        if isinstance(data, dict):
            return data.get("resultados", []) or data.get("results", []) or []

        return []

    data = json.loads(texto[inicio : fin + 1])

    if isinstance(data, list):
        return data

    return []


def normalizar_clave_sat(valor):
    clave = re.sub(r"\D", "", str(valor or ""))

    if len(clave) == 8:
        return clave

    return ""


def normalizar_resultados_sat(resultados):
    normalizados = []
    vistos = set()

    for item in resultados:
        if not isinstance(item, dict):
            continue

        clave = normalizar_clave_sat(item.get("clave"))
        descripcion = str(item.get("descripcion") or "").strip()
        motivo = str(item.get("motivo") or "").strip()

        if not clave or not descripcion:
            continue

        if clave in vistos:
            continue

        vistos.add(clave)

        confianza_raw = item.get("confianza", 0)

        try:
            confianza = int(confianza_raw)
        except Exception:
            confianza = 0

        confianza = max(0, min(confianza, 100))

        fuentes = item.get("fuentes", [])

        if isinstance(fuentes, str):
            fuentes = [fuentes]

        fuentes = [
            str(fuente or "").strip()
            for fuente in fuentes
            if str(fuente or "").strip()
        ][:4]

        normalizados.append(
            {
                "clave": clave,
                "descripcion": descripcion[:500],
                "motivo": motivo[:500],
                "confianza": confianza,
                "fuentes": fuentes,
            }
        )

    normalizados.sort(key=lambda item: item["confianza"], reverse=True)

    return normalizados[:6]


def obtener_fuentes_grounding(response):
    fuentes = []

    try:
        candidate = response.candidates[0]
        metadata = getattr(candidate, "grounding_metadata", None)
        chunks = getattr(metadata, "grounding_chunks", None) or []

        for chunk in chunks:
            web = getattr(chunk, "web", None)

            if not web:
                continue

            titulo = str(getattr(web, "title", "") or "").strip()
            url = str(getattr(web, "uri", "") or "").strip()

            if url:
                fuentes.append(
                    {
                        "titulo": titulo,
                        "url": url,
                    }
                )
    except Exception:
        pass

    fuentes_limpias = []
    vistos = set()

    for fuente in fuentes:
        url = fuente["url"]

        if url in vistos:
            continue

        vistos.add(url)
        fuentes_limpias.append(fuente)

    return fuentes_limpias[:6]


def buscar_claves_sat_con_ia(texto_busqueda, tipo_partida=""):
    if not settings.GEMINI_API_KEY:
        raise ValueError("No está configurada GEMINI_API_KEY.")

    texto_busqueda = str(texto_busqueda or "").strip()
    tipo_partida = str(tipo_partida or "").strip().upper()

    if len(texto_busqueda) < 3:
        return []

    client = genai.Client(api_key=settings.GEMINI_API_KEY)

    prompt = f"""
Eres un asistente fiscal para México especializado en CFDI 4.0.

Necesito encontrar posibles claves SAT c_ClaveProdServ para una partida de cotización.

Partida:
{texto_busqueda}

Tipo de partida en el ERP:
{tipo_partida}

Instrucciones:
- Busca en internet información actual sobre claves SAT c_ClaveProdServ.
- Prioriza fuentes relacionadas con catálogos CFDI, SAT, Facturama, Fiscalapi, Veinte.mx, GNCYS u otros catálogos de clave producto servicio.
- Devuelve únicamente claves c_ClaveProdServ de 8 dígitos.
- No devuelvas claves de unidad, forma de pago, régimen fiscal ni uso CFDI.
- No inventes claves.
- Si la partida es un servicio, prioriza claves de instalación, mantenimiento, configuración, soporte, reparación, seguridad, telecomunicaciones, sistemas o servicios técnicos.
- Si la partida es producto/material/equipo, prioriza claves de equipo, cámaras, seguridad, redes, cableado, electricidad, antenas, telecomunicaciones o tecnología.
- La clave final debe ser revisada por el cotizador antes de facturar.

Devuelve SOLO JSON válido, sin markdown, con esta estructura:
[
  {{
    "clave": "72151704",
    "descripcion": "Descripción oficial o más cercana encontrada",
    "motivo": "Por qué podría aplicar a la partida",
    "confianza": 0,
    "fuentes": ["dominio o URL consultada"]
  }}
]

Máximo 6 resultados.
"""

    grounding_tool = types.Tool(
        google_search=types.GoogleSearch()
    )

    config = types.GenerateContentConfig(
        tools=[grounding_tool],
        temperature=0.1,
    )

    response = client.models.generate_content(
        model=settings.GEMINI_SAT_MODEL,
        contents=prompt,
        config=config,
    )

    resultados_raw = extraer_json_de_respuesta(response.text)
    resultados = normalizar_resultados_sat(resultados_raw)

    fuentes_grounding = obtener_fuentes_grounding(response)

    if fuentes_grounding:
        fuentes_texto = [
            fuente["url"]
            for fuente in fuentes_grounding
            if fuente.get("url")
        ]

        for item in resultados:
            fuentes_actuales = item.get("fuentes", [])

            if not fuentes_actuales:
                item["fuentes"] = fuentes_texto[:3]

    return resultados