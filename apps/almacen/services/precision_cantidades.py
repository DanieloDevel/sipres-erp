from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError


def metraje_decimal(valor, *, permite_cero=False):
    """Metros exactos, sin conversión implícita de unidades ni floats."""
    if isinstance(valor, (bool, float)) or not isinstance(valor, (str, int, Decimal)):
        raise ValidationError("Captura el metraje en metros mediante un decimal exacto.")
    try:
        cantidad = Decimal(valor)
        if not cantidad.is_finite() or cantidad < 0 or (cantidad == 0 and not permite_cero):
            raise ValidationError("Metraje fuera de rango.")
        if cantidad > Decimal("9999999999.999"):
            raise ValidationError("Metraje fuera de rango.")
        normalizado = cantidad.quantize(Decimal("0.001"))
        if normalizado != cantidad:
            raise ValidationError("El metraje admite hasta tres decimales significativos.")
        return normalizado
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise ValidationError("Metraje inválido.") from exc
