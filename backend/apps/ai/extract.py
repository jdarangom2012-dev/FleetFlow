"""Extracción de un gasto desde texto hablado o leído, con reglas en español de Colombia (ADR-028).

Sin modelo de lenguaje: el texto es solo dato, así que una factura no puede dar instrucciones.
Regla central: lo que no se encuentra o es ambiguo queda vacío; nunca se inventa. La persona siempre confirma.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

MAX_TEXT = 5000
MIN_AMOUNT, MAX_AMOUNT = 1000, 50_000_000

UNITS = {
    "cero": 0, "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
    "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
    "diecinueve": 19, "veinte": 20, "veintiun": 21, "veintiuno": 21, "veintidos": 22, "veintitres": 23, "veinticuatro": 24,
    "veinticinco": 25, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40,
    "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200,
    "trescientos": 300, "cuatrocientos": 400, "quinientos": 500, "seiscientos": 600, "setecientos": 700, "ochocientos": 800,
    "novecientos": 900,
}  # fmt: skip
THOUSAND = {"mil", "lucas", "luca"}
MILLION = {"millon", "millones"}

CATEGORIES = {
    "COMBUSTIBLE": r"acpm|diesel|gasolina|tanque\w*|combustible|galon\w*|gal\b|biodiesel|corriente|gnv|eds|estacion de servicio",
    "PEAJE": r"peaje\w*",
    "ALIMENTACION": r"almuerzo\w*|desayuno\w*|comida\w*|restaurante|cena\b|refrigerio\w*|alimentacion|cafeteria|panaderia",
    "PARQUEADERO": r"parqueadero\w*|parqueo|parking",
    "HOSPEDAJE": r"hotel|hospedaje|hostal|alojamiento",
    "LAVADO": r"lavad\w+|lavar\b",
    "LUBRICANTES": r"aceite|lubricante\w*|refrigerante|filtro de aceite",
    "REPUESTOS": r"repuesto\w*|llanta\w*|bateria|pastillas|bombillo\w*|filtro\b|correa",
}
FUEL_TYPES = {
    "ACPM": r"acpm|diesel|biodiesel",
    "EXTRA": r"gasolina extra|\bextra\b",
    "GNV": r"\bgnv\b|gas natural",
    "GASOLINA": r"gasolina|corriente",
}


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFD", (text or "")[:MAX_TEXT].lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def parse_number(raw: str) -> Decimal | None:
    """Formatos de recibo: 120.000 · 120,000 · 120.000,00 · 120,000.00 · 8.500 (miles) · 8,5 (decimal)."""
    s = raw.strip()
    if not re.fullmatch(r"\d[\d.,]*", s) or len(s) > 18:
        return None
    s = s.rstrip(".,")
    seps = [c for c in s if c in ".,"]
    if not seps:
        out = s
    elif len(set(seps)) == 2:
        dec = s[max(s.rfind("."), s.rfind(","))]
        out = s.replace("," if dec == "." else ".", "").replace(dec, ".")
    else:
        head, *tail = s.split(seps[0])
        if len(tail) > 1 or len(tail[0]) == 3:
            if any(len(x) != 3 for x in tail):
                return None  # 12.34.5: no se adivina
            out = head + "".join(tail)
        else:
            out = f"{head}.{tail[0]}"
    try:
        return Decimal(out)
    except InvalidOperation:
        return None


_WORD = re.compile(r"\d[\d.,]*|[a-z]+|\$")


def spoken_numbers(text: str) -> list[tuple[Decimal, int, int, bool]]:
    """Números hablados o escritos: (valor, inicio, fin, trae «mil» o «millones»)."""
    toks = [(m.group(), m.start(), m.end()) for m in _WORD.finditer(text)]
    out, i = [], 0
    while i < len(toks):
        total, cur, seen, scaled, start, j, last_end = Decimal(0), Decimal(0), False, False, toks[i][1], i, toks[i][2]
        prev_digit, lowest = False, None
        while j < len(toks):
            w = toks[j][0]
            if j > i and "\n" in text[last_end : toks[j][1]]:
                break
            if w[0].isdigit():
                n = parse_number(w)
                if n is None or (seen and not scaled):
                    break
                if scaled and n >= 1000:
                    break  # «120 mil 45300»: son dos números
                cur += n
                seen = prev_digit = True
            elif w in UNITS:
                if prev_digit and not scaled:
                    break
                if lowest is not None and (UNITS[w] >= lowest or lowest < 10):
                    break  # «ochenta ciento», «dos tres»: no forman un número
                cur += UNITS[w]
                lowest = UNITS[w] if UNITS[w] >= 100 else 10 if UNITS[w] >= 20 and UNITS[w] % 10 == 0 else 1
                seen = True
            elif w in THOUSAND and (seen or w == "mil") and not (scaled and cur == 0):
                lowest = None
                total += (cur or 1) * 1000
                cur, scaled, seen, prev_digit = Decimal(0), True, True, False
            elif w in MILLION and seen and cur:
                lowest = None
                total += cur * 1_000_000
                cur, scaled, prev_digit = Decimal(0), True, False
            elif w == "y" and seen and j + 1 < len(toks) and toks[j + 1][0] in UNITS:
                j += 1
                continue
            elif w == "medio" and j + 1 < len(toks) and toks[j + 1][0] in MILLION and not seen:
                cur, seen = Decimal("0.5"), True
            else:
                break
            last_end = toks[j][2]
            j += 1
        if seen:
            out.append((total + cur, start, last_end, scaled))
            i = max(j, i + 1)
        else:
            i += 1
    return out


def _categories(t: str) -> list[str]:
    hits = [c for c, rx in CATEGORIES.items() if re.search(rf"\b(?:{rx})", t)]
    if "LUBRICANTES" in hits and "REPUESTOS" in hits and not re.search(CATEGORIES["REPUESTOS"].replace(r"|filtro\b", ""), t):
        hits.remove("REPUESTOS")
    return hits


def _date(t: str, today: date) -> date | None:
    found = set()
    for m in re.finditer(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b|\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", t):
        y, mo, d = (m[1], m[2], m[3]) if m[1] else (m[6], m[5], m[4])  # en Colombia el día va primero
        try:
            v = date(int(y), int(mo), int(d))
        except ValueError:
            continue
        if today - timedelta(days=366) <= v <= today + timedelta(days=1):
            found.add(v)
    return found.pop() if len(found) == 1 else None


def _amount(values: list[Decimal]) -> tuple[int | None, list[int]]:
    """Un solo valor posible se propone; varios quedan como alternativas."""
    ints = sorted({int(v) for v in values if v == v.to_integral_value() and MIN_AMOUNT <= v <= MAX_AMOUNT})
    return (ints[0], []) if len(ints) == 1 else (None, ints[:4])


AMOUNT_BEFORE = re.compile(r"(?:\$|por|pague|pagamos|costo|valio|valor|fueron|total|gaste|son|de)\s*(?:de\s+)?\$?\s*$")


def _voice(t: str) -> dict:
    money, small, quantity, odometer = [], [], None, None
    for value, start, end, scaled in spoken_numbers(t):
        after, before = t[end : end + 25].lstrip(), t[max(0, start - 30) : start]
        if m := re.match(r"(galon\w*|gal\b|litros?|lts?\b)", after):
            quantity = (value, "GAL" if m[1].startswith("gal") else "L")
        elif re.match(r"(kilometros?|kms?\b)", after) or re.search(r"(odometro|kilometraje|tablero)\D{0,15}$", before):
            odometer = value
        elif scaled or re.match(r"(pesos|cop)", after) or AMOUNT_BEFORE.search(before):
            (money if value >= MIN_AMOUNT else small).append(value)
        elif value >= MIN_AMOUNT:
            money.append(value)
    amount, alternatives = _amount(money)
    warnings = []
    if alternatives:
        warnings.append("Escuché más de un valor. Elige el correcto.")
    elif amount is None and small:
        alternatives = sorted({int(v * 1000) for v in small if v > 0 and v * 1000 <= MAX_AMOUNT and v == v.to_integral_value()})[:4]
        if alternatives:
            warnings.append("El valor parece incompleto. Confirma si eran miles.")
    return {"amount": amount, "alternatives": alternatives, "warnings": warnings, "quantity": quantity, "odometer": odometer, "vendor": ""}


MONEY = re.compile(r"\$?\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|\d{4,9}(?:[.,]\d{2})?)(?![\d.,-]*\d)")
NOISE = re.compile(r"\bnit\b|tel|cel\b|resolucion|autoriz|factura|cufe|rango|consecutivo|placa|turno|cajer")


def _ocr(t: str, raw: str) -> dict:
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    strong, weak, quantity, odometer = [], [], None, None
    for i, line in enumerate(lines):
        # El valor puede venir en la línea siguiente a la etiqueta.
        scope = (
            line
            if MONEY.search(line)
            else f"{line} {lines[i + 1]}"
            if i + 1 < len(lines) and not re.search(r"[a-z]{3}", lines[i + 1])
            else line
        )
        nums = [v for m in MONEY.finditer(scope) if (v := parse_number(m[1])) is not None]
        if m := re.search(r"(\d+(?:[.,]\d{1,3})?)\s*(gal\w*|lts?\b|litros?)", line) or re.search(
            r"(?:cantidad|cant\.?|volumen)\D{0,12}(\d+[.,]\d{1,3})()", line
        ):
            q = Decimal(m[1].replace(",", "."))
            if quantity is None and 0 < q < 1000:
                quantity = (q, "L" if m[2].startswith("l") else "GAL")
        if m := re.search(r"(?:odometro|kilometraje|\bkm)\D{0,6}(\d{3,7})\b", line):
            odometer = Decimal(m[1])
        if re.search(r"sub\s*-?\s*total|total\s+(?:iva|impuesto|descuento|items|articulos|unid|gal)", line):
            continue
        if re.search(r"\btotal\b|valor a pagar|neto a pagar|vr\.? total", line) and nums:
            strong.append(nums[-1])
        elif nums and "$" in line and not NOISE.search(line):
            weak.append(nums[-1])
    amount, alternatives = _amount(strong)
    if not strong:
        amount, alternatives = None, _amount(weak)[1] or [int(v) for v in weak[:1] if MIN_AMOUNT <= v <= MAX_AMOUNT]
    warnings = []
    if amount is None:
        warnings.append("Hay más de un valor posible. Elige el correcto." if alternatives else "No encontré el valor total. Escríbelo.")
    vendor = ""
    for line in raw.splitlines()[:4]:
        line = " ".join(line.split())
        if len(re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", line)) >= 4 and not NOISE.search(normalize(line)):
            vendor = re.sub(r"[^\w .,&'\-ÁÉÍÓÚÑáéíóúñ]", "", line)[:60].strip()
            break
    return {
        "amount": amount,
        "alternatives": alternatives,
        "warnings": warnings,
        "quantity": quantity,
        "odometer": odometer,
        "vendor": vendor,
    }


FOREIGN = re.compile(r"€|£|\beur\b|\beuros?\b|\busd\b|us\$|\bdolar(?:es)?\b")


def extract(text: str, kind: str, today: date, numbers_ok: bool = True) -> dict:
    """Propuesta para revisar. Claves fijas; `missing` dice qué falta."""
    t = normalize(text)
    raw = _voice(t) if kind == "VOZ" else _ocr(t, (text or "")[:MAX_TEXT])
    if not numbers_ok and raw["amount"] is not None:
        # Se oyó con ruido: se muestra como opción y la persona decide.
        raw["alternatives"], raw["amount"] = [raw["amount"]], None
        raw["warnings"].append("Se oyó con ruido. Confirma el valor.")
    if not numbers_ok:
        raw["quantity"] = raw["odometer"] = None
    if FOREIGN.search(t):
        # Otra moneda: nunca se toma su cifra como pesos.
        raw["amount"], raw["alternatives"] = None, []
        raw["warnings"] = ["Parece estar en otra moneda. Escribe el valor en pesos."]
    cats = _categories(t)
    category = cats[0] if len(cats) == 1 else None
    if len(cats) > 1:
        raw["warnings"].append("Puede ser más de una categoría. Elige la correcta.")
    fuel = None
    if category == "COMBUSTIBLE":
        types = [k for k, rx in FUEL_TYPES.items() if re.search(rx, t)]
        if "EXTRA" in types and "GASOLINA" in types:
            types.remove("GASOLINA")
        q = raw["quantity"]
        odo = raw["odometer"]
        fuel = {
            "fuel_type": types[0] if len(types) == 1 else None,
            "quantity": str(q[0].normalize()) if q and 0 < q[0] < 1000 else None,
            "unit": q[1] if q else None,
            "odometer_km": int(odo) if odo is not None and odo == odo.to_integral_value() and 0 < odo < 10_000_000 else None,
        }
        if fuel["quantity"] and "E" in fuel["quantity"]:
            fuel["quantity"] = format(q[0], "f")
    day = _date(t, today)
    missing = [k for k, v in (("amount_cop", raw["amount"]), ("category", category)) if v is None]
    if fuel:
        missing += [k for k in ("fuel_type", "quantity", "odometer_km") if fuel[k] is None]
    return {
        "amount_cop": raw["amount"],
        "amount_options": raw["alternatives"],
        "category": category,
        "category_options": cats if len(cats) > 1 else [],
        "vendor_name": raw["vendor"],
        "date": day.isoformat() if day else None,
        "fuel": fuel,
        "missing": missing,
        "warnings": raw["warnings"],
    }
