"""Base de los conductores (pedido de un cliente, 16-dic-2026): plata para peajes y gastos del camino.

La base es el mismo anticipo (Advance): se registra con su día, se suma por semana y conductor, y el saldo es
base sin liquidar menos gastos aprobados sin liquidar. Datos ficticios.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.core import context
from apps.expenses import services as money
from apps.expenses.models import Advance, AdvanceStatus, ExpenseCategory
from apps.fleet import services as fleet
from apps.fleet.models import Driver

from .conftest import make_member, make_tenant
from .test_panel_finanzas import login

pytestmark = pytest.mark.django_db


def _setup(t):
    owner = make_member(t, roles=("OWNER",))
    du = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        money.ensure_categories(t.id)
        v = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="BAS001", type="VAN", capacity=10)
        d = Driver.objects.create(full_name="Conductor Base Ficticio", user=du)
        Driver.objects.create(full_name="Otro Conductor Ficticio")
    return owner, du, v, d


def _expense(t, du, d, v, amount, status="APROBADO", when=None, approver=None):
    with context.tenant_context(t.id, user_id=du.pk):
        e = money.create_expense(
            tenant_id=t.id,
            actor=du,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=ExpenseCategory.objects.get(code="PEAJE"),
            amount_cop=amount,
            occurred_at=when or timezone.now(),
        )
    if status == "APROBADO":
        with context.tenant_context(t.id, user_id=approver.pk):
            money.approve(e, actor=approver)
    return e


def test_administrador_registra_base_por_dia_y_la_semana_va_sumando():
    t = make_tenant()
    owner, du, v, d = _setup(t)
    c, admin = login(t, ("ADMIN",))
    today = timezone.localdate()
    monday = money.week_start(today)
    # Tres entregas en la semana (una de un día anterior, si hoy no es lunes) y una del registro rápido.
    earlier = monday if today != monday else today
    r = c.post("/app/base/", {"driver": str(d.id), "amount_cop": 60000, "day": earlier.isoformat(), "notes": "Peajes"})
    assert r.status_code == 302
    c.post("/app/base/", {"driver": str(d.id), "amount_cop": 40000})  # «Dar base hoy»: sin fecha = hoy
    c.post("/app/base/", {"driver": str(d.id), "amount_cop": 40000, "day": today.isoformat()})
    _expense(t, du, d, v, 25000, approver=owner)
    _expense(t, du, d, v, 9000, status="PENDIENTE")
    with context.tenant_context(t.id):
        assert Advance.objects.filter(driver=d).count() == 3
        summary = money.base_summary(Driver.objects.filter(deleted_at__isnull=True).order_by("full_name"), today)
    row = next(r for r in summary["rows"] if r["driver"].pk == d.pk)
    assert row["week_base"] == 140000 and row["open_base"] == 140000
    assert row["days"][today.weekday()] == (140000 if earlier == today else 80000)
    assert row["week_approved"] == 25000 and row["week_pending"] == 9000
    assert row["balance"] == 115000  # le queda: 140.000 − 25.000
    assert row["last_amount"] == 40000
    other = next(r for r in summary["rows"] if r["driver"].pk != d.pk)
    assert other["week_base"] == 0 and other["balance"] == 0
    html = c.get("/app/base/").content.decode()
    assert "Base de conductores" in html and "$140.000" in html and "$115.000" in html and "Dar base hoy" in html


def test_base_no_acepta_fecha_futura_ni_muy_antigua():
    t = make_tenant()
    owner, du, v, d = _setup(t)
    c, _ = login(t, ("FINANCE",))
    tomorrow = timezone.localdate() + timedelta(days=1)
    html = c.post("/app/base/", {"driver": str(d.id), "amount_cop": 10000, "day": tomorrow.isoformat()}, follow=True).content.decode()
    assert "fecha futura" in html
    old = timezone.localdate() - timedelta(days=90)
    c.post("/app/base/", {"driver": str(d.id), "amount_cop": 10000, "day": old.isoformat()})
    with context.tenant_context(t.id):
        assert not Advance.objects.exists()


def test_semana_anterior_y_base_registrada_para_un_dia_pasado():
    t = make_tenant()
    owner, du, v, d = _setup(t)
    c, _ = login(t, ("OWNER",))
    last_week = timezone.localdate() - timedelta(days=7)
    c.post("/app/base/", {"driver": str(d.id), "amount_cop": 30000, "day": last_week.isoformat()})
    with context.tenant_context(t.id):
        a = Advance.objects.get()
        assert timezone.localtime(a.delivered_at).date() == last_week
        drivers = Driver.objects.all()
        this_week = money.base_summary(drivers, timezone.localdate())
        prev = money.base_summary(drivers, last_week)
    row = lambda s: next(r for r in s["rows"] if r["driver"].pk == d.pk)  # noqa: E731
    assert row(this_week)["week_base"] == 0 and row(this_week)["open_base"] == 30000
    assert row(prev)["week_base"] == 30000 and row(prev)["days"][last_week.weekday()] == 30000
    html = c.get("/app/base/", {"semana": last_week.isoformat()}).content.decode()
    assert "$30.000" in html and "Semana siguiente" in html


def test_base_anulada_no_suma_y_la_liquidada_sale_del_saldo():
    t = make_tenant()
    owner, du, v, d = _setup(t)
    c, fin = login(t, ("FINANCE",))
    c.post("/app/base/", {"driver": str(d.id), "amount_cop": 50000})
    c.post("/app/base/", {"driver": str(d.id), "amount_cop": 20000})
    _expense(t, du, d, v, 30000, approver=owner)
    with context.tenant_context(t.id):
        wrong = Advance.objects.get(amount_cop=20000)
    c.post("/app/base/", {"action": "void", "advance": str(wrong.id), "reason": "Valor equivocado"})
    with context.tenant_context(t.id):
        assert Advance.objects.get(pk=wrong.pk).status == AdvanceStatus.VOIDED
        row = next(r for r in money.base_summary(Driver.objects.all(), timezone.localdate())["rows"] if r["driver"].pk == d.pk)
        assert row["week_base"] == 50000 and row["balance"] == 20000
    today = timezone.localdate().isoformat()
    c.post("/app/liquidaciones/", {"driver": str(d.id), "period_start": today, "period_end": today})
    with context.tenant_context(t.id):
        from apps.expenses.models import Settlement

        st = Settlement.objects.get()
    c.post(f"/app/liquidaciones/{st.id}/", {"action": "close"})
    with context.tenant_context(t.id):
        row = next(r for r in money.base_summary(Driver.objects.all(), timezone.localdate())["rows"] if r["driver"].pk == d.pk)
    # La semana sigue mostrando lo entregado, pero el saldo vuelve a cero tras liquidar.
    assert row["week_base"] == 50000 and row["open_base"] == 0 and row["open_spent"] == 0 and row["balance"] == 0
    # El teléfono recibe el gasto marcado como liquidado para no restarlo otra vez de su saldo.
    from apps.sync.handlers import ExpenseHandler
    from apps.sync.models import ChangeLog

    with context.tenant_context(t.id):
        exp = d.expenses.get()
        assert ExpenseHandler().serialize(exp)["settled"] is True
        assert ChangeLog.objects.filter(entity="expense", entity_id=exp.pk, owner_user_id=du.pk).count() >= 2


def test_roles_sin_permiso_no_registran_base_y_auditor_solo_ve():
    t = make_tenant()
    owner, du, v, d = _setup(t)
    disp, _ = login(t, ("DISPATCHER",))
    assert disp.get("/app/base/").status_code == 403
    assert disp.post("/app/base/", {"driver": str(d.id), "amount_cop": 10000}).status_code == 403
    aud, _ = login(t, ("AUDITOR",))
    html = aud.get("/app/base/").content.decode()
    assert "Base de conductores" in html and "Registrar base" not in html and "Dar base hoy" not in html
    aud.post("/app/base/", {"driver": str(d.id), "amount_cop": 10000})
    with context.tenant_context(t.id):
        assert not Advance.objects.exists()


def test_base_aislada_entre_empresas():
    ta, tb = make_tenant(), make_tenant()
    _, _, _, da = _setup(ta)
    _, _, _, db = _setup(tb)
    ca, _ = login(ta, ("ADMIN",))
    ca.post("/app/base/", {"driver": str(da.id), "amount_cop": 77000})
    # Intentar dar base a un conductor de otra empresa no registra nada.
    ca.post("/app/base/", {"driver": str(db.id), "amount_cop": 88000})
    cb, _ = login(tb, ("ADMIN",))
    html = cb.get("/app/base/").content.decode()
    assert "$77.000" not in html and "$88.000" not in html
    with context.tenant_context(tb.id):
        assert not Advance.objects.exists()
    with context.tenant_context(ta.id):
        assert list(Advance.objects.values_list("amount_cop", flat=True)) == [77000]


def test_url_anterior_de_anticipos_sigue_funcionando():
    t = make_tenant()
    c, _ = login(t, ("OWNER",))
    assert c.get("/app/anticipos/").status_code == 200
