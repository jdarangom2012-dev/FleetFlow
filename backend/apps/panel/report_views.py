"""Dashboard y reportes del panel. Solo lectura: disponibles también con la suscripción vencida o suspendida."""

from datetime import date, datetime

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.permissions import can
from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError
from apps.expenses.models import ExpenseStatus
from apps.fleet.models import Driver, Vehicle
from apps.reports import catalog, excel
from apps.reports import services as svc
from apps.tenancy.models import Tenant

from .decorators import module_message, render_403, tenant_required

SCREEN_ROWS = 300


def _date(raw):
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise BusinessError(status_code=422, code="invalid_date", title="Una fecha no es válida.") from None


def read_period(request) -> svc.Period:
    """Periodo del filtro; si es inválido avisa y usa el mes en curso."""
    try:
        return svc.make_period(request.tenant_id, _date(request.GET.get("desde")), _date(request.GET.get("hasta")))
    except BusinessError as exc:
        messages.error(request, exc.title)
        return svc.make_period(request.tenant_id)


def nice_top(value: int) -> int:
    """Tope redondo del eje: 3.290.000 → 4.000.000."""
    step = 1
    while step * 10 <= value:
        step *= 10
    for m in (1, 2, 4, 6, 8, 10):
        if step * m >= value:
            return step * m
    return step * 10


def chart(trend: list[dict]) -> dict:
    """Geometría del gráfico de columnas (ingresos y costos por mes)."""
    top = nice_top(max([max(t["income"], t["cost"]) for t in trend] + [1]))
    h, base, group, bar = 160, 180, 100, 30
    bars = []
    for i, t in enumerate(trend):
        x = i * group + 60
        hi, hc = t["income"] * h // top, t["cost"] * h // top
        bars.append(
            {
                **t,
                "x": x,
                "hit_x": x - 18,
                "mid": x + bar + 1,
                "xi": x,
                "yi": base - hi,
                "hi": hi,
                "xc": x + bar + 2,
                "yc": base - hc,
                "hc": hc,
                "margin": t["income"] - t["cost"],
            }
        )
    return {"bars": bars, "width": len(trend) * group + 70, "base": base, "top": top, "half": top // 2, "bar": bar}


@tenant_required()
def dashboard(request):
    ctx = {"show_ops": False, "show_money": False}
    if request.entitlements and "REPORTS" in request.entitlements.modules:
        ctx["show_ops"] = can(request.roles, "reports.operational")
        ctx["show_money"] = catalog.sees_money(request.roles, request.tenant_id)
    if ctx["show_ops"] or ctx["show_money"]:
        period = read_period(request)
        ctx["period"] = period
        if ctx["show_ops"]:
            ctx["ops"] = svc.operational(request.tenant_id, period)
        if ctx["show_money"]:
            p = svc.profitability(request.tenant_id, period)
            trend = svc.monthly_trend(request.tenant_id, today=period.end)
            ctx.update(
                p=p,
                top_vehicles=p.vehicles[:5],
                categories=svc.costs_by_category(period),
                pending=svc.pending_approval(),
                trend=chart(trend),
                advances=svc.advances_outstanding() if "SETTLEMENTS" in request.entitlements.modules else None,
            )
    return render(request, "panel/dashboard.html", ctx)


@tenant_required(module="REPORTS")
def reports_index(request):
    rows = [
        {"r": r, "locked": "" if r.module in request.entitlements.modules else module_message(r.module)}
        for r in catalog.REPORTS.values()
        if catalog.allowed(r, request.roles, request.tenant_id)
    ]
    if not rows:
        return render_403(request, "Tu rol no permite ver reportes.")
    return render(request, "panel/reports.html", {"rows": rows})


@tenant_required(module="REPORTS")
def report(request, code):
    r = catalog.REPORTS.get(code)
    if r is None:
        return render_403(request, "Ese reporte no existe.", title="No encontrado")
    if not catalog.allowed(r, request.roles, request.tenant_id):
        return render_403(request, "Tu rol no permite ver este reporte.")
    if r.module not in request.entitlements.modules:
        return render_403(request, module_message(r.module), title="No incluido en tu plan", plan=True)
    export = request.GET.get("formato") == "excel"
    if export and not can(request.roles, "reports.export"):
        return render_403(request, "Tu rol no permite exportar.")
    try:
        period = svc.make_period(request.tenant_id, _date(request.GET.get("desde")), _date(request.GET.get("hasta")))
        filters = catalog.parse_filters(r, request.GET)
        table = r.build(request.tenant_id, period, filters)
    except BusinessError as exc:
        messages.error(request, exc.title)
        return redirect("panel:report", code=code)
    if export:
        return _export(request, r, table, period, filters)
    q = request.GET.copy()
    q["desde"], q["hasta"], q["formato"] = period.start.isoformat(), period.end.isoformat(), "excel"
    return render(
        request,
        "panel/report.html",
        {
            "r": r,
            "period": period,
            "table": table,
            "rows": [[(_local(v, period.tz), k) for v, (_, k) in zip(row, table.columns, strict=True)] for row in table.rows[:SCREEN_ROWS]],
            "totals": list(zip(table.totals, [k for _, k in table.columns], strict=True)) if table.totals else None,
            "more": max(0, len(table.rows) - SCREEN_ROWS),
            "filters": filters,
            "vehicles": Vehicle.objects.order_by("plate") if "vehicle" in r.filters else None,
            "drivers": Driver.objects.order_by("full_name") if "driver" in r.filters else None,
            "statuses": ExpenseStatus.choices if "status" in r.filters else None,
            "export_query": q.urlencode(),
            "can_export": can(request.roles, "reports.export"),
        },
    )


def _local(value, tz):
    return value.astimezone(tz) if isinstance(value, datetime) else value


def _filter_labels(filters: dict) -> list[tuple[str, str]]:
    out = []
    if "vehicle" in filters:
        out.append(("Vehículo", Vehicle.objects.filter(pk=filters["vehicle"]).values_list("plate", flat=True).first() or "—"))
    if "driver" in filters:
        out.append(("Conductor", Driver.objects.filter(pk=filters["driver"]).values_list("full_name", flat=True).first() or "—"))
    if "status" in filters:
        out.append(("Estado", ExpenseStatus(filters["status"]).label))
    return out


def _export(request, r, table, period, filters):
    now = timezone.now()
    labels = _filter_labels(filters)
    data = excel.workbook(
        report=r,
        table=table,
        period=period,
        tenant_name=Tenant.objects.get(pk=request.tenant_id).name,
        user_email=request.user.login_name,
        filters=labels,
        generated_at=now,
    )
    audit.record(
        category=Category.DATA,
        action="Reporte exportado a Excel",
        request=request,
        tenant_id=request.tenant_id,
        scope=Scope.TENANT,
        changes={"reporte": r.code, "periodo": period.label(), "filtros": dict(labels), "filas": len(table.rows)},
    )
    resp = HttpResponse(data, content_type=excel.MIME)
    name = f"fleetflow-{r.code}-{period.start:%Y%m%d}-{period.end:%Y%m%d}.xlsx"
    resp["Content-Disposition"] = f'attachment; filename="{name}"'
    resp["Cache-Control"] = "private, no-store"
    return resp
