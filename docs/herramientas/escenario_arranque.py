"""Escenario realista de arranque pequeño en Medellín (recomendación para los costos fijos y de soporte). Reproducible:

    py -3.12 docs/herramientas/escenario_arranque.py > docs/sprint-06/02-escenario-arranque.md

Diferencia con `margen_equilibrio.py`: el soporte deja de ser un costo por vehículo y pasa a ser personas
(costo escalonado), porque así se paga de verdad. Sumarlo en los dos lados lo contaría dos veces.
"""

import sys
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal as D

sys.stdout.reconfigure(encoding="utf-8", newline="\n")

PRICE = {"Esencial": 15000, "Profesional": 30000, "Inteligente AI": 50000}
VARIABLE = {"Esencial": 2050, "Profesional": 2460 + 1230 + 2700, "Inteligente AI": 3280 + 1640 + 3300 + 1640 + 3690}  # sin soporte
GATEWAY = D("0.035")
MIX = (30, 55, 15)
LOAD = D("1.52")  # supuesto: prestaciones, seguridad social y auxilio sobre el salario
SUPPORT_SALARY = 2_200_000
PER_AGENT = 800  # vehículos que atiende una persona (supuesto)
OLD = 45_000_000


def agent_cost():
    return int((D(SUPPORT_SALARY) * LOAD).quantize(D(10000), ROUND_HALF_UP))


SCENARIOS = {
    "Solo fundador": {"Fundador (retiro mensual)": 4_000_000, "Nube base, dominio y correo": 900_000, "Herramientas de desarrollo": 600_000, "Contador y legal": 700_000, "Mercadeo": 800_000},
    "Arranque pequeño (recomendado)": {"Fundador (retiro mensual)": 6_000_000, "Nube base, dominio y correo": 1_200_000, "Herramientas de desarrollo": 800_000, "Contador y legal": 1_000_000, "Mercadeo": 1_500_000, "Comisiones y ventas": 1_500_000, "Imprevistos": 1_000_000},
    "Con un desarrollador": {"Fundador (retiro mensual)": 7_000_000, "Desarrollador (3.500.000 + carga)": int(3_500_000 * LOAD), "Nube base, dominio y correo": 1_500_000, "Herramientas de desarrollo": 1_200_000, "Contador y legal": 1_200_000, "Mercadeo": 2_500_000, "Comisiones y ventas": 2_500_000, "Imprevistos": 1_500_000},
}
AGENTS_MIN = {"Solo fundador": 0, "Arranque pequeño (recomendado)": 1, "Con un desarrollador": 1}


def unit(plan, factor=D(1)):
    p = D(PRICE[plan])
    return p * (1 - GATEWAY) - D(VARIABLE[plan]) * factor


def blended(mix=MIX, factor=D(1)):
    return sum(unit(p, factor) * w for p, w in zip(PRICE, mix, strict=True)) / 100


def income(mix=MIX):
    return sum(D(PRICE[p]) * w for p, w in zip(PRICE, mix, strict=True)) / 100


def agents(name, n):
    return max(AGENTS_MIN[name], -(-n // PER_AGENT) if AGENTS_MIN[name] else 0)


def fixed(name, n):
    return sum(SCENARIOS[name].values()) + agents(name, n) * agent_cost()


def breakeven(name, m):
    """Primer número de vehículos que cubre los costos (el soporte sube por escalones)."""
    for n in range(1, 20000):
        if m * n >= fixed(name, n):
            return n
    return None


def stable(name, m):
    """Desde cuántos vehículos ya no se vuelve a perder al contratar la siguiente persona de soporte."""
    last = 0
    for n in range(1, 6000):
        if m * n < fixed(name, n):
            last = n
    return last + 1


def cop(x):
    v = int(D(x).quantize(D(1), ROUND_HALF_UP))
    return ("−$" if v < 0 else "$") + f"{abs(v):,}".replace(",", ".")


def num(n):
    return f"{n:,}".replace(",", ".")


def pct(x):
    return f"{(D(x) * 100).quantize(D('0.1'), ROUND_HALF_UP)} %".replace(".", ",")


REC = "Arranque pequeño (recomendado)"
m = blended()
be = breakeven(REC, m)
print(f"""# Escenario de arranque pequeño en Medellín: costos, margen y equilibrio

Generado con `docs/herramientas/escenario_arranque.py`. Juan delegó estos supuestos el 2026-11-30. **Los precios siguen siendo provisionales** hasta tener cifras reales.

## Recomendación
Para arrancar, usa un costo fijo de **{cop(fixed(REC, 1))} al mes**: el fundador, una persona de soporte e implementación, y los gastos básicos. Con los precios del documento 06 y la mezcla 30/55/15, el equilibrio queda en **{num(be)} vehículos**, por ejemplo {-(-be // 15)} empresas de 15. Al contratar la segunda persona de soporte vuelve a perder un poco, y desde **{num(stable(REC, m))} vehículos** ya no. Con el supuesto anterior de {cop(OLD)} eran 2.611 (aquel cálculo cobraba el soporte por vehículo, así que no es idéntico).

Los precios del documento 06 son viables con un equipo pequeño, pero hay que financiar el camino: con 100 vehículos se pierden {cop(abs(m * 100 - fixed(REC, 100)))} al mes y con 300, {cop(abs(m * 300 - fixed(REC, 300)))}. El piloto conviene hacerlo con el costo de «Solo fundador».

## Costos fijos por escenario (COP al mes)
| Concepto | {" | ".join(SCENARIOS)} |
|---|{"---:|" * len(SCENARIOS)}""")
keys = []
for s in SCENARIOS.values():
    keys += [k for k in s if k not in keys]
for k in keys:
    print(f"| {k} | " + " | ".join(cop(s.get(k, 0)) for s in SCENARIOS.values()) + " |")
print(f"| Soporte: {cop(agent_cost())} por persona | " + " | ".join(f"{cop(AGENTS_MIN[n] * agent_cost())}" for n in SCENARIOS) + " |")
print("| **Total al arrancar** | " + " | ".join(f"**{cop(fixed(n, 1))}**" for n in SCENARIOS) + " |")
print("| **Equilibrio (vehículos)** | " + " | ".join(f"**{num(breakeven(n, m))}**" for n in SCENARIOS) + " |")
print("| Sin volver a perder al crecer el soporte, desde | " + " | ".join(num(stable(n, m)) for n in SCENARIOS) + " |")
print(f"""
En «Solo fundador», el fundador atiende el soporte: sirve para el piloto, no para crecer. En los otros, hay una persona de soporte por cada {PER_AGENT} vehículos.

## Margen por plan, sin el soporte
| Plan | Precio | Costo variable (con pasarela) | Margen | Margen bruto |
|---|---:|---:|---:|---:|""")
for p, price in PRICE.items():
    u = unit(p)
    print(f"| {p} | {cop(price)} | {cop(price - u)} | {cop(u)} | {pct(u / price)} |")
print(f"| Mezcla 30/55/15 | {cop(income())} | {cop(income() - m)} | {cop(m)} | {pct(m / income())} |")
print(f"""
Este margen es más alto que el 60,5 % del Sprint 05 porque el soporte ahora está en los costos fijos. No es que se gane más.

## Resultado mensual del escenario recomendado
| Vehículos | Ingreso | Costo fijo con soporte | Resultado |
|---:|---:|---:|---:|""")
for n in (100, 200, 300, 500, 800, 1000, 1500):
    print(f"| {num(n)} | {cop(income() * n)} | {cop(fixed(REC, n))} | {cop(m * n - fixed(REC, n))} |")
print("""
## Qué más mueve el equilibrio (escenario recomendado)
| Cambio | Equilibrio |
|---|---:|""")
rows = [("Base", MIX, D(1), 0)]
for label, mix, factor in [
    ("Más Esencial (60/35/5)", (60, 35, 5), D(1)),
    ("Todo Esencial", (100, 0, 0), D(1)),
    ("Todo Profesional", (0, 100, 0), D(1)),
    ("Los costos variables se duplican", MIX, D(2)),
]:
    print(f"| {label} | {num(breakeven(REC, blended(mix, factor)))} |")
per5 = int((D(5_000_000) / m).to_integral_value(ROUND_CEILING))
print(f"| Cada $5.000.000 más de costo fijo | +{num(per5)} |")
print(f"""
## Supuestos y de dónde salen
| Supuesto | Valor | Origen |
|---|---|---|
| Salario mínimo 2026 | $1.750.905 + $249.095 de auxilio | [Decreto 1470 de 2025](https://cancilleria.gov.co/normograma/compilacion/docs/decreto_1470_2025.htm). Hubo reportes de una suspensión provisional: confirmar antes de liquidar nómina |
| Salario de soporte | {cop(SUPPORT_SALARY)} | Anuncios de Medellín entre 1,75 y 2,5 millones ([ejemplo](https://www.elempleo.com/co/ofertas-trabajo/analista-de-mesa-de-ayuda-soporte-nivel-1-sistema-pos-medellin-1886738301)); son avisos, no una encuesta |
| Salario de desarrollador | $3.500.000 | Un aviso de [backend Python](https://www.magneto365.com/co/empleos/desarrolladora-backend-python-area-de-tecnologia-1626527884-1-932977). Muestra muy pequeña |
| Carga sobre el salario | {LOAD}× | **Supuesto mío**: confírmalo con tu contador |
| Vehículos por persona de soporte | {PER_AGENT} | **Supuesto mío**: se mide en el piloto |
| Pasarela | 3,5 % | Redondeo conservador del [2,65 % + $700 + IVA](https://www.bancolombia.com/pagos/datafono) que se publica para Wompi. Con transferencia directa sería casi cero |
| Retiro del fundador, mercadeo, contador, ventas e imprevistos | Ver la tabla | **Supuestos míos** |
| Nube, GPS, mapas, voz y OCR por vehículo | Iguales al Sprint 05 | Documento de estrategia de precios; solo Google es tarifa publicada |

No se incluyen impuestos, la prueba de 30 días, la capacitación gratuita, cartera sin pagar, ni el asistente, las anomalías y los reportes inteligentes del plan Inteligente AI.

## Qué dato real cambia más la respuesta
1. Cuánto necesita retirar el fundador y si habrá un desarrollador contratado.
2. Cuántos vehículos atiende una persona de soporte (se mide en el piloto).
3. Cuántos clientes eligen Esencial: su margen por vehículo es menos de la mitad del de Inteligente AI.
""", end="")
