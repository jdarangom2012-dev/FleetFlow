"""Catálogo de reportes: una sola definición para el panel, la API y Excel, así los totales siempre coinciden."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID

from apps.accounts.permissions import can
from apps.core.errors import BusinessError
from apps.dispatch.models import AssignmentStatus, Service
from apps.expenses.models import Expense, ExpenseStatus
from apps.tenancy.models import CostAllocation, TenantSettings

from . import services as svc

# Tipos de columna: text, money, int, km, pct, date
Column = tuple[str, str]


@dataclass
class Table:
    columns: list[Column]
    rows: list[list]
    totals: list | None = None
    notes: list[str] = field(default_factory=list)
    bridge: list[tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class Report:
    code: str
    title: str
    help: str
    action: str
    module: str
    build: Callable
    filters: tuple[str, ...] = ()


def parse_filters(report: Report, data) -> dict:
    """Solo los filtros del reporte, validados. Un id de otra empresa simplemente no encuentra filas."""
    out = {}
    for name in report.filters:
        raw = (data.get(name) or "").strip()
        if not raw:
            continue
        if name == "status":
            if raw not in ExpenseStatus.values:
                raise BusinessError(status_code=422, code="invalid_filter", title="El estado no es válido.")
            out[name] = raw
            continue
        try:
            out[name] = UUID(raw)
        except ValueError:
            raise BusinessError(status_code=422, code="invalid_filter", title="Un filtro no es válido.") from None
    return out


def _limit(rows: list) -> list:
    if len(rows) > svc.MAX_ROWS:
        raise BusinessError(status_code=422, code="too_many_rows", title="Hay demasiadas filas. Elige un periodo más corto.")
    return rows


def allocation_note(method: str) -> str:
    how = "kilómetros recorridos" if method == CostAllocation.KM else "cantidad de viajes"
    return f"Margen estimado. Los gastos del vehículo sin servicio se reparten por {how}. Combustible = comprado, no consumido."


def vehicles(tenant_id, period, filters) -> Table:
    p = svc.profitability(tenant_id, period)
    rows = [v for v in p.vehicles if not filters.get("vehicle") or v.vehicle_id == filters["vehicle"]]
    inc, cost = sum(v.income for v in rows), sum(v.cost for v in rows)
    return Table(
        [
            ("Vehículo", "text"),
            ("Viajes", "int"),
            ("Km", "km"),
            ("Ingreso", "money"),
            ("Costo", "money"),
            ("Margen", "money"),
            ("Margen %", "pct"),
            ("Costo por km", "money"),
        ],
        [[v.plate, v.services, v.km, v.income, v.cost, v.margin, v.pct, v.cost_per_km] for v in rows],
        ["TOTAL", sum(v.services for v in rows), sum(v.km for v in rows), inc, cost, inc - cost, svc.margin_pct(inc, cost), None],
        [allocation_note(p.method), *p.warnings],
        [] if filters else p.bridge,
    )


def trips(tenant_id, period, filters) -> Table:
    p = svc.profitability(tenant_id, period)
    rows = [
        r
        for r in p.trips
        if (not filters.get("vehicle") or r.vehicle_id == filters["vehicle"])
        and (not filters.get("driver") or r.driver_id == filters["driver"])
    ]
    inc, cost = sum(r.income for r in rows), sum(r.cost for r in rows)
    return Table(
        [
            ("Terminó", "date"),
            ("Referencia", "text"),
            ("Cliente", "text"),
            ("Ruta", "text"),
            ("Vehículo", "text"),
            ("Conductor", "text"),
            ("Km", "km"),
            ("Ingreso", "money"),
            ("Gastos del viaje", "money"),
            ("Gastos repartidos", "money"),
            ("Costo", "money"),
            ("Margen", "money"),
            ("Margen %", "pct"),
        ],
        [
            [
                r.ended_at,
                r.reference,
                r.customer,
                r.route,
                r.vehicle,
                r.driver,
                r.km,
                r.income,
                r.direct,
                r.allocated,
                r.cost,
                r.margin,
                r.pct,
            ]
            for r in rows
        ],
        [
            "TOTAL",
            "",
            "",
            "",
            "",
            "",
            sum(r.km for r in rows),
            inc,
            sum(r.direct for r in rows),
            sum(r.allocated for r in rows),
            cost,
            inc - cost,
            svc.margin_pct(inc, cost),
        ],
        [allocation_note(p.method), *p.warnings],
        [] if filters else p.bridge,
    )


def expenses(tenant_id, period, filters) -> Table:
    qs = (
        Expense.objects.filter(occurred_at__gte=period.since, occurred_at__lt=period.until)
        .select_related("category", "vehicle", "driver", "service", "fuel")
        .order_by("occurred_at", "id")
    )
    for key, lookup in (("vehicle", "vehicle_id"), ("driver", "driver_id"), ("status", "status")):
        if filters.get(key):
            qs = qs.filter(**{lookup: filters[key]})
    rows = _limit(list(qs[: svc.MAX_ROWS + 1]))
    by_status = {s: sum(e.amount_cop for e in rows if e.status == s) for s in ExpenseStatus.values}
    counted = [f"{label}: ${by_status[code]:,}".replace(",", ".") for code, label in ExpenseStatus.choices if by_status[code]]
    return Table(
        [
            ("Fecha", "date"),
            ("Categoría", "text"),
            ("Valor", "money"),
            ("Estado", "text"),
            ("Vehículo", "text"),
            ("Conductor", "text"),
            ("Proveedor", "text"),
            ("Servicio", "text"),
            ("Cantidad", "text"),
            ("Odómetro", "km"),
            ("Notas", "text"),
        ],
        [
            [
                e.occurred_at,
                e.category.name,
                e.amount_cop,
                e.get_status_display(),
                e.vehicle.plate,
                e.driver.full_name,
                e.vendor_name,
                (e.service.reference or str(e.service_id)[:8]) if e.service_id else "",
                f"{e.fuel.quantity.normalize():f} {e.fuel.get_unit_display().lower()}".replace(".", ",") if hasattr(e, "fuel") else "",
                e.fuel.odometer_km if hasattr(e, "fuel") else None,
                e.notes,
            ]
            for e in rows
        ],
        ["TOTAL", "", sum(e.amount_cop for e in rows), "", "", "", "", "", "", None, ""],
        ["Incluye todos los estados. Solo los aprobados son costo. " + " · ".join(counted)],
    )


def services(tenant_id, period, filters) -> Table:
    """Operativo: sin dinero, para que el despachador lo use."""
    qs = (
        Service.objects.filter(scheduled_start__gte=period.since, scheduled_start__lt=period.until)
        .select_related("customer")
        .prefetch_related("assignments__vehicle", "assignments__driver", "trips")
        .order_by("scheduled_start", "id")
    )
    rows = []
    for s in _limit(list(qs[: svc.MAX_ROWS + 1])):
        a = next((x for x in s.assignments.all() if x.status == AssignmentStatus.CURRENT), None)
        if filters.get("vehicle") and (a is None or a.vehicle_id != filters["vehicle"]):
            continue
        if filters.get("driver") and (a is None or a.driver_id != filters["driver"]):
            continue
        km = sum(t.odometer_end - t.odometer_start for t in s.trips.all() if t.odometer_end is not None and t.status in svc.CLOSED_TRIPS)
        rows.append(
            [
                s.scheduled_start,
                s.reference or str(s.id)[:8],
                s.customer.name,
                a.vehicle.plate if a else "",
                a.driver.full_name if a else "",
                s.passengers_count,
                km,
                s.get_status_display(),
                s.cancel_reason,
            ]
        )
    return Table(
        [
            ("Programado", "date"),
            ("Referencia", "text"),
            ("Cliente", "text"),
            ("Vehículo", "text"),
            ("Conductor", "text"),
            ("Pasajeros", "int"),
            ("Km", "km"),
            ("Estado", "text"),
            ("Motivo de cancelación", "text"),
        ],
        rows,
        ["TOTAL", "", "", "", "", sum(r[5] for r in rows), sum(r[6] for r in rows), "", ""],
    )


def _grouped(attr, label):
    def build(tenant_id, period, filters) -> Table:
        p = svc.profitability(tenant_id, period)
        groups = svc.group_trips(p.trips, attr)
        inc, cost = sum(g["money"].income for g in groups), sum(g["money"].cost for g in groups)
        return Table(
            [
                (label, "text"),
                ("Viajes", "int"),
                ("Km", "km"),
                ("Ingreso", "money"),
                ("Costo", "money"),
                ("Margen", "money"),
                ("Margen %", "pct"),
            ],
            [
                [
                    g["name"],
                    g["services"],
                    g["km"],
                    g["money"].income,
                    g["money"].cost,
                    g["money"].margin,
                    g["money"].pct,
                ]
                for g in groups
            ],
            ["TOTAL", sum(g["services"] for g in groups), sum(g["km"] for g in groups), inc, cost, inc - cost, svc.margin_pct(inc, cost)],
            [allocation_note(p.method), *p.warnings],
            p.bridge,
        )

    return build


def comparison(tenant_id, period, filters) -> Table:
    rows = svc.compare(tenant_id, period)
    body = [
        [r["name"], r["before"].income, r["now"].income, r["before"].cost, r["now"].cost, r["before"].margin, r["now"].margin, r["delta"]]
        for r in rows
    ]
    return Table(
        [
            ("Vehículo", "text"),
            ("Ingreso anterior", "money"),
            ("Ingreso actual", "money"),
            ("Costo anterior", "money"),
            ("Costo actual", "money"),
            ("Margen anterior", "money"),
            ("Margen actual", "money"),
            ("Cambio", "money"),
        ],
        body[:-1],
        body[-1],
        [
            f"Anterior: {period.previous().label()}. Actual: {period.label()}.",
            allocation_note(TenantSettings.objects.values_list("cost_allocation_method", flat=True).get(tenant_id=tenant_id)),
        ],
    )


REPORTS = {
    r.code: r
    for r in [
        Report(
            "vehiculos",
            "Rentabilidad por vehículo",
            "Ingreso de los viajes terminados menos los gastos aprobados del vehículo en el periodo.",
            "reports.financial",
            "REPORTS",
            vehicles,
            ("vehicle",),
        ),
        Report(
            "viajes",
            "Rentabilidad por viaje",
            "Tarifa de cada viaje menos sus gastos y su parte de los gastos del vehículo.",
            "reports.financial",
            "REPORTS",
            trips,
            ("vehicle", "driver"),
        ),
        Report(
            "gastos",
            "Gastos",
            "Todos los gastos del periodo con su estado.",
            "expenses.view_all",
            "REPORTS",
            expenses,
            ("vehicle", "driver", "status"),
        ),
        Report(
            "servicios",
            "Servicios",
            "Servicios programados en el periodo, sin valores de dinero.",
            "reports.operational",
            "REPORTS",
            services,
            ("vehicle", "driver"),
        ),
        Report(
            "clientes",
            "Rentabilidad por cliente",
            "Viajes terminados agrupados por cliente.",
            "reports.financial",
            "REPORTS_ADVANCED",
            _grouped("customer", "Cliente"),
        ),
        Report(
            "rutas",
            "Rentabilidad por ruta",
            "Viajes agrupados por primera recogida y último destino, tal como se escribieron.",
            "reports.financial",
            "REPORTS_ADVANCED",
            _grouped("route", "Ruta"),
        ),
        Report(
            "comparativo",
            "Comparativo con el periodo anterior",
            "Compara con el periodo inmediatamente anterior de igual duración.",
            "reports.financial",
            "REPORTS_ADVANCED",
            comparison,
        ),
    ]
}


def sees_money(roles: set[str], tenant_id) -> bool:
    """Dashboard financiero y margen. El Administrador solo si el Dueño lo activó en Ajustes (nota 2 de la matriz)."""
    if can(roles, "reports.financial"):
        return True
    return can(roles, "reports.financial_if_enabled") and bool(
        TenantSettings.objects.filter(tenant_id=tenant_id, finance_margin_for_admin=True).exists()
    )


def allowed(report: Report, roles: set[str], tenant_id) -> bool:
    if report.action == "reports.financial":
        return sees_money(roles, tenant_id)
    return can(roles, report.action)
