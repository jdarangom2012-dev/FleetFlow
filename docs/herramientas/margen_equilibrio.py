"""Margen bruto y punto de equilibrio con los precios del documento 06. Reproducible:

    py -3.12 docs/herramientas/margen_equilibrio.py > docs/sprint-05/02-margen-equilibrio.md

Costos: los de «FleetFlow AI – Estrategia de precios por vehículo» (supuestos, no cotizaciones), reasignados al
reparto de funciones del documento 06: sin GPS ni mapas en Esencial; voz y OCR solo en Inteligente AI.
"""

import sys
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal as D

sys.stdout.reconfigure(encoding="utf-8", newline="\n")

PRICE = {"Esencial": 15000, "Profesional": 30000, "Inteligente AI": 50000}
COST = {  # COP por vehículo al mes, sin pasarela
    "Esencial": {"Nube": 2050, "Soporte": 2460},
    "Profesional": {"Nube": 2460, "GPS propio": 1230, "Google Maps": 2700, "Soporte": 4100},
    "Inteligente AI": {"Nube": 3280, "GPS propio": 1640, "Google Maps": 3300, "Voz": 1640, "OCR": 3690, "Soporte": 7380},
}
GATEWAY = D("0.035")  # supuesto; hoy no hay pasarela contratada
FIXED = 45_000_000
FLEET = 15  # empresa típica
TIERS = [(1, 9, 0), (10, 24, 5), (25, 49, 10), (50, 99, 15)]
MIXES = {
    "Supuesto anterior (30/55/15)": (30, 55, 15),
    "Más Esencial (60/35/5)": (60, 35, 5),
    "Todo Esencial": (100, 0, 0),
    "Todo Profesional": (0, 100, 0),
    "Todo Inteligente AI": (0, 0, 100),
}


def discount_rate(n):
    return sum(D(max(0, min(n, hi) - lo + 1)) * D(p) for lo, hi, p in TIERS) / D(100) / D(n)


def cop(x):
    return "$" + f"{int(D(x).quantize(D(1), ROUND_HALF_UP)):,}".replace(",", ".")


def pct(x):
    return f"{(D(x) * 100).quantize(D('0.1'), ROUND_HALF_UP)} %".replace(".", ",")


def unit(plan, off=D(0), scale=D(1), only=()):
    """(ingreso, costo) por vehículo con un descuento y un multiplicador sobre algunos costos."""
    income = D(PRICE[plan]) * (1 - off)
    cost = sum(D(v) * (scale if k in only else 1) for k, v in COST[plan].items())
    return income, cost + income * GATEWAY


def blended(mix, off=D(0), scale=D(1), only=()):
    inc = cost = D(0)
    for plan, w in zip(PRICE, mix, strict=True):
        i, c = unit(plan, off, scale, only)
        inc += i * w / 100
        cost += c * w / 100
    return inc, cost


def breakeven(inc, cost):
    m = inc - cost
    return int((D(FIXED) / m).to_integral_value(ROUND_CEILING)) if m > 0 else None


def num(n):
    return f"{n:,}".replace(",", ".") if n is not None else "No se alcanza"


off15 = discount_rate(FLEET)
base = blended((30, 55, 15))
be = breakeven(*base)
print(f"""# Margen y punto de equilibrio con los precios del documento 06

Generado con `docs/herramientas/margen_equilibrio.py`. **Son estimaciones sobre supuestos, no cotizaciones**: solo los precios de Google son de tarifa publicada; nube, voz, OCR, soporte, pasarela (3,5 %) y el costo fijo ({cop(FIXED)} al mes) vienen del documento de estrategia de precios y están por confirmar. Antes de impuestos y sin descuento anual.

## Resultado
Con la mezcla que ya se usaba (30 % Esencial, 55 % Profesional, 15 % Inteligente AI), cada vehículo deja {cop(base[0] - base[1])} al mes ({pct((base[0] - base[1]) / base[0])} de margen bruto) y el equilibrio pasa de unos 1.700 a **unos {num(be)} vehículos**. Los precios siguen sin cerrarse hasta que decidas con estos números.

## Margen por plan
| Plan | Precio | Costo variable | Margen | Margen bruto | Equilibrio si todos fueran de ese plan |
|---|---:|---:|---:|---:|---:|""")
for p in PRICE:
    i, c = unit(p)
    print(f"| {p} | {cop(i)} | {cop(c)} | {cop(i - c)} | {pct((i - c) / i)} | {num(breakeven(i, c))} vehículos |")
print("""
Costos de cada plan (COP por vehículo al mes, sin pasarela):

| Concepto | Esencial | Profesional | Inteligente AI |
|---|---:|---:|---:|""")
keys = ["Nube", "GPS propio", "Google Maps", "Voz", "OCR", "Soporte"]
for k in keys:
    print(f"| {k} | " + " | ".join(cop(COST[p].get(k, 0)) for p in PRICE) + " |")
print(f"""
## Equilibrio según la mezcla de planes
«Con descuento» supone empresas de {FLEET} vehículos y los tramos marginales propuestos activos ({pct(off15)} de descuento efectivo).

| Mezcla (Esencial / Profesional / Inteligente AI) | Ingreso por vehículo | Margen bruto | Equilibrio | Con descuento |
|---|---:|---:|---:|---:|""")
for name, mix in MIXES.items():
    i, c = blended(mix)
    print(f"| {name} | {cop(i)} | {pct((i - c) / i)} | {num(breakeven(i, c))} | {num(breakeven(*blended(mix, off15)))} |")
print("""
## Qué más lo mueve (mezcla 30/55/15)
| Escenario | Margen bruto | Equilibrio |
|---|---:|---:|""")
for name, scale, only in [
    ("Base", D(1), ()),
    ("Se duplica el uso de voz y OCR", D(2), ("Voz", "OCR")),
    ("Se duplica el uso de Google Maps", D(2), ("Google Maps",)),
    ("El soporte cuesta la mitad", D("0.5"), ("Soporte",)),
    ("El soporte cuesta el doble", D(2), ("Soporte",)),
]:
    i, c = blended((30, 55, 15), scale=scale, only=only)
    print(f"| {name} | {pct((i - c) / i)} | {num(breakeven(i, c))} |")
print(f"""
Con un costo fijo distinto, el equilibrio cambia en proporción: cada $10.000.000 menos al mes son unos {num(int(D(10_000_000) / (base[0] - base[1])))} vehículos menos.

## Lo que estos números no incluyen
- **Asistente, anomalías y reportes inteligentes** del plan Inteligente AI: no hay costo estimado. Su margen real será menor que el de la tabla; las cuotas se definen cuando se midan.
- **Implementación y capacitación gratuitas** y los **30 días de prueba** del documento 06: son costo de adquisición, no están en el margen.
- **Impuestos**, cartera que no se paga y el costo de adquirir clientes.
- **Cuotas gratis de Google**: al principio el costo real de mapas es casi cero, así que el margen inicial es mejor que el de la tabla.

## Comparación con el análisis anterior
El 66 % y los 1.700 vehículos salían de otros precios (25.000 / 49.000 / 75.000), con voz y OCR dentro de Profesional y un 12 % promedio de descuento. No son comparables uno a uno, pero el cambio principal es el ingreso: de $40.200 por vehículo (ya con descuento) a {cop(base[0])} (sin descuento).
""", end="")
