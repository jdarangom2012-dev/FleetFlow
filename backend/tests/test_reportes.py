"""Rentabilidad, dashboard, reportes y Excel (Sprint 06). Datos ficticios."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from openpyxl import load_workbook
from psycopg.types.range import TimestamptzRange

from apps.audit.models import AuditEvent
from apps.core import context
from apps.core.errors import BusinessError
from apps.dispatch.models import Assignment, Service, Stop, Trip
from apps.expenses import services as money
from apps.expenses.models import Advance, Expense, ExpenseCategory
from apps.fleet.models import Customer, Driver, Vehicle
from apps.reports import catalog
from apps.reports import services as svc
from apps.tenancy.models import TenantSettings

from .conftest import api_as, make_member, make_tenant
from .test_comercial import panel_client, subscription

pytestmark = pytest.mark.django_db
BOG = ZoneInfo("America/Bogota")
NOV = svc.Period(date(2026, 11, 1), date(2026, 11, 30), BOG)


def at(day, hour=12, month=11):
    return datetime(2026, month, day, hour, tzinfo=BOG)


class World:
    """Empresa con datos mínimos. Todo se crea dentro del contexto de la empresa."""

    def __init__(self, tenant):
        self.t = tenant
        self.owner = make_member(tenant, roles=("OWNER",))
        money.ensure_categories(tenant.id)
        self.cat = {c.code: c for c in ExpenseCategory.objects.all()}
        self.customer = Customer.objects.create(name="Cliente Ficticio")
        self.driver = Driver.objects.create(full_name="Conductor Ficticio")
        self.n = 0

    def vehicle(self, plate):
        return Vehicle.objects.create(plate=plate, type="VAN", capacity=10)

    def service(self, vehicle, end, fare=100_000, km=50, status="FINALIZADO", customer=None, trip=True, ref=""):
        self.n += 1
        s = Service.objects.create(
            customer=customer or self.customer,
            reference=ref or f"R-{self.n}",
            scheduled_start=end - timedelta(hours=1),
            scheduled_end=end,
            fare_cop=fare,
            status=status,
            created_by=self.owner,
        )
        Stop.objects.create(service=s, sequence=1, kind="RECOGIDA", address="Origen Ficticio")
        Stop.objects.create(service=s, sequence=2, kind="DESTINO", address="Destino Ficticio")
        a = Assignment.objects.create(
            service=s, driver=self.driver, vehicle=vehicle, period=TimestamptzRange(end - timedelta(minutes=1), end), assigned_by=self.owner
        )
        if trip:
            Trip.objects.create(
                service=s,
                assignment=a,
                started_at=end - timedelta(hours=1),
                ended_at=end,
                odometer_start=1000,
                odometer_end=1000 + km,
                status="CERRADO",
            )
        return s

    def expense(self, vehicle, amount, when, service=None, status="APROBADO", cat="PEAJE", **kw):
        return Expense.objects.create(
            driver=self.driver,
            vehicle=vehicle,
            service=service,
            category=self.cat[cat],
            amount_cop=amount,
            occurred_at=when,
            status=status,
            status_reason="motivo" if status in ("RECHAZADO", "ANULADO") else "",
            created_by=self.owner,
            **kw,
        )


@pytest.fixture
def w(tenant_a):
    with context.tenant_context(tenant_a.id):
        yield World(tenant_a)


def prof(w, period=NOV):
    return svc.profitability(w.t.id, period)


# ------------------------------------------------------------------ cálculo


def test_rentabilidad_basica_y_solo_cuentan_gastos_aprobados(w):
    v = w.vehicle("AAA111")
    s = w.service(v, at(10), fare=280_000, km=40)
    w.expense(v, 60_000, at(10), s)
    for st in ("PENDIENTE", "RECHAZADO", "ANULADO"):
        w.expense(v, 999_000, at(10), s, status=st)
    Advance.objects.create(driver=w.driver, amount_cop=500_000, delivered_at=at(9), created_by=w.owner)  # no es costo
    p = prof(w)
    assert (p.total.income, p.total.cost, p.total.margin) == (280_000, 60_000, 220_000)
    assert p.total.pct == Decimal("78.6")
    assert (p.pending, p.pending_count) == (999_000, 1)
    assert p.vehicles[0].km == 40 and p.vehicles[0].cost_per_km == 1500


def test_sin_ingreso_no_hay_porcentaje_y_margen_negativo(w):
    v = w.vehicle("AAA111")
    w.expense(v, 50_000, at(10))
    p = prof(w)
    assert p.total.pct is None and p.total.margin == -50_000 and p.vehicles[0].cost_per_km is None


def test_reparto_por_km_y_por_servicio_es_exacto(w):
    v = w.vehicle("AAA111")
    for km in (10, 20, 33):
        w.service(v, at(5 + km // 10), km=km)
    w.expense(v, 100_000, at(8))
    p = prof(w)
    assert [r.allocated for r in p.trips] == [15_873, 31_746, 52_381] and sum(r.allocated for r in p.trips) == 100_000
    TenantSettings.objects.filter(tenant=w.t).update(cost_allocation_method="SERVICIO")
    parts = [r.allocated for r in prof(w).trips]
    assert sorted(parts) == [33_333, 33_333, 33_334]


def test_reparto_por_km_sin_kilometros_usa_partes_iguales(w):
    v = w.vehicle("AAA111")
    w.service(v, at(5), km=0)
    w.service(v, at(6), km=0)
    w.expense(v, 1_001, at(5))
    assert sorted(r.allocated for r in prof(w).trips) == [500, 501]


@pytest.mark.parametrize("total", [0, 1, 7, 100, 999_999, 12_345_678])
@pytest.mark.parametrize("weights", [[1], [0, 0, 0], [3, 3, 3], [1, 10**6, 7], list(range(1, 60))])
def test_reparto_nunca_pierde_ni_crea_pesos(total, weights):
    parts = svc.split_exact(total, weights)
    assert sum(parts) == total and all(x >= 0 for x in parts)


def test_conciliacion_por_viaje_y_por_vehiculo(w):
    v, other = w.vehicle("AAA111"), w.vehicle("BBB222")
    s1 = w.service(v, at(10))
    open_ = w.service(v, at(25), status="EN_CAMINO", trip=False)
    cancelled = w.service(other, at(12), status="CANCELADO", km=15)
    w.expense(v, 10_000, at(10), s1)
    w.expense(v, 7_000, at(1, month=12), s1)  # gasto del viaje con fecha de diciembre
    w.expense(v, 3_000, at(25), open_)
    w.expense(other, 2_000, at(12), cancelled)
    w.expense(v, 5_000, at(15))  # compartido
    w.expense(other, 4_000, at(15))  # vehículo sin viajes terminados
    p = prof(w)
    assert [x for _, x in p.bridge] == [22_000, -7_000, 5_000, 4_000, 24_000]
    assert sum(x for _, x in p.bridge[:-1]) == p.bridge[-1][1] == sum(x.cost for x in p.vehicles)
    by = {x.plate: x for x in p.vehicles}
    assert by["BBB222"].km == 15 and by["BBB222"].income == 0  # viaje vacío: km sí, ingreso no
    assert prof(w, svc.Period(date(2026, 12, 1), date(2026, 12, 31), BOG)).total.cost == 7_000


def test_limites_del_periodo_usan_hora_de_colombia(w):
    v = w.vehicle("AAA111")
    w.service(v, datetime(2026, 12, 1, 4, 59, tzinfo=ZoneInfo("UTC")), fare=1_000)  # 23:59 del 30 de noviembre en Bogotá
    w.service(v, datetime(2026, 12, 1, 5, 0, tzinfo=ZoneInfo("UTC")), fare=2_000)  # ya es 1 de diciembre
    w.expense(v, 10, datetime(2026, 11, 1, 4, 59, tzinfo=ZoneInfo("UTC")))  # 31 de octubre en Bogotá
    p = prof(w)
    assert p.total.income == 1_000 and p.total.cost == 0


def test_ingreso_se_reconoce_una_sola_vez_aunque_haya_dos_viajes(w):
    v = w.vehicle("AAA111")
    s = w.service(v, at(28), fare=50_000)
    a = s.assignments.get()
    Trip.objects.create(
        service=s, assignment=a, started_at=at(29), ended_at=at(2, month=12), odometer_start=1, odometer_end=2, status="CORREGIDO"
    )
    december = svc.Period(date(2026, 12, 1), date(2026, 12, 31), BOG)
    assert prof(w).total.income == 0 and prof(w, december).total.income == 50_000


def test_cobertura_y_avisos(w):
    v = w.vehicle("AAA111")
    w.service(v, at(10), fare=0)
    w.expense(v, 1, at(10), status="PENDIENTE")
    p = prof(w)
    assert p.coverage == {"services": 1, "with_fare": 0, "with_cost": 0, "with_km": 1}
    assert len(p.warnings) == 3


def test_clientes_rutas_y_comparativo_suman_lo_mismo(w):
    v = w.vehicle("AAA111")
    c2 = Customer.objects.create(name="Otro Cliente")
    w.service(v, at(10), fare=100)
    w.service(v, at(11), fare=200, customer=c2)
    w.service(v, at(15, month=10), fare=50)
    w.expense(v, 30, at(10))
    p = prof(w)
    for code in ("clientes", "rutas", "viajes", "vehiculos"):
        t = catalog.REPORTS[code].build(w.t.id, NOV, {})
        labels = [label for label, _ in t.columns]
        assert t.totals[labels.index("Ingreso")] == p.total.income == 300, code
        assert t.totals[labels.index("Costo")] == p.total.cost == 30, code
    t = catalog.REPORTS["comparativo"].build(w.t.id, NOV, {})
    assert t.totals[0] == "TOTAL" and t.totals[1:3] == [50, 300] and t.totals[-1] == 270 - 50


def test_tendencia_mensual(w):
    v = w.vehicle("AAA111")
    w.service(v, at(10), fare=100)
    w.service(v, at(10, month=9), fare=70)
    w.expense(v, 40, at(10, month=9))
    tr = svc.monthly_trend(w.t.id, today=date(2026, 11, 30))
    assert [x["month"].month for x in tr] == [6, 7, 8, 9, 10, 11]
    assert (tr[3]["income"], tr[3]["cost"], tr[5]["income"]) == (70, 40, 100)


def test_periodo_invalido(w):
    with pytest.raises(BusinessError) as e:
        svc.make_period(w.t.id, date(2026, 11, 2), date(2026, 11, 1))
    assert e.value.code == "invalid_period"
    with pytest.raises(BusinessError) as e:
        svc.make_period(w.t.id, date(2025, 1, 1), date(2026, 12, 31))
    assert e.value.code == "period_too_long"


def test_mensaje_de_negocio_llega_a_la_persona():
    assert str(BusinessError(code="x", title="Motivo concreto").detail) == "Motivo concreto"


# -------------------------------------------------------- aislamiento y permisos


def test_aislamiento_entre_empresas(w, tenant_b):
    v = w.vehicle("AAA111")
    w.service(v, at(10), fare=100)
    with context.tenant_context(tenant_b.id):
        assert svc.profitability(tenant_b.id, NOV).total.income == 0
        t = catalog.REPORTS["viajes"].build(tenant_b.id, NOV, {"vehicle": v.pk})
        assert t.rows == []


FIN = {"vehiculos", "viajes", "clientes", "rutas", "comparativo"}
ACCESO = {
    "OWNER": FIN | {"gastos", "servicios"},
    "FINANCE": FIN | {"gastos", "servicios"},
    "AUDITOR": FIN | {"gastos", "servicios"},
    "ADMIN": {"gastos", "servicios"},
    "DISPATCHER": {"servicios"},
    "DRIVER": set(),
}


@pytest.mark.parametrize("role", list(ACCESO))
def test_matriz_de_reportes_por_rol_en_api_y_panel(role):
    t = make_tenant(plan="PROFESIONAL")
    user = make_member(t, roles=(role,))
    api, panel = api_as(user, t), panel_client(user, t)
    for code in catalog.REPORTS:
        expected = 200 if code in ACCESO[role] else 403
        assert api.get(f"/api/v1/reports/{code}").status_code == expected, (role, code)
        assert panel.get(f"/app/reportes/{code}/").status_code == expected, (role, code)
        assert panel.get(f"/app/reportes/{code}/?formato=excel").status_code == expected, (role, code)
    d = api.get("/api/v1/dashboard")
    assert d.status_code == (403 if role == "DRIVER" else 200)
    if role != "DRIVER":
        assert ("financial" in d.data) == (role in ("OWNER", "FINANCE", "AUDITOR"))
    html = panel.get("/app/").content.decode()
    assert ("Ingreso y costo por mes" in html) == (role in ("OWNER", "FINANCE", "AUDITOR"))
    assert ("Servicios de hoy" in html) == (role != "DRIVER")


def test_administrador_ve_margen_solo_si_el_dueno_lo_activa():
    t = make_tenant()
    user = make_member(t, roles=("ADMIN",))
    c = api_as(user, t)
    assert c.get("/api/v1/reports/vehiculos").status_code == 403
    with context.tenant_context(t.id):
        TenantSettings.objects.filter(tenant=t).update(finance_margin_for_admin=True)
    assert c.get("/api/v1/reports/vehiculos").status_code == 200
    assert "financial" in c.get("/api/v1/dashboard").data


def test_el_despachador_no_ve_dinero_en_su_reporte(w):
    w.service(w.vehicle("AAA111"), at(10), fare=777_777)
    t = catalog.REPORTS["servicios"].build(w.t.id, NOV, {})
    assert "money" not in [k for _, k in t.columns] and 777_777 not in t.rows[0]


def test_reportes_avanzados_exigen_profesional():
    t = make_tenant(plan="ESENCIAL")
    user = make_member(t, roles=("OWNER",))
    api, panel = api_as(user, t), panel_client(user, t)
    for code in ("clientes", "rutas", "comparativo"):
        r = api.get(f"/api/v1/reports/{code}")
        assert r.status_code == 403 and r.data["code"] == "module_not_in_plan" and "PROFESIONAL" in r.data["available_in"]
        p = panel.get(f"/app/reportes/{code}/?formato=excel")
        assert p.status_code == 403 and "Profesional" in p.content.decode()
    for code in ("vehiculos", "viajes", "gastos", "servicios"):
        assert panel.get(f"/app/reportes/{code}/").status_code == 200
    assert "Disponible" not in panel.get("/app/reportes/vehiculos/").content.decode().split("<main")[1]
    assert "Anticipos por liquidar" not in panel.get("/app/").content.decode()


@pytest.mark.parametrize("status", ["SUSPENDIDA", "VENCIDA"])
def test_lectura_y_exportacion_siguen_con_la_cuenta_bloqueada(status):
    t = make_tenant()
    subscription(t, status=status)
    c = panel_client(make_member(t, roles=("OWNER",)), t)
    assert c.get("/app/").status_code == 200
    assert c.get("/app/reportes/vehiculos/?formato=excel").status_code == 200


@pytest.mark.parametrize("q", ["desde=ayer", "desde=2026-12-01&hasta=2026-11-01", "vehicle=no-uuid", "desde=2020-01-01&hasta=2026-01-01"])
def test_filtros_invalidos_avisan_sin_romper(q):
    t = make_tenant()
    user = make_member(t, roles=("OWNER",))
    r = panel_client(user, t).get(f"/app/reportes/viajes/?{q}", follow=True)
    assert r.status_code == 200 and r.redirect_chain
    assert panel_client(user, t).get(f"/app/?{q}").status_code == 200
    q = q.replace("desde", "from").replace("hasta", "to")
    assert api_as(user, t).get(f"/api/v1/reports/viajes?{q}").status_code == 422
    assert api_as(user, t).get("/api/v1/reports/no-existe").status_code == 404


# ------------------------------------------------------------------- Excel


def book(client, code, q="desde=2026-11-01&hasta=2026-11-30"):
    r = client.get(f"/app/reportes/{code}/?formato=excel&{q}")
    assert r.status_code == 200 and "no-store" in r["Cache-Control"] and r["Content-Disposition"].endswith('.xlsx"')
    return load_workbook(BytesIO(r.content))


def test_excel_cuadra_con_el_dashboard_y_queda_auditado(w):
    v = w.vehicle("AAA111")
    s = w.service(v, at(10), fare=280_000)
    w.expense(v, 60_000, at(10), s)
    w.expense(v, 15_000, at(11))
    w.expense(v, 1_234, at(1, month=12), s)
    c = panel_client(w.owner, w.t)
    for code in ("vehiculos", "viajes"):
        wb = book(c, code)
        ws = wb["Datos"]
        head = [x.value for x in ws[1]]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        for col in ("Ingreso", "Costo", "Margen"):
            i = head.index(col)
            assert sum(r[i] for r in rows[:-1]) == rows[-1][i], (code, col)
        assert rows[-1][0] == "TOTAL"
        rec = list(wb["Conciliación"].iter_rows(min_row=2, values_only=True))
        assert rec[-1][1] == 0  # diferencia
        assert rec[-2][1] == 75_000
    api = api_as(w.owner, w.t).get("/api/v1/dashboard?from=2026-11-01&to=2026-11-30").data["financial"]
    assert api["cost_cop"] == 75_000 and api["income_cop"] == 280_000
    with context.tenant_context(w.t.id):
        ev = AuditEvent.objects.filter(action="Reporte exportado a Excel").first()
        assert ev.actor == w.owner and ev.changes["reporte"] in ("vehiculos", "viajes")


@pytest.mark.parametrize("evil", ['=HYPERLINK("http://x.test","clic")', "+1+1", "-2+3", "@SUM(A1)", "\t=1+1", "=cmd|' /C calc'!A0"])
def test_excel_no_ejecuta_texto_como_formula(w, evil):
    v = w.vehicle("AAA111")
    w.expense(v, 10, at(10), vendor_name=evil, notes=evil)
    for row in book(panel_client(w.owner, w.t), "gastos")["Datos"].iter_rows(min_row=2):
        for cell in row:
            assert cell.data_type != "f"
            if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@", "\t")):
                assert cell.quotePrefix


def test_excel_filtra_limpia_caracteres_y_usa_hora_de_la_empresa(w):
    a, b = w.vehicle("AAA111"), w.vehicle("BBB222")
    w.expense(a, 10, at(10, 8), notes="con\x00nulo\x0bcontrol".replace("\x00", ""))
    w.expense(b, 20, at(10, 9))
    wb = book(panel_client(w.owner, w.t), "gastos", f"desde=2026-11-01&hasta=2026-11-30&vehicle={a.pk}")
    rows = list(wb["Datos"].iter_rows(min_row=2, values_only=True))
    assert len(rows) == 2 and rows[-1][2] == 10
    assert rows[0][0] == datetime(2026, 11, 10, 8, 0)
    assert "AAA111" in [r[1] for r in wb["Resumen"].iter_rows(values_only=True)]


def test_excel_de_periodo_vacio_se_genera(w):
    for code in catalog.REPORTS:
        wb = book(panel_client(w.owner, w.t), code)
        assert wb["Datos"].max_row >= 1


def test_demasiadas_filas_piden_acortar_el_periodo(w, monkeypatch):
    monkeypatch.setattr(svc, "MAX_ROWS", 2)
    v = w.vehicle("AAA111")
    for i in range(3):
        w.expense(v, 10, at(10 + i))
        w.service(v, at(10 + i))
    for code in ("gastos", "servicios", "viajes"):
        with pytest.raises(BusinessError) as e:
            catalog.REPORTS[code].build(w.t.id, NOV, {})
        assert e.value.code == "too_many_rows", code


def test_consultas_no_crecen_con_los_datos(w, django_assert_max_num_queries):
    v = w.vehicle("AAA111")
    for i in range(25):
        s = w.service(v, at(1 + i))
        w.expense(v, 100, at(1 + i), s)
    with django_assert_max_num_queries(16):
        prof(w)
    with django_assert_max_num_queries(8):
        catalog.REPORTS["servicios"].build(w.t.id, NOV, {})


def test_operativo(w):
    v = w.vehicle("AAA111")
    now = timezone.now().astimezone(BOG).replace(hour=12)
    w.service(v, now, status="PROGRAMADO", trip=False)
    w.service(v, now + timedelta(hours=3), status="CANCELADO", trip=False)
    w.driver.license_expiry = now.date() + timedelta(days=5)
    w.driver.save()
    ops = svc.operational(w.t.id, svc.Period(now.date(), now.date(), BOG))
    assert ops["today_total"] == 2 and ops["cancelled"] == 1 and ops["licenses_expiring"] == 1 and ops["vehicles_active"] == 1


def test_geometria_del_grafico_sin_datos_no_divide_por_cero():
    from apps.panel.report_views import chart, nice_top

    assert [nice_top(v) for v in (1, 9, 10, 3_290_000, 4_000_001)] == [1, 10, 10, 4_000_000, 6_000_000]

    out = chart([{"month": date(2026, 11, 1), "income": 0, "cost": 0}])
    assert out["bars"][0]["hi"] == 0 and SimpleNamespace(**out).top == 1
