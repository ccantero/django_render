"""Argentine Spanish formatting for human-visible Trader decimals."""

from decimal import Decimal, InvalidOperation

from django import template


register = template.Library()


@register.filter
def es_ar_decimal(value, minimum_places=0):
    """Group thousands and preserve all significant fractional digits."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return ""
    if not number.is_finite():
        return ""

    whole, _, fraction = format(number, ",f").partition(".")
    whole = whole.replace(",", ".")
    fraction = fraction.rstrip("0").ljust(minimum_places, "0")
    return f"{whole},{fraction}" if fraction else whole
