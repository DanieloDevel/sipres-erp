import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from django.conf import settings
from django.db.models import Q

from sentence_transformers import SentenceTransformer

from apps.ventas.models import (
    CatalogoClaveSAT,
    AprendizajeClaveSAT,
)


MODELO_SEMANTICO = "intfloat/multilingual-e5-small"

CARPETA_INDICE = (
    Path(settings.BASE_DIR)
    / "data"
    / "sat"
    / "semantic"
)


# =========================================================
# CACHÉ GLOBAL
# =========================================================

_modelo_semantico = None
_embeddings_sat = None
_catalogo_ids_sat = None


# =========================================================
# PALABRAS QUE APORTAN POCO A LA BÚSQUEDA
# =========================================================

PALABRAS_IGNORADAS = {
    "de",
    "del",
    "la",
    "las",
    "el",
    "los",
    "para",
    "por",
    "con",
    "sin",
    "un",
    "una",
    "unos",
    "unas",
    "y",
    "o",
    "en",
    "tipo",
    "modelo",
}


PALABRAS_MUY_GENERICAS = {
    "producto",
    "productos",
    "equipo",
    "equipos",
    "material",
    "materiales",
    "servicio",
    "servicios",
    "accesorio",
    "accesorios",
    "pieza",
    "piezas",
    "sistema",
    "sistemas",
}


# =========================================================
# NORMALIZACIÓN
# =========================================================

def normalizar_texto(texto):
    texto = str(texto or "").strip().lower()

    texto = unicodedata.normalize(
        "NFKD",
        texto,
    )

    texto = "".join(
        caracter
        for caracter in texto
        if not unicodedata.combining(caracter)
    )

    texto = re.sub(
        r"[^a-z0-9\s]",
        " ",
        texto,
    )

    texto = re.sub(
        r"\s+",
        " ",
        texto,
    )

    return texto.strip()


def obtener_palabras(texto):
    texto = normalizar_texto(texto)

    palabras = []

    for palabra in texto.split():
        if palabra in PALABRAS_IGNORADAS:
            continue

        if len(palabra) < 2:
            continue

        if palabra not in palabras:
            palabras.append(palabra)

    return palabras


# =========================================================
# MODELO / ÍNDICE SEMÁNTICO
# =========================================================

def cargar_indice_semantico():
    global _modelo_semantico
    global _embeddings_sat
    global _catalogo_ids_sat

    if _modelo_semantico is None:
        _modelo_semantico = SentenceTransformer(
            MODELO_SEMANTICO,
            device="cpu",
        )

    if _embeddings_sat is None:
        ruta = CARPETA_INDICE / "embeddings.npy"

        if not ruta.exists():
            raise FileNotFoundError(
                "No existe el índice semántico SAT. "
                "Ejecuta generar_indice_sat_semantico."
            )

        _embeddings_sat = np.load(
            ruta,
            mmap_mode="r",
        )

    if _catalogo_ids_sat is None:
        ruta = CARPETA_INDICE / "catalogo_ids.npy"

        if not ruta.exists():
            raise FileNotFoundError(
                "No existen los IDs del índice SAT."
            )

        _catalogo_ids_sat = np.load(
            ruta,
            mmap_mode="r",
        )

    return (
        _modelo_semantico,
        _embeddings_sat,
        _catalogo_ids_sat,
    )


# =========================================================
# ACUMULADOR DE RESULTADOS
# =========================================================

def agregar_resultado(
    resultados,
    item,
    puntos,
    motivo,
    fuente,
):
    clave = item.clave

    if clave not in resultados:
        resultados[clave] = {
            "objeto": item,
            "score": 0,
            "motivos": [],
            "fuentes_internas": set(),
        }

    resultado = resultados[clave]

    resultado["score"] += puntos
    resultado["fuentes_internas"].add(
        fuente
    )

    if motivo not in resultado["motivos"]:
        resultado["motivos"].append(
            motivo
        )


# =========================================================
# 1. MEMORIA DE SIPRES
# =========================================================

def aplicar_aprendizaje(
    texto_busqueda,
    resultados,
):
    termino = normalizar_texto(
        texto_busqueda
    )

    palabras_consulta = set(
        obtener_palabras(
            termino
        )
    )

    if not termino:
        return

    # Coincidencia exacta aprendida.
    aprendizajes_exactos = (
        AprendizajeClaveSAT.objects
        .filter(
            termino_normalizado=termino
        )
        .order_by(
            "-veces_confirmada"
        )[:20]
    )

    claves = {
        aprendizaje.clave
        for aprendizaje
        in aprendizajes_exactos
    }

    catalogo = {
        item.clave: item
        for item in CatalogoClaveSAT.objects.filter(
            clave__in=claves,
            activo=True,
        )
    }

    for aprendizaje in aprendizajes_exactos:
        item = catalogo.get(
            aprendizaje.clave
        )

        if not item:
            continue

        puntos = (
            1000
            + min(
                aprendizaje.veces_confirmada * 50,
                500,
            )
        )

        agregar_resultado(
            resultados,
            item,
            puntos,
            (
                "Clave confirmada anteriormente "
                "para esta misma búsqueda."
            ),
            "aprendizaje_exacto",
        )

    # -----------------------------------------------------
    # Búsquedas similares aprendidas
    # -----------------------------------------------------

    if not palabras_consulta:
        return

    filtro = Q()

    for palabra in palabras_consulta:
        if len(palabra) >= 3:
            filtro |= Q(
                termino_normalizado__icontains=palabra
            )

    if not filtro:
        return

    aprendizajes_similares = (
        AprendizajeClaveSAT.objects
        .filter(filtro)
        .order_by(
            "-veces_confirmada",
            "-actualizado_en",
        )[:100]
    )

    candidatos = []

    for aprendizaje in aprendizajes_similares:
        termino_aprendido = (
            aprendizaje.termino_normalizado
        )

        palabras_aprendidas = set(
            obtener_palabras(
                termino_aprendido
            )
        )

        if not palabras_aprendidas:
            continue
        
        interseccion = (
            palabras_consulta
            & palabras_aprendidas
        )

        union = (
            palabras_consulta
            | palabras_aprendidas
        )

        cantidad_comunes = len(
            interseccion
        )

        similitud_palabras = (
            cantidad_comunes / len(union)
            if union
            else 0
        )

        similitud_texto = SequenceMatcher(
            None,
            termino,
            termino_aprendido,
        ).ratio()


        # =====================================================
        # EVITAR APRENDIZAJES FALSOS
        # =====================================================

        # Si ambos conceptos tienen varias palabras,
        # una sola palabra compartida no es suficiente.
        #
        # Ejemplo que NO debe relacionarse:
        #
        # "alarma vecinal solar wifi"
        # "camara ip wifi"
        #
        # porque solamente comparten "wifi".
        if (
            len(palabras_consulta) >= 2
            and len(palabras_aprendidas) >= 2
            and cantidad_comunes < 2
        ):
            # Permitimos la relación únicamente cuando
            # los textos completos son realmente parecidos.
            #
            # Ejemplo:
            # "ups 1500va"
            # "ups 1000va"
            if similitud_texto < 0.78:
                continue


        # Si no comparten ninguna palabra, exigimos
        # una similitud textual todavía más fuerte.
        if (
            cantidad_comunes == 0
            and similitud_texto < 0.82
        ):
            continue


        similitud = max(
            similitud_palabras,
            similitud_texto,
        )
        
        
        candidatos.append(
            (
                aprendizaje,
                similitud,
            )
        )

    if not candidatos:
        return

    claves = {
        aprendizaje.clave
        for aprendizaje, _
        in candidatos
    }

    catalogo = {
        item.clave: item
        for item in CatalogoClaveSAT.objects.filter(
            clave__in=claves,
            activo=True,
        )
    }

    for aprendizaje, similitud in candidatos:
        item = catalogo.get(
            aprendizaje.clave
        )

        if not item:
            continue

        puntos = (
            450
            + int(similitud * 300)
            + min(
                aprendizaje.veces_confirmada * 25,
                250,
            )
        )

        agregar_resultado(
            resultados,
            item,
            puntos,
            (
                "Clave utilizada anteriormente "
                "para productos o servicios similares."
            ),
            "aprendizaje_similar",
        )


# =========================================================
# 2. BÚSQUEDA TEXTUAL
# =========================================================

def aplicar_busqueda_textual(
    texto_busqueda,
    resultados,
):
    texto = normalizar_texto(
        texto_busqueda
    )

    palabras = obtener_palabras(
        texto
    )

    if not palabras:
        return

    filtro = Q()

    for palabra in palabras:
        filtro |= Q(
            descripcion__icontains=palabra
        )

        filtro |= Q(
            palabras_similares__icontains=palabra
        )

    candidatos = (
        CatalogoClaveSAT.objects
        .filter(
            activo=True
        )
        .filter(
            filtro
        )
        .only(
            "id",
            "clave",
            "descripcion",
            "palabras_similares",
        )[:500]
    )

    for item in candidatos:
        descripcion = normalizar_texto(
            item.descripcion
        )

        similares = normalizar_texto(
            item.palabras_similares or ""
        )

        texto_catalogo = (
            f"{descripcion} {similares}"
        )

        puntos = 0
        motivos = []

        # Frase completa
        if texto and texto in texto_catalogo:
            puntos += 400
            motivos.append(
                "Coincidencia textual directa."
            )

        coincidencias = [
            palabra
            for palabra in palabras
            if palabra in texto_catalogo
        ]

        if coincidencias:
            puntos += (
                len(coincidencias) * 70
            )

        if (
            len(palabras) >= 2
            and len(coincidencias)
            == len(palabras)
        ):
            puntos += 220

        if puntos <= 0:
            continue

        agregar_resultado(
            resultados,
            item,
            puntos,
            (
                motivos[0]
                if motivos
                else (
                    "Coincidencia con términos "
                    "del catálogo SAT."
                )
            ),
            "texto",
        )


# =========================================================
# 3. BÚSQUEDA SEMÁNTICA LOCAL
# =========================================================

def aplicar_busqueda_semantica(
    texto_busqueda,
    resultados,
    cantidad=40,
):
    (
        modelo,
        embeddings,
        catalogo_ids,
    ) = cargar_indice_semantico()

    consulta = modelo.encode(
        [
            f"query: {texto_busqueda}"
        ],
        normalize_embeddings=True,
        convert_to_numpy=True,
    )[0]

    scores = embeddings @ consulta

    cantidad = min(
        cantidad,
        len(scores),
    )

    # Más rápido que ordenar las 52 mil posiciones.
    indices = np.argpartition(
        scores,
        -cantidad,
    )[-cantidad:]

    indices = indices[
        np.argsort(
            scores[indices]
        )[::-1]
    ]

    ids = [
        int(catalogo_ids[indice])
        for indice in indices
    ]

    catalogo = {
        item.id: item
        for item in CatalogoClaveSAT.objects.filter(
            id__in=ids,
            activo=True,
        )
    }

    for posicion, indice in enumerate(
        indices,
        start=1,
    ):
        catalogo_id = int(
            catalogo_ids[indice]
        )

        item = catalogo.get(
            catalogo_id
        )

        if not item:
            continue

        similitud = float(
            scores[indice]
        )

        # La búsqueda semántica es apoyo,
        # no debe superar al historial aprendido.
        puntos = max(
            20,
            180 - ((posicion - 1) * 4),
        )

        agregar_resultado(
            resultados,
            item,
            puntos,
            "Coincidencia semántica local.",
            "semantica",
        )


# =========================================================
# BÚSQUEDA PRINCIPAL
# =========================================================

def buscar_claves_sat_local(
    texto_busqueda,
    limite=20,
):
    texto_busqueda = str(
        texto_busqueda or ""
    ).strip()

    if len(texto_busqueda) < 2:
        return []

    # -----------------------------------------------------
    # Búsqueda explícita por clave SAT
    # -----------------------------------------------------

    if re.fullmatch(
        r"\d{2,8}",
        texto_busqueda,
    ):
        queryset = (
            CatalogoClaveSAT.objects
            .filter(
                activo=True,
                clave__startswith=texto_busqueda,
            )
            .order_by(
                "clave"
            )[:limite]
        )

        return [
            {
                "clave": item.clave,
                "descripcion": item.descripcion,
                "motivo": (
                    "Coincidencia por clave SAT."
                ),
                "confianza": None,
                "fuentes": [],
            }
            for item in queryset
        ]

    resultados = {}

    # -----------------------------------------------------
    # PRIORIDAD 1 — Lo aprendido por SiPREs
    # -----------------------------------------------------

    aplicar_aprendizaje(
        texto_busqueda,
        resultados,
    )

    # -----------------------------------------------------
    # PRIORIDAD 2 — Catálogo textual
    # -----------------------------------------------------

    aplicar_busqueda_textual(
        texto_busqueda,
        resultados,
    )

    # -----------------------------------------------------
    # PRIORIDAD 3 — IA semántica local
    # -----------------------------------------------------

    try:
        aplicar_busqueda_semantica(
            texto_busqueda,
            resultados,
        )
    except Exception as exc:
        # El buscador textual y el aprendizaje
        # deben seguir funcionando aunque falle
        # el índice semántico.
        print(
            "[SAT semántico]",
            exc,
        )

    # -----------------------------------------------------
    # ORDEN FINAL
    # -----------------------------------------------------

    ordenados = sorted(
        resultados.values(),
        key=lambda resultado: (
            -resultado["score"],
            resultado["objeto"].clave,
        ),
    )

    salida = []

    for resultado in ordenados[:limite]:
        item = resultado["objeto"]

        fuentes = resultado[
            "fuentes_internas"
        ]

        # Elegir un único mensaje útil para el usuario.
        if "aprendizaje_exacto" in fuentes:
            motivo = (
                "Clave confirmada anteriormente "
                "para esta misma búsqueda."
            )

        elif "aprendizaje_similar" in fuentes:
            motivo = (
                "Clave utilizada anteriormente "
                "para conceptos similares."
            )

        elif "texto" in fuentes:
            motivo = (
                "Coincidencia con el catálogo SAT."
            )

        else:
            motivo = (
                "Sugerencia de búsqueda semántica local. "
                "Verifica la clave antes de usarla."
            )

        salida.append(
            {
                "clave": item.clave,
                "descripcion": item.descripcion,
                "motivo": motivo,
                "confianza": None,
                "fuentes": [],
            }
        )

    return salida