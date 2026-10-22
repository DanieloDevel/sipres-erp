from decimal import Decimal, InvalidOperation


def _texto(valor, default="—"):
    if valor in (None, ""):
        return default
    return str(valor)


def _moneda(valor):
    try:
        return f"${Decimal(str(valor or 0)):,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        return _texto(valor)


def _clave_partida(partida, indice):
    return str(partida.get("id") or f"partida-{partida.get('partida', indice)}")


def _normalizar_snapshot(snapshot):
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    cliente = snapshot.get("cliente") if isinstance(snapshot.get("cliente"), dict) else {}
    expediente = snapshot.get("expediente") if isinstance(snapshot.get("expediente"), dict) else {}
    partidas = []
    for indice, original in enumerate(snapshot.get("partidas") or [], 1):
        partida = original if isinstance(original, dict) else {}
        partidas.append({
            "clave": _clave_partida(partida, indice),
            "partida": partida.get("partida") or indice,
            "concepto": _texto(partida.get("producto") or partida.get("nombre_concepto") or partida.get("descripcion")),
            "descripcion": _texto(partida.get("descripcion"), ""),
            "cantidad": _texto(partida.get("cantidad"), "0"),
            "unidad": _texto(partida.get("unidad"), ""),
            "precio_unitario": _moneda(partida.get("precio_unitario")),
            "importe": _moneda(partida.get("importe")),
            "sin_costo_adicional": bool(partida.get("sin_costo_adicional")),
            "observaciones": _texto(partida.get("observaciones"), ""),
            "campos_cambiados": [],
            "tipo_cambio": "",
        })
    return {
        "disponible": bool(snapshot),
        "folio": _texto(snapshot.get("folio")),
        "version": _texto(snapshot.get("version")),
        "estado": _texto(snapshot.get("estado")),
        "cliente": _texto(cliente.get("nombre")),
        "expediente": _texto(expediente.get("folio")),
        "asunto": _texto(snapshot.get("asunto")),
        "tipo_formato": _texto(snapshot.get("tipo_formato")),
        "condicion_pago": _texto(snapshot.get("condicion_pago")),
        "tiempo_entrega": _texto(snapshot.get("tiempo_entrega")),
        "condiciones_comerciales": _texto(snapshot.get("condiciones_comerciales"), ""),
        "subtotal": _moneda(snapshot.get("subtotal")),
        "iva": _moneda(snapshot.get("iva")),
        "total": _moneda(snapshot.get("total")),
        "campos_cambiados": [],
        "partidas": partidas,
    }


def _marcar_diferencias(antes, despues):
    resumen = []
    generales = (
        ("asunto", "Asunto"),
        ("condicion_pago", "Condición de pago"),
        ("tiempo_entrega", "Tiempo de entrega"),
        ("condiciones_comerciales", "Condiciones comerciales"),
        ("subtotal", "Subtotal"),
        ("iva", "IVA"),
        ("total", "Total"),
    )
    for campo, etiqueta in generales:
        if antes[campo] != despues[campo]:
            antes["campos_cambiados"].append(campo)
            despues["campos_cambiados"].append(campo)
            resumen.append({"titulo": etiqueta, "detalle": f"{antes[campo]} → {despues[campo]}"})

    mapa_antes = {p["clave"]: p for p in antes["partidas"]}
    mapa_despues = {p["clave"]: p for p in despues["partidas"]}
    for clave in mapa_antes.keys() | mapa_despues.keys():
        anterior = mapa_antes.get(clave)
        posterior = mapa_despues.get(clave)
        if anterior is None:
            posterior["tipo_cambio"] = "agregada"
            resumen.append({"titulo": f"Partida {posterior['partida']} agregada", "detalle": posterior["concepto"]})
            continue
        if posterior is None:
            anterior["tipo_cambio"] = "eliminada"
            resumen.append({"titulo": f"Partida {anterior['partida']} eliminada", "detalle": anterior["concepto"]})
            continue
        cambios = []
        for campo, etiqueta in (
            ("concepto", "Concepto"), ("descripcion", "Descripción"),
            ("cantidad", "Cantidad"), ("unidad", "Unidad"),
            ("sin_costo_adicional", "Sin costo adicional"),
            ("precio_unitario", "Precio"), ("importe", "Importe"),
        ):
            if anterior[campo] != posterior[campo]:
                anterior["campos_cambiados"].append(campo)
                posterior["campos_cambiados"].append(campo)
                cambios.append(f"{etiqueta}: {anterior[campo]} → {posterior[campo]}")
        if cambios:
            anterior["tipo_cambio"] = posterior["tipo_cambio"] = "modificada"
            resumen.append({"titulo": f"Partida {posterior['partida']} · {posterior['concepto']}", "detalle": " · ".join(cambios)})
    return resumen


def presentar_correccion(correccion):
    antes = _normalizar_snapshot(correccion.snapshot_antes)
    despues = _normalizar_snapshot(correccion.snapshot_despues)
    resumen = _marcar_diferencias(antes, despues) if despues["disponible"] else []
    return {"registro": correccion, "antes": antes, "despues": despues, "resumen": resumen}
