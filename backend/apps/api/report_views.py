"""Dashboard y reportes por API. Mismas reglas y cálculos que el panel."""

from datetime import date, datetime
from decimal import Decimal

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.core.errors import BusinessError
from apps.licensing import services as licensing
from apps.reports import catalog
from apps.reports import services as svc

from .base import TenantAPIView

PERIOD = [
    OpenApiParameter("from", date, description="Desde (AAAA-MM-DD). Por defecto, el mes en curso."),
    OpenApiParameter("to", date, description="Hasta, incluido (AAAA-MM-DD)."),
]


def _period(request) -> svc.Period:
    values = []
    for name in ("from", "to"):
        raw = request.query_params.get(name)
        try:
            values.append(date.fromisoformat(raw) if raw else None)
        except ValueError:
            raise BusinessError(status_code=422, code="invalid_date", title="Una fecha no es válida.") from None
    return svc.make_period(request.tenant_id, *values)


def _plain(v):
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v) if isinstance(v, Decimal) else v


class DashboardView(TenantAPIView):
    required_module = "REPORTS"
    action_perms = {"GET": "reports.dashboard"}

    @extend_schema(parameters=PERIOD, summary="Indicadores operativos y, según el rol, financieros")
    def get(self, request):
        period = _period(request)
        out = {"period": {"from": period.start.isoformat(), "to": period.end.isoformat()}}
        out["operational"] = svc.operational(request.tenant_id, period)
        if catalog.sees_money(request.roles, request.tenant_id):
            p = svc.profitability(request.tenant_id, period)
            out["financial"] = {
                "income_cop": p.total.income,
                "cost_cop": p.total.cost,
                "margin_cop": p.total.margin,
                "margin_pct": _plain(p.total.pct),
                "estimated": True,
                "pending_cop": p.pending,
                "coverage": p.coverage,
                "warnings": p.warnings,
            }
        return Response(out)


class ReportView(TenantAPIView):
    required_module = "REPORTS"
    action_perms = {"GET": "reports.dashboard"}

    @extend_schema(
        parameters=[*PERIOD, *[OpenApiParameter(n, str) for n in ("vehicle", "driver", "status")]],
        summary="Reporte: vehiculos, viajes, gastos, servicios, clientes, rutas o comparativo",
    )
    def get(self, request, code):
        r = catalog.REPORTS.get(code)
        if r is None:
            raise NotFound()
        if not catalog.allowed(r, request.roles, request.tenant_id):
            raise PermissionDenied("Tu rol no permite ver este reporte.")
        licensing.assert_module(request.tenant_id, r.module)
        period = _period(request)
        t = r.build(request.tenant_id, period, catalog.parse_filters(r, request.query_params))
        return Response(
            {
                "report": r.code,
                "period": {"from": period.start.isoformat(), "to": period.end.isoformat()},
                "columns": [{"label": label, "type": kind} for label, kind in t.columns],
                "rows": [[_plain(v) for v in row] for row in t.rows],
                "totals": [_plain(v) for v in t.totals] if t.totals else None,
                "notes": t.notes,
                "reconciliation": [{"label": label, "value_cop": v} for label, v in t.bridge],
            }
        )
