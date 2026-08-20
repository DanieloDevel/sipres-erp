import re
import unicodedata


CATEGORIAS_PROYECTO = [
    {
        "nombre": "sistema de videovigilancia CCTV",
        "keywords": {
            "cctv": 8,
            "videovigilancia": 8,
            "camara ip": 6,
            "camara": 4,
            "nvr": 7,
            "dvr": 7,
            "grabador": 4,
        },
    },
    {
        "nombre": "sistema de control de acceso",
        "keywords": {
            "control de acceso": 9,
            "biometrico": 7,
            "biometria": 7,
            "lector": 3,
            "cerradura electromagnetica": 6,
            "chapa magnetica": 6,
            "torniquete": 7,
            "controladora": 4,
        },
    },
    {
        "nombre": "infraestructura de red y conectividad",
        "keywords": {
            "switch": 5,
            "router": 5,
            "access point": 6,
            "punto de acceso": 6,
            "wifi": 5,
            "red de datos": 7,
            "conectividad": 6,
        },
    },
    {
        "nombre": "sistema de cableado estructurado",
        "keywords": {
            "cableado estructurado": 9,
            "cable utp": 5,
            "utp": 3,
            "cat5": 4,
            "cat6": 5,
            "patch panel": 6,
            "jack rj45": 5,
            "rj45": 3,
            "rack": 3,
            "nodo de red": 6,
        },
    },
    {
        "nombre": "sistema de telefonía IP",
        "keywords": {
            "telefonia ip": 9,
            "telefono ip": 7,
            "grandstream": 6,
            "pbx": 7,
            "conmutador": 6,
            "extension telefonica": 5,
        },
    },
    {
        "nombre": "sistema de alarma y detección de intrusión",
        "keywords": {
            "alarma": 7,
            "intrusion": 8,
            "sensor de movimiento": 6,
            "sirena": 5,
            "contacto magnetico": 5,
            "panel de alarma": 7,
        },
    },
    {
        "nombre": "sistema de detección y alarma contra incendio",
        "keywords": {
            "deteccion de incendio": 9,
            "alarma contra incendio": 9,
            "detector de humo": 7,
            "detector de temperatura": 6,
            "estacion manual": 6,
            "panel de incendio": 8,
        },
    },
    {
        "nombre": "infraestructura de fibra óptica",
        "keywords": {
            "fibra optica": 9,
            "fibra": 4,
            "fusion de fibra": 7,
            "odf": 6,
            "patch cord fibra": 6,
            "transceiver": 4,
            "sfp": 4,
        },
    },
    {
        "nombre": "sistema de audio y sonorización",
        "keywords": {
            "audio": 6,
            "sonorizacion": 8,
            "bocina": 5,
            "altavoz": 5,
            "amplificador": 5,
            "microfono": 4,
        },
    },
]


MARCADORES_TEXTO_LARGO = {
    "descripcion tecnica",
    "materiales sugeridos",
    "servicios propuestos",
    "observaciones de campo",
    "propuestas detectadas",
}


def normalizar_texto_asunto(texto):
    texto = str(texto or "").strip().lower()

    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        caracter
        for caracter in texto
        if not unicodedata.combining(caracter)
    )

    texto = re.sub(r"[^a-z0-9ñ\s/.-]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()

    return texto


def limpiar_titulo_existente(texto):
    texto = str(texto or "").strip()

    if not texto:
        return ""

    texto = re.sub(r"\s+", " ", texto).strip()

    return texto[:120]


def titulo_existente_es_util(titulo):
    titulo = limpiar_titulo_existente(titulo)

    if not titulo:
        return False

    if len(titulo) > 110:
        return False

    titulo_normalizado = normalizar_texto_asunto(titulo)

    for marcador in MARCADORES_TEXTO_LARGO:
        if marcador in titulo_normalizado:
            return False

    if len(titulo_normalizado.split()) < 2:
        return False

    return True


def calcular_categoria_principal(texto):
    texto = normalizar_texto_asunto(texto)

    resultados = []

    for categoria in CATEGORIAS_PROYECTO:
        puntuacion = 0
        coincidencias = []

        for keyword, peso in categoria["keywords"].items():
            keyword_normalizada = normalizar_texto_asunto(keyword)

            if keyword_normalizada in texto:
                puntuacion += peso
                coincidencias.append(keyword)

        if puntuacion > 0:
            resultados.append(
                {
                    "nombre": categoria["nombre"],
                    "puntuacion": puntuacion,
                    "coincidencias": coincidencias,
                }
            )

    resultados.sort(
        key=lambda item: item["puntuacion"],
        reverse=True,
    )

    if not resultados:
        return None

    return resultados[0]


def detectar_acciones(
    texto_completo,
    materiales="",
    servicios="",
):
    texto = normalizar_texto_asunto(texto_completo)

    return {
        "suministro": bool(str(materiales or "").strip())
        or "suministro" in texto,
        "instalacion": (
            "instalacion" in texto
            or "instalar" in texto
            or "instalado" in texto
        ),
        "configuracion": (
            "configuracion" in texto
            or "configurar" in texto
            or "programacion" in texto
        ),
        "mantenimiento": "mantenimiento" in texto,
        "implementacion": (
            "implementacion" in texto
            or "implementacion" in texto
        ),
    }


def agregar_sugerencia(lista, texto):
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()

    if not texto:
        return

    if len(texto) > 120:
        texto = texto[:117].rstrip() + "..."

    existentes = {
        sugerencia.lower()
        for sugerencia in lista
    }

    if texto.lower() not in existentes:
        lista.append(texto)


def generar_sugerencias_asunto_site_survey(site_survey):
    titulo = site_survey.titulo_proyecto or ""
    descripcion = site_survey.descripcion or ""
    materiales = site_survey.materiales_sugeridos or ""
    servicios = site_survey.servicios_propuestos or ""

    texto_completo = " ".join(
        [
            titulo,
            descripcion,
            materiales,
            servicios,
        ]
    )

    categoria = calcular_categoria_principal(texto_completo)
    acciones = detectar_acciones(
        texto_completo,
        materiales=materiales,
        servicios=servicios,
    )

    sugerencias = []

    # Si el Site Survey ya trae un título corto y útil,
    # también puede utilizarse como alternativa.
    titulo_limpio = limpiar_titulo_existente(titulo)

    if titulo_existente_es_util(titulo_limpio):
        agregar_sugerencia(
            sugerencias,
            titulo_limpio,
        )

    if categoria:
        proyecto = categoria["nombre"]

        if acciones["suministro"] and acciones["instalacion"]:
            agregar_sugerencia(
                sugerencias,
                f"Suministro e instalación de {proyecto}",
            )

        if (
            acciones["suministro"]
            and acciones["instalacion"]
            and acciones["configuracion"]
        ):
            agregar_sugerencia(
                sugerencias,
                f"Suministro, instalación y configuración de {proyecto}",
            )

        if acciones["mantenimiento"]:
            agregar_sugerencia(
                sugerencias,
                f"Mantenimiento de {proyecto}",
            )

        agregar_sugerencia(
            sugerencias,
            f"Implementación de {proyecto}",
        )

        if acciones["instalacion"]:
            agregar_sugerencia(
                sugerencias,
                f"Instalación y puesta en operación de {proyecto}",
            )

        if acciones["suministro"]:
            agregar_sugerencia(
                sugerencias,
                f"Suministro de equipamiento para {proyecto}",
            )

    # Fallback cuando no se reconoce una categoría técnica.
    if not sugerencias:
        descripcion_limpia = limpiar_titulo_existente(descripcion)

        if descripcion_limpia:
            agregar_sugerencia(
                sugerencias,
                descripcion_limpia,
            )
        else:
            agregar_sugerencia(
                sugerencias,
                "Suministro e implementación de solución tecnológica",
            )

    return sugerencias[:3]

def generar_sugerencias_asunto_desde_texto(texto):
    """
    Genera asuntos a partir de un texto libre.

    Se utiliza principalmente cuando la cotización se crea
    directamente desde un expediente y no desde la vista
    específica del Site Survey.
    """

    texto = str(texto or "").strip()

    if not texto:
        return []

    categoria = calcular_categoria_principal(texto)

    acciones = detectar_acciones(
        texto,
        materiales=texto if "material" in normalizar_texto_asunto(texto) else "",
        servicios=texto,
    )

    sugerencias = []

    if categoria:
        proyecto = categoria["nombre"]

        if acciones["suministro"] and acciones["instalacion"]:
            agregar_sugerencia(
                sugerencias,
                f"Suministro e instalación de {proyecto}",
            )

        if (
            acciones["suministro"]
            and acciones["instalacion"]
            and acciones["configuracion"]
        ):
            agregar_sugerencia(
                sugerencias,
                f"Suministro, instalación y configuración de {proyecto}",
            )

        if acciones["mantenimiento"]:
            agregar_sugerencia(
                sugerencias,
                f"Mantenimiento de {proyecto}",
            )

        agregar_sugerencia(
            sugerencias,
            f"Implementación de {proyecto}",
        )

        if acciones["instalacion"]:
            agregar_sugerencia(
                sugerencias,
                f"Instalación y puesta en operación de {proyecto}",
            )

        if acciones["suministro"]:
            agregar_sugerencia(
                sugerencias,
                f"Suministro de equipamiento para {proyecto}",
            )

    # Si no reconocimos ninguna categoría, únicamente usamos
    # el texto original cuando realmente parece un título corto.
    if not sugerencias and titulo_existente_es_util(texto):
        agregar_sugerencia(
            sugerencias,
            limpiar_titulo_existente(texto),
        )

    # Último recurso.
    if not sugerencias:
        agregar_sugerencia(
            sugerencias,
            "Suministro e implementación de solución tecnológica",
        )

    return sugerencias[:3]