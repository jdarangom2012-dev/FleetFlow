from django import template

register = template.Library()


@register.filter
def cop(value):
    """Pesos colombianos enteros con separador de miles: 280000 → $280.000"""
    try:
        return "$" + f"{int(value):,}".replace(",", ".")
    except (TypeError, ValueError):
        return value


@register.filter
def km(value):
    try:
        return f"{int(value):,}".replace(",", ".") + " km"
    except (TypeError, ValueError):
        return value
