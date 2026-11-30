"""Exportación a Excel. El texto escrito por personas nunca se guarda como fórmula (inyección de fórmulas)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATS = {"money": '"$"#,##0;[Red]-"$"#,##0', "int": "#,##0", "km": "#,##0", "pct": "0.0%", "date": "dd/mm/yyyy hh:mm"}
HEAD = PatternFill("solid", fgColor="102B3F")
DANGEROUS = ("=", "+", "-", "@", "\t", "\r", "\n")
MAX_TEXT = 32_000


def _put(ws, row: int, col: int, value, kind: str, tz):
    cell = ws.cell(row=row, column=col)
    if value is None or value == "":
        return cell
    if isinstance(value, datetime):
        cell.value = value.astimezone(tz).replace(tzinfo=None)
    elif isinstance(value, Decimal):
        cell.value = value / 100 if kind == "pct" else value
    elif isinstance(value, int):
        cell.value = value
    else:
        text = ILLEGAL_CHARACTERS_RE.sub("", str(value))[:MAX_TEXT]
        cell.value = text
        cell.data_type = "s"  # texto literal, aunque empiece por "="
        if text.startswith(DANGEROUS):
            cell.quotePrefix = True
        return cell
    if kind in FORMATS:
        cell.number_format = FORMATS[kind]
    return cell


def _header(ws, row, labels):
    for i, label in enumerate(labels, 1):
        c = ws.cell(row=row, column=i, value=label)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD


def _autosize(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(10, min(48, w + 3))


def workbook(*, report, table, period, tenant_name: str, user_email: str, filters: list[tuple[str, str]], generated_at: datetime) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Datos"
    kinds = [k for _, k in table.columns]
    _header(ws, 1, [label for label, _ in table.columns])
    widths = [len(label) for label, _ in table.columns]
    for r, row in enumerate(table.rows, 2):
        for c, (value, kind) in enumerate(zip(row, kinds, strict=True), 1):
            _put(ws, r, c, value, kind, period.tz)
            widths[c - 1] = max(widths[c - 1], 16 if kind == "date" else len(str(value if value is not None else "")))
    if table.totals:
        r = len(table.rows) + 2
        for c, (value, kind) in enumerate(zip(table.totals, kinds, strict=True), 1):
            _put(ws, r, c, value, kind, period.tz).font = Font(bold=True)
    ws.freeze_panes = "A2"
    if table.rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(kinds))}{len(table.rows) + 1}"
    _autosize(ws, widths)

    info = wb.create_sheet("Resumen")
    _header(info, 1, ["FleetFlow AI", report.title])
    lines = [
        ("Empresa", tenant_name),
        ("Periodo", period.label()),
        *filters,
        ("Generado", f"{generated_at.astimezone(period.tz):%d/%m/%Y %H:%M}"),
        ("Por", user_email),
        ("Filas", str(len(table.rows))),
        *[("Nota", n) for n in table.notes],
    ]
    for r, (k, v) in enumerate(lines, 2):
        _put(info, r, 1, k, "text", period.tz)
        _put(info, r, 2, v, "text", period.tz)
    _autosize(info, [34, 48])

    if table.bridge:
        rec = wb.create_sheet("Conciliación")
        _header(rec, 1, ["Concepto", "Valor"])
        for r, (label, value) in enumerate(table.bridge, 2):
            _put(rec, r, 1, label, "text", period.tz)
            _put(rec, r, 2, value, "money", period.tz)
        r = len(table.bridge) + 2
        diff = sum(v for _, v in table.bridge[:-1]) - table.bridge[-1][1]
        _put(rec, r, 1, "Diferencia (debe ser 0)", "text", period.tz).font = Font(bold=True)
        _put(rec, r, 2, diff, "money", period.tz).font = Font(bold=True)
        _autosize(rec, [60, 18])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
