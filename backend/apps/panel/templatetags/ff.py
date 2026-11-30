from django import template

register = template.Library()


@register.filter
def cop(value):
    """Pesos colombianos enteros con separador de miles: 280000 → $280.000"""
    try:
        n = int(value)
        return ("−$" if n < 0 else "$") + f"{abs(n):,}".replace(",", ".")
    except (TypeError, ValueError):
        return value


@register.filter
def km(value):
    try:
        return f"{int(value):,}".replace(",", ".") + " km"
    except (TypeError, ValueError):
        return value


@register.filter
def pct(value):
    """Decimal o None: 60.5 → «60,5 %»; sin ingreso → «—» (no se inventa)."""
    return "—" if value is None else f"{value} %".replace(".", ",")


@register.simple_tag
def cell(value, kind):
    """Celda de reporte según el tipo de columna."""
    if value is None or value == "":
        return "—" if kind in ("pct", "money") and value is None else ""
    if kind == "money":
        return cop(value)
    if kind == "pct":
        return pct(value)
    if kind in ("int", "km") and isinstance(value, int):
        return f"{value:,}".replace(",", ".")
    if kind == "date" and hasattr(value, "astimezone"):
        return value.strftime("%d/%m/%Y %H:%M")  # la vista ya lo convirtió a la zona de la empresa
    return value


@register.filter
def millones(value):
    """Etiqueta corta de eje: 1250000 → «1,3 M»; 850000 → «850 mil»."""
    n = int(value)
    if n >= 1_000_000:
        tenths = (n + 50_000) // 100_000
        return f"{tenths // 10},{tenths % 10} M"
    return f"{(n + 500) // 1000} mil" if n >= 1000 else str(n)


@register.filter
def km_decimal(value):
    return f"{value} km".replace(".", ",")


@register.filter
def kmh(value):
    return "—" if value is None else f"{value} km/h"
