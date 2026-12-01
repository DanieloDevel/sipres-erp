"""Sugerencias de abreviaturas comerciales, nunca autorizaciones fiscales.

Las equivalencias NO se aplican solas: el operador selecciona la unidad,
la base operativa decide si está habilitada, y el servidor valida al guardar.
No confundir símbolos de unidad con clases de concepto de CFDI.
"""
import unicodedata

_ALIAS_POR_CLAVE = {
    "MTR": ("MTR", "M", "MT", "MTS", "METRO", "METROS"),
    "LTR": ("LTR", "L", "LT", "LTS", "LITRO", "LITROS"),
    "H87": ("H87", "PZ", "PZA", "PZAS", "PIEZA", "PIEZAS"),
    "E48": ("E48", "SERV", "SERVICIO", "SERVICIOS"),
    "KGM": ("KGM", "KG", "KGS", "KILO", "KILOS", "KILOGRAMO", "KILOGRAMOS"),
    "HUR": ("HUR", "HR", "HRS", "HORA", "HORAS"),
}
_ETIQUETAS_ORIENTATIVAS = {
    "MTR": "Metro", "LTR": "Litro", "H87": "Pieza",
    "E48": "Unidad de servicio", "KGM": "Kilogramo", "HUR": "Hora",
}


def normalizar_abreviatura(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "").strip())
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    return texto.upper().replace(".", "").replace(" ", "")


_ALIASES = {
    normalizar_abreviatura(alias): clave
    for clave, alias_list in _ALIAS_POR_CLAVE.items()
    for alias in alias_list
}


def alias_unidades_sat():
    """Copia de las equivalencias para el buscador local de unidades."""
    return dict(_ALIASES)


def sugerir_clave_sat(valor):
    """Devuelve (clave, etiqueta orientativa) o (None, None)."""
    clave = _ALIASES.get(normalizar_abreviatura(valor))
    return (clave, _ETIQUETAS_ORIENTATIVAS[clave]) if clave else (None, None)
