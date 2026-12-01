"""Catálogos de captura preliminar de ingresos. No emite CFDI ni registra cobros."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import Count, Sum

METODOS = {"PUE": "Pago en una sola exhibición", "PPD": "Pago en parcialidades o diferido"}
FORMAS = dict([("01", "Efectivo"), ("02", "Cheque nominativo"),
    ("03", "Transferencia electrónica de fondos"), ("04", "Tarjeta de crédito"),
    ("05", "Monedero electrónico"), ("06", "Dinero electrónico"), ("08", "Vales de despensa"),
    ("12", "Dación en pago"), ("13", "Pago por subrogación"), ("14", "Pago por consignación"),
    ("15", "Condonación"), ("17", "Compensación"), ("23", "Novación"), ("24", "Confusión"),
    ("25", "Remisión de deuda"), ("26", "Prescripción o caducidad"),
    ("27", "A satisfacción del acreedor"), ("28", "Tarjeta de débito"),
    ("29", "Tarjeta de servicios"), ("31", "Intermediario pagos"), ("99", "Por definir")])
REG_GENERAL = "601 603 606 612 620 621 622 623 624 625 626"
REG_DEDUCCIONES = "605 606 608 611 612 614 607 615 625"
REG_SIN_EFECTOS = "601 603 605 606 607 608 610 611 612 614 615 616 620 621 622 623 624 625 626"
# Solo usos para documentos de ingreso; CP01 y CN01 son de otros tipos.
USOS = {codigo: (nombre, REG_GENERAL, False) for codigo, nombre in [
    ("G01", "Adquisición de mercancías"), ("G03", "Gastos en general"),
    ("I01", "Construcciones"), ("I02", "Mobiliario y equipo de oficina por inversiones"),
    ("I03", "Equipo de transporte"), ("I04", "Equipo de cómputo y accesorios"),
    ("I05", "Dados, troqueles, moldes, matrices y herramental"),
    ("I06", "Comunicaciones telefónicas"), ("I07", "Comunicaciones satelitales"),
    ("I08", "Otra maquinaria y equipo")]}
USOS.update({codigo: (nombre, REG_DEDUCCIONES, True) for codigo, nombre in [
    ("D01", "Honorarios médicos, dentales y gastos hospitalarios"),
    ("D02", "Gastos médicos por incapacidad o discapacidad"), ("D03", "Gastos funerales"),
    ("D04", "Donativos"), ("D05", "Intereses reales de créditos hipotecarios"),
    ("D06", "Aportaciones voluntarias al SAR"), ("D07", "Primas por seguros de gastos médicos"),
    ("D08", "Gastos de transportación escolar obligatoria"),
    ("D09", "Depósitos para ahorro o planes de pensiones"), ("D10", "Pagos por servicios educativos")]})
USOS["S01"] = ("Sin efectos fiscales", REG_SIN_EFECTOS, False)
CAMPOS = ("metodo_pago", "forma_pago", "uso_cfdi")


def normalizar_condiciones(datos, receptor=None, *, completas=False):
    datos = datos or {}
    if not isinstance(datos, dict):
        raise ValidationError("Las condiciones de pago no son válidas.")
    metodo, forma, uso = (str(datos.get(k) or "").strip().upper() for k in CAMPOS)
    if metodo and metodo not in METODOS:
        raise ValidationError("Selecciona un método de pago del catálogo.")
    if forma and forma not in FORMAS:
        raise ValidationError("Selecciona una forma de pago válida para ingresos.")
    if metodo == "PPD":
        if forma not in ("", "99"):
            raise ValidationError("PPD requiere forma de pago 99 — Por definir.")
        forma = "99"
    if metodo == "PUE" and forma == "99":
        raise ValidationError("PUE requiere una forma de pago distinta de 99.")
    if uso:
        if uso not in USOS:
            raise ValidationError("Selecciona un uso CFDI válido para ingresos.")
        if not receptor:
            raise ValidationError("Registra primero los datos fiscales del receptor.")
        rfc = str(receptor.get("rfc", "")).upper()
        regimen = str(receptor.get("regimen_fiscal", ""))
        _, regimenes, solo_fisica = USOS[uso]
        if (regimen not in regimenes.split() or (solo_fisica and len(rfc) != 13)
                or (rfc in ("XAXX010101000", "XEXX010101000") and uso != "S01")):
            raise ValidationError("El uso CFDI no es compatible con el régimen o RFC del receptor.")
    if completas and not all((metodo, forma, uso)):
        raise ValidationError("Completa método de pago, forma de pago y uso CFDI.")
    return {k: v for k, v in zip(CAMPOS, (metodo, forma, uso)) if v}


def desde_post(datos):
    return {k: datos.get(k, "") for k in CAMPOS}


def etiqueta(campo, clave):
    catalogo = {"metodo_pago": METODOS, "forma_pago": FORMAS, "uso_cfdi": USOS}[campo]
    nombre = catalogo.get(clave)
    if isinstance(nombre, tuple): nombre = nombre[0]
    return f"{clave} — {nombre}" if nombre else "Pendiente de definir"


def resumen_pagos(cotizacion):
    if cotizacion is None:
        return None
    # Solo registros de pago de esta versión; no se generan ni asignan cobros fiscales.
    pagos = cotizacion.pagos.aggregate(monto=Sum("monto"), cantidad=Count("pk"))
    recibido = pagos["monto"] or Decimal("0.00")
    saldo = cotizacion.total - recibido
    from apps.ventas.models import ControlAnticipoCotizacion
    control = ControlAnticipoCotizacion.objects.filter(cotizacion=cotizacion).first()
    consistente = saldo >= 0 and (control is None or control.monto_recibido == recibido)
    return {"recibido": recibido, "saldo": saldo, "total": cotizacion.total,
            "consistente": consistente,
            "sugerencia": ("PUE" if saldo == 0 and pagos["cantidad"] == 1 else "PPD") if consistente else ""}


def contexto_condiciones(datos=None, receptor=None, cotizacion=None):
    return {"condiciones": datos or {}, "metodos_pago": METODOS.items(),
            "formas_pago": FORMAS.items(), "usos_cfdi": USOS.items(),
            "regimen_condiciones": (receptor or {}).get("regimen_fiscal", ""),
            "rfc_condiciones": (receptor or {}).get("rfc", ""),
            "resumen_pagos": resumen_pagos(cotizacion)}
