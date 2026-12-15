"""Presentación PDF de prefacturas: sólo construye datos visuales, sin operaciones fiscales."""
from decimal import Decimal, ROUND_HALF_UP
from django.utils import timezone
from .condiciones_pago import etiqueta

_UNIDADES = (
    "", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE",
    "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE", "TRECE", "CATORCE",
    "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE",
    "VEINTE", "VEINTIUNO", "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO",
    "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO", "VEINTINUEVE",
)
_DECENAS = ("", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA")
_CENTENAS = ("", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS", "OCHOCIENTOS", "NOVECIENTOS")


def _menor_mil(n):
    if not n:
        return ""
    if n == 100:
        return "CIEN"
    partes = []
    if n >= 100:
        partes.append(_CENTENAS[n // 100])
        n %= 100
    if n >= 30:
        decena, unidad = divmod(n, 10)
        partes.append(_DECENAS[decena] + (" Y " + _UNIDADES[unidad] if unidad else ""))
    elif n:
        partes.append(_UNIDADES[n])
    return " ".join(partes)


def _apocope(valor):
    if valor == "UNO":
        return "UN"
    return valor.replace("VEINTIUNO", "VEINTIÚN").replace(" Y UNO", " Y UN").replace(" UNO", " UN")


def _entero_letras(n):
    if n == 0:
        return "CERO"
    if n >= 1_000_000_000:
        return str(n)  # Evita convertir falsamente cantidades fuera de la escala de este documento.
    partes = []
    millones, resto = divmod(n, 1_000_000)
    if millones:
        partes.append("UN MILLÓN" if millones == 1 else _apocope(_menor_mil(millones)) + " MILLONES")
    miles, resto = divmod(resto, 1_000)
    if miles:
        partes.append("MIL" if miles == 1 else _apocope(_menor_mil(miles)) + " MIL")
    if resto:
        partes.append(_menor_mil(resto))
    return " ".join(partes)


def letras_pesos(importe):
    dec = Decimal(str(importe or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    entero = int(dec)
    centavos = int((dec - Decimal(entero)) * 100)
    return f"{_apocope(_entero_letras(entero))} PESOS {centavos:02d}/100 M.N."


def dinero(importe):
    return f"{Decimal(str(importe or '0')):,.2f}"


def cantidad(importe):
    valor = Decimal(str(importe or "0"))
    return f"{valor:f}".rstrip("0").rstrip(".") if "." in f"{valor:f}" else f"{valor:f}"


def _emisor(configuracion):
    emisor = configuracion.emisor
    return {
        "nombre": configuracion.razon_social or emisor.alias,
        "rfc": emisor.rfc,
        "regimen": configuracion.regimen_fiscal,
        "cp": configuracion.codigo_postal_expedicion,
        "domicilio": "",  # No existe domicilio completo en ConfiguracionFiscalEmisor.
        "logo_gds": emisor.rfc == "GDD110214R41",
        "alias": emisor.alias,
    }


def _normalizar_conceptos(conceptos, *, borrador):
    resultado = []
    for item in conceptos:
        if borrador:
            clave = item.get("clave_sat") or "Pendiente"
            unidad = item.get("unidad_sat") or "Pendiente"
            precio = item.get("precio_unitario")
            descripcion = item.get("descripcion")
            numero = item.get("numero")
            cant = item.get("cantidad")
            importe = item.get("importe")
            unidad_texto = unidad
        else:
            clave = item.clave_sat or "Pendiente"
            unidad = item.unidad_sat or "Pendiente"
            precio = item.valor_unitario
            descripcion = item.descripcion
            numero = item.numero
            cant = item.cantidad
            importe = item.importe
            unidad_texto = (unidad + " - " + item.unidad_descripcion) if item.unidad_descripcion else unidad
        resultado.append({
            "numero": numero, "clave": clave, "cantidad": cantidad(cant),
            "unidad": unidad_texto, "descripcion": descripcion,
            "precio": dinero(precio), "importe": dinero(importe),
        })
    return resultado


def documento_borrador(preparacion, cotizacion, conceptos, generado_en=None):
    config = preparacion.configuracion_emisor
    fecha = generado_en or timezone.localtime()
    from .receptores import obtener_version_vigente
    version = obtener_version_vigente(cotizacion.cliente_id)
    rec = version.datos_snapshot() if version else {}
    condiciones = preparacion.condiciones_pago or {}
    return {
        "titulo": "Prefactura", "borrador": True, "es_cfdi": False,
        "marca": "PREFACTURA · SIN VALIDEZ FISCAL",
        "numero": f"B-{preparacion.pk}", "fecha": fecha,
        "emisor": _emisor(config),
        "receptor": {"nombre": rec.get("razon_social") or cotizacion.cliente.nombre_comercial, "rfc": rec.get("rfc") or "Pendiente de verificar",
                     "domicilio": rec.get("domicilio_fiscal", ""), "cp": rec.get("codigo_postal_fiscal", ""), "uso": etiqueta("uso_cfdi", condiciones.get("uso_cfdi"))},
        "moneda": "MXN", "forma_pago": etiqueta("forma_pago", condiciones.get("forma_pago")), "metodo_pago": etiqueta("metodo_pago", condiciones.get("metodo_pago")),
        "tipo": "Documento preliminar", "origen": cotizacion.folio_presentacion,
        "conceptos": _normalizar_conceptos(conceptos, borrador=True),
        "subtotal": dinero(cotizacion.subtotal), "iva": dinero(cotizacion.iva),
        "total": dinero(cotizacion.total), "total_letras": letras_pesos(cotizacion.total),
        "observaciones": preparacion.observaciones,
    }


def documento_prefactura(prefactura, conceptos):
    rec = prefactura.receptor_snapshot or {}
    condiciones = prefactura.condiciones_pago or {}
    return {
        "titulo": "Prefactura", "borrador": False, "es_cfdi": False,
        "marca": "PREFACTURA · SIN VALIDEZ FISCAL" if prefactura.es_prefactura_completa else "BORRADOR DE PREFACTURA · SIN VALIDEZ FISCAL",
        "numero": prefactura.identificador_corto,
        "fecha": prefactura.creada_en,
        "emisor": _emisor(prefactura.configuracion_emisor),
        "receptor": {"nombre": rec.get("razon_social") or "Pendiente",
                     "rfc": rec.get("rfc") or "Pendiente",
                     "domicilio": rec.get("domicilio_fiscal") or "",
                     "cp": rec.get("codigo_postal_fiscal") or "",
                     "uso": etiqueta("uso_cfdi", condiciones.get("uso_cfdi"))},
        "moneda": prefactura.moneda,
        "forma_pago": etiqueta("forma_pago", condiciones.get("forma_pago")), "metodo_pago": etiqueta("metodo_pago", condiciones.get("metodo_pago")),
        "tipo": "Documento preliminar",
        "origen": (prefactura.expediente.cotizacion.folio_presentacion
                   if prefactura.expediente.cotizacion_id else (prefactura.solicitud_licitacion.expediente.folio if prefactura.expediente.origen == "LICITACION" else "Independiente")),
        "conceptos": _normalizar_conceptos(conceptos, borrador=False),
        "subtotal": dinero(prefactura.subtotal), "iva": dinero(prefactura.total_impuestos_trasladados),
        "total": dinero(prefactura.total), "total_letras": letras_pesos(prefactura.total),
        "observaciones": prefactura.observaciones,
    }
