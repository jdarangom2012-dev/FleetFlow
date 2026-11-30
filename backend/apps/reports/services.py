"""Rentabilidad, dashboard y reportes (docs/01-producto.md «Finanzas», docs/sprint-06/00-plan.md).

Reglas:
- Ingreso reconocido: tarifa de un servicio FINALIZADO, en la fecha en que terminó su viaje.
- Costo: gastos APROBADOS. Los pendientes se informan aparte; rechazados y anulados no cuentan. El anticipo no es costo.
- Por vehículo: costos con fecha dentro del periodo. Por viaje: todos sus gastos, más su parte de los gastos del
  vehículo sin servicio (por km o por servicio). Los dos reportes se concilian peso a peso.
- Porcentaje de margen vacío si no hay ingreso. Dinero entero en pesos; nunca float.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from apps.core.errors import BusinessError
from apps.dispatch.models import Service, ServiceStatus, Stop, StopKind, Trip, TripStatus
from apps.expenses.models import Advance, AdvanceStatus, Expense, ExpenseStatus
from apps.fleet.models import Driver, PersonStatus, Vehicle, VehicleStatus
from apps.incidents.models import Incident, IncidentStatus
from apps.inspections.models import Inspection, InspectionResult
from apps.tenancy.models import CostAllocation, Tenant, TenantSettings

MAX_DAYS = 366
MAX_ROWS = 20_000
CLOSED_TRIPS = (TripStatus.CLOSED, TripStatus.CORRECTED)


@dataclass(frozen=True)
class Period:
    start: date
    end: date  # incluido
    tz: ZoneInfo

    @property
    def since(self) -> datetime:
        return datetime.combine(self.start, time.min, self.tz)

    @property
    def until(self) -> datetime:
        return datetime.combine(self.end + timedelta(days=1), time.min, self.tz)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def previous(self) -> Period:
        return Period(self.start - timedelta(days=self.days), self.start - timedelta(days=1), self.tz)

    def label(self) -> str:
        return f"{self.start:%d/%m/%Y} – {self.end:%d/%m/%Y}"


def tenant_zone(tenant_id) -> ZoneInfo:
    return ZoneInfo(Tenant.objects.only("timezone").get(pk=tenant_id).timezone)


def make_period(tenant_id, start: date | None = None, end: date | None = None) -> Period:
    """Por defecto, el mes en curso en la zona de la empresa."""
    tz = tenant_zone(tenant_id)
    today = timezone.now().astimezone(tz).date()
    start = start or (end or today).replace(day=1)
    end = end or max(today, start)
    if end < start:
        raise BusinessError(status_code=422, code="invalid_period", title="La fecha final debe ser igual o posterior a la inicial.")
    if (end - start).days >= MAX_DAYS:
        raise BusinessError(status_code=422, code="period_too_long", title="El periodo máximo es de un año.")
    return Period(start, end, tz)


def margin_pct(income: int, cost: int) -> Decimal | None:
    """Porcentaje con un decimal; None si no hay ingreso (no se inventa)."""
    if not income:
        return None
    return (Decimal(income - cost) * 100 / Decimal(income)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def split_exact(total: int, weights: list[int]) -> list[int]:
    """Reparte pesos enteros en proporción a los pesos dados; la suma es exacta (mayor residuo)."""
    base = sum(weights)
    if not weights:
        return []
    if base <= 0:
        weights, base = [1] * len(weights), len(weights)
    parts = [total * w // base for w in weights]
    order = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % base), i))
    for i in order[: total - sum(parts)]:
        parts[i] += 1
    return parts


@dataclass
class Money:
    income: int = 0
    cost: int = 0

    @property
    def margin(self) -> int:
        return self.income - self.cost

    @property
    def pct(self) -> Decimal | None:
        return margin_pct(self.income, self.cost)


@dataclass
class TripRow(Money):
    service_id: object = None
    reference: str = ""
    ended_at: datetime | None = None
    customer: str = ""
    route: str = ""
    vehicle: str = ""
    vehicle_id: object = None
    driver: str = ""
    driver_id: object = None
    km: int = 0
    direct: int = 0
    allocated: int = 0

    @property
    def has_direct(self) -> bool:
        return self.direct > 0


@dataclass
class VehicleRow(Money):
    vehicle_id: object = None
    plate: str = ""
    services: int = 0
    km: int = 0
    by_category: dict = field(default_factory=dict)
    cost_per_km: int | None = None


@dataclass
class Profitability:
    period: Period
    method: str
    trips: list[TripRow]
    vehicles: list[VehicleRow]
    bridge: list[tuple[str, int]]
    total: Money
    pending: int
    pending_count: int

    @property
    def coverage(self) -> dict:
        n = len(self.trips)
        return {
            "services": n,
            "with_fare": sum(1 for t in self.trips if t.income),
            "with_cost": sum(1 for t in self.trips if t.has_direct),
            "with_km": sum(1 for t in self.trips if t.km),
        }

    @property
    def warnings(self) -> list[str]:
        c, out = self.coverage, []
        if c["services"] - c["with_fare"]:
            out.append(f"{c['services'] - c['with_fare']} servicio(s) finalizados sin tarifa: el ingreso está incompleto.")
        if c["services"] - c["with_cost"]:
            out.append(f"{c['services'] - c['with_cost']} viaje(s) sin gastos propios registrados.")
        if self.pending_count:
            out.append(f"{self.pending_count} gasto(s) por aprobar en el periodo: no cuentan todavía.")
        return out


def _approved(period: Period):
    return Expense.objects.filter(status=ExpenseStatus.APPROVED, occurred_at__gte=period.since, occurred_at__lt=period.until)


def _finished_trips(period: Period) -> list[Trip]:
    """Un viaje por servicio finalizado: el último cerrado. El ingreso se reconoce una sola vez."""
    qs = (
        Trip.objects.filter(
            service__status=ServiceStatus.FINISHED, status__in=CLOSED_TRIPS, ended_at__gte=period.since, ended_at__lt=period.until
        )
        .select_related("service__customer", "assignment__vehicle", "assignment__driver")
        .order_by("ended_at", "id")
    )
    trips = list(qs[: MAX_ROWS + 1])
    last = {t.service_id: t for t in trips}
    if len(trips) > MAX_ROWS:
        raise BusinessError(status_code=422, code="too_many_rows", title="Hay demasiados viajes. Elige un periodo más corto.")
    if last:  # un viaje posterior, fuera del periodo, manda
        newer = Trip.objects.filter(service_id__in=list(last), status__in=CLOSED_TRIPS, ended_at__gte=period.until)
        for sid in newer.values_list("service_id", flat=True):
            last.pop(sid, None)
    return sorted(last.values(), key=lambda t: (t.ended_at, str(t.id)))


def _routes(service_ids) -> dict:
    """Origen → destino según las paradas (primera recogida y último destino)."""
    out: dict = {}
    for s in Stop.objects.filter(service_id__in=service_ids).order_by("service_id", "sequence"):
        o, d = out.get(s.service_id, ("", ""))
        if not o and s.kind == StopKind.PICKUP:
            o = s.address.strip()
        if s.kind == StopKind.DROPOFF:
            d = s.address.strip()
        out[s.service_id] = (o, d)
    return {k: f"{o or '—'} → {d or '—'}" for k, (o, d) in out.items()}


def profitability(tenant_id, period: Period) -> Profitability:
    method = TenantSettings.objects.values_list("cost_allocation_method", flat=True).get(tenant_id=tenant_id)
    trips = _finished_trips(period)
    ids = [t.service_id for t in trips]
    routes = _routes(ids)
    direct = dict(
        Expense.objects.filter(status=ExpenseStatus.APPROVED, service_id__in=ids)
        .order_by()
        .values_list("service_id")
        .annotate(t=Sum("amount_cop"))
    )
    rows = [
        TripRow(
            income=t.service.fare_cop,
            service_id=t.service_id,
            reference=t.service.reference or str(t.service_id)[:8],
            ended_at=t.ended_at,
            customer=t.service.customer.name,
            route=routes.get(t.service_id, "—"),
            vehicle=t.assignment.vehicle.plate,
            vehicle_id=t.assignment.vehicle_id,
            driver=t.assignment.driver.full_name,
            driver_id=t.assignment.driver_id,
            km=(t.odometer_end or 0) - t.odometer_start if t.odometer_end is not None else 0,
            direct=direct.get(t.service_id, 0),
        )
        for t in trips
    ]
    # Gastos del vehículo sin servicio: se reparten entre sus viajes del periodo, sin perder ni duplicar un peso.
    shared = dict(_approved(period).filter(service__isnull=True).order_by().values_list("vehicle_id").annotate(t=Sum("amount_cop")))
    by_vehicle: dict = {}
    for r in rows:
        by_vehicle.setdefault(r.vehicle_id, []).append(r)
    unassigned = 0
    for vid, amount in shared.items():
        mine = by_vehicle.get(vid, [])
        if not mine:
            unassigned += amount
            continue
        weights = [r.km for r in mine] if method == CostAllocation.KM else [1] * len(mine)
        for r, part in zip(mine, split_exact(amount, weights), strict=True):
            r.allocated = part
    for r in rows:
        r.cost = r.direct + r.allocated

    vehicles = _vehicle_rows(period, rows)
    total_cost = sum(v.cost for v in vehicles)
    total = Money(sum(r.income for r in rows), total_cost)
    linked = _approved(period).filter(service__isnull=False)
    other = linked.exclude(service_id__in=ids).aggregate(t=Sum("amount_cop"))["t"] or 0
    direct_in_period = linked.filter(service_id__in=ids).aggregate(t=Sum("amount_cop"))["t"] or 0
    out_of_period = sum(r.direct for r in rows) - direct_in_period
    bridge = [
        ("Costos de los viajes terminados en el periodo", sum(r.cost for r in rows)),
        ("− Gastos de esos viajes con fecha fuera del periodo", -out_of_period),
        ("+ Gastos de servicios no terminados en el periodo o cancelados", other),
        ("+ Gastos de vehículos sin viajes terminados", unassigned),
        ("= Costos del periodo por vehículo", total_cost),
    ]
    pend = Expense.objects.filter(status=ExpenseStatus.PENDING, occurred_at__gte=period.since, occurred_at__lt=period.until).aggregate(
        t=Sum("amount_cop"), n=Count("id")
    )
    return Profitability(period, method, rows, vehicles, bridge, total, pend["t"] or 0, pend["n"])


def _vehicle_rows(period: Period, rows: list[TripRow]) -> list[VehicleRow]:
    costs = list(
        _approved(period).order_by().values_list("vehicle_id", "category__name").annotate(t=Sum("amount_cop")).order_by("category__name")
    )
    out: dict = {}
    for r in rows:
        v = out.setdefault(r.vehicle_id, VehicleRow(vehicle_id=r.vehicle_id))
        v.income += r.income
        v.services += 1
    for vid, cat, amount in costs:
        v = out.setdefault(vid, VehicleRow(vehicle_id=vid))
        v.cost += amount
        v.by_category[cat] = amount
    # Km recorridos: todos los viajes cerrados, también los de servicios cancelados (viaje vacío).
    for vid, a, b in Trip.objects.filter(
        status__in=CLOSED_TRIPS, ended_at__gte=period.since, ended_at__lt=period.until, odometer_end__isnull=False
    ).values_list("assignment__vehicle_id", "odometer_start", "odometer_end"):
        out.setdefault(vid, VehicleRow(vehicle_id=vid)).km += b - a
    plates = dict(Vehicle.objects.filter(pk__in=list(out)).values_list("pk", "plate"))
    for vid, v in out.items():
        v.plate = plates.get(vid, "—")
        v.cost_per_km = int((Decimal(v.cost) / v.km).quantize(Decimal(1), rounding=ROUND_HALF_UP)) if v.km else None
    return sorted(out.values(), key=lambda v: (-v.margin, v.plate))


def group_trips(rows: list[TripRow], attr: str) -> list[dict]:
    out: dict[str, dict] = {}
    for r in rows:
        g = out.setdefault(getattr(r, attr), {"name": getattr(r, attr), "services": 0, "km": 0, "money": Money()})
        g["services"] += 1
        g["km"] += r.km
        g["money"].income += r.income
        g["money"].cost += r.cost
    return sorted(out.values(), key=lambda g: (-g["money"].margin, g["name"]))


def compare(tenant_id, period: Period) -> list[dict]:
    """Periodo frente al inmediatamente anterior de igual duración, por vehículo y total."""
    now, before = profitability(tenant_id, period), profitability(tenant_id, period.previous())
    a, b = {v.vehicle_id: v for v in now.vehicles}, {v.vehicle_id: v for v in before.vehicles}
    empty = VehicleRow()
    rows = [{"name": (a.get(k) or b.get(k)).plate, "now": a.get(k, empty), "before": b.get(k, empty)} for k in {**a, **b}]
    rows.sort(key=lambda r: r["name"])
    rows.append({"name": "TOTAL", "now": now.total, "before": before.total})
    for r in rows:
        r["delta"] = r["now"].margin - r["before"].margin
    return rows


def monthly_trend(tenant_id, months: int = 6, today: date | None = None) -> list[dict]:
    tz = tenant_zone(tenant_id)
    today = today or timezone.now().astimezone(tz).date()
    starts, y, m = [], today.year, today.month
    for _ in range(months):
        starts.insert(0, date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    period = Period(starts[0], today, tz)
    income: dict = {}
    for t in _finished_trips(period):
        key = t.ended_at.astimezone(tz).date().replace(day=1)
        income[key] = income.get(key, 0) + t.service.fare_cop
    cost = {
        k.date(): v
        for k, v in _approved(period)
        .annotate(month=TruncMonth("occurred_at", tzinfo=tz))
        .order_by()
        .values_list("month")
        .annotate(t=Sum("amount_cop"))
    }
    return [{"month": s, "income": income.get(s, 0), "cost": cost.get(s, 0)} for s in starts]


def costs_by_category(period: Period) -> list[dict]:
    rows = list(_approved(period).order_by().values_list("category__name").annotate(t=Sum("amount_cop")).order_by("-t", "category__name"))
    top = rows[0][1] if rows else 0
    return [{"name": n, "amount": a, "width": a * 100 // top if top else 0} for n, a in rows]


def operational(tenant_id, period: Period) -> dict:
    today = timezone.now().astimezone(period.tz).date()
    day = Period(today, today, period.tz)
    by_status = dict(
        Service.objects.filter(scheduled_start__gte=day.since, scheduled_start__lt=day.until)
        .order_by()
        .values_list("status")
        .annotate(n=Count("id"))
    )
    scheduled = dict(
        Service.objects.filter(scheduled_start__gte=period.since, scheduled_start__lt=period.until)
        .order_by()
        .values_list("status")
        .annotate(n=Count("id"))
    )
    vehicles = dict(Vehicle.objects.filter(deleted_at__isnull=True).order_by().values_list("status").annotate(n=Count("id")))
    km = sum(
        b - a
        for a, b in Trip.objects.filter(
            status__in=CLOSED_TRIPS, ended_at__gte=period.since, ended_at__lt=period.until, odometer_end__isnull=False
        ).values_list("odometer_start", "odometer_end")
    )
    return {
        "today": [{"label": label, "n": by_status.get(code, 0)} for code, label in ServiceStatus.choices if by_status.get(code)],
        "today_total": sum(by_status.values()),
        "finished": len(_finished_trips(period)),
        "cancelled": scheduled.get(ServiceStatus.CANCELLED, 0),
        "scheduled_total": sum(scheduled.values()),
        "km": km,
        "vehicles_active": vehicles.get(VehicleStatus.ACTIVE, 0),
        "vehicles_workshop": vehicles.get(VehicleStatus.WORKSHOP, 0),
        "critical_inspections": Inspection.objects.filter(result=InspectionResult.CRITICAL, resolved_at__isnull=True).count(),
        "open_incidents": Incident.objects.filter(deleted_at__isnull=True).exclude(status=IncidentStatus.CLOSED).count(),
        "licenses_expiring": Driver.objects.filter(
            deleted_at__isnull=True, status=PersonStatus.ACTIVE, license_expiry__lte=today + timedelta(days=30)
        ).count(),
    }


def advances_outstanding() -> int:
    qs = Advance.objects.filter(status__in=(AdvanceStatus.DELIVERED, AdvanceStatus.IN_SETTLEMENT))
    return qs.aggregate(t=Sum("amount_cop"))["t"] or 0


def pending_approval() -> dict:
    d = Expense.objects.filter(status=ExpenseStatus.PENDING).aggregate(t=Sum("amount_cop"), n=Count("id"))
    return {"amount": d["t"] or 0, "count": d["n"]}
