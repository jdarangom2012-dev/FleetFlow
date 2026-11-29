"""Panel financiero (Sprint 04)."""

import hashlib

import pytest
from django.test import Client
from django.utils import timezone

from apps.core import context
from apps.expenses import services as money
from apps.expenses.models import Expense, ExpenseCategory, Settlement
from apps.fleet import services as fleet
from apps.fleet.models import Driver

from .conftest import PASSWORD, add_totp, current_code, make_member, make_tenant

pytestmark = pytest.mark.django_db
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def login(t, roles):
    u = make_member(t, roles=roles)
    dev = add_totp(u)
    c = Client()
    c.post("/app/ingresar/", {"email": u.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(dev)})
    c.get("/app/empresa/")
    return c, u


def test_financiero_aprueba_rechaza_y_liquida_desde_el_panel():
    t = make_tenant()
    owner = make_member(t, roles=("OWNER",))
    du = make_member(t, roles=("DRIVER",))
    c, fin = login(t, ("FINANCE",))
    with context.tenant_context(t.id, user_id=owner.pk):
        money.ensure_categories(t.id)
        v = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="PFN001", type="VAN", capacity=10)
        d = Driver.objects.create(full_name="Conductor Panel Finanzas", user=du)
        e1 = money.create_expense(
            tenant_id=t.id,
            actor=du,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=ExpenseCategory.objects.get(code="PEAJE"),
            amount_cop=12500,
            occurred_at=timezone.now(),
        )
        e2 = money.create_expense(
            tenant_id=t.id,
            actor=du,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=ExpenseCategory.objects.get(code="ALIMENTACION"),
            amount_cop=18000,
            occurred_at=timezone.now(),
        )
        money.store_attachment(expense=e2, data=JPEG, declared_sha256=hashlib.sha256(JPEG).hexdigest(), actor=du, max_bytes=10_000)
    html = c.get("/app/gastos/").content.decode()
    assert "$12.500" in html and "Comprobante 1" in html
    c.post("/app/gastos/", {"expense": str(e1.id), "action": "approve"})
    r = c.post("/app/gastos/", {"expense": str(e2.id), "action": "reject", "reason": ""}, follow=True)
    assert "motivo" in r.content.decode().lower()
    c.post("/app/gastos/", {"expense": str(e2.id), "action": "reject", "reason": "No es de la ruta"})
    with context.tenant_context(t.id):
        assert Expense.objects.get(pk=e1.pk).status == "APROBADO" and Expense.objects.get(pk=e2.pk).status == "RECHAZADO"
        att = e2.attachments.first()
    assert c.get(f"/app/gastos/comprobantes/{att.id}/").status_code == 200
    c.post("/app/anticipos/", {"driver": str(d.id), "amount_cop": 50000, "notes": "Viáticos"})
    today = timezone.localdate().isoformat()
    html = c.get("/app/liquidaciones/", {"driver": str(d.id), "period_start": today, "period_end": today}).content.decode()
    assert "$37.500" in html  # 50.000 − 12.500
    c.post("/app/liquidaciones/", {"driver": str(d.id), "period_start": today, "period_end": today})
    with context.tenant_context(t.id):
        st = Settlement.objects.get()
    c.post(f"/app/liquidaciones/{st.id}/", {"action": "close"})
    with context.tenant_context(t.id):
        assert Settlement.objects.get().status == "CERRADA"


def test_conductor_y_despachador_no_ven_finanzas():
    t = make_tenant()
    for roles in (("DRIVER",), ("DISPATCHER",)):
        c = Client()
        u = make_member(t, roles=roles)
        c.post("/app/ingresar/", {"email": u.email, "password": PASSWORD})
        c.get("/app/empresa/")
        for url in ("/app/gastos/", "/app/anticipos/", "/app/liquidaciones/"):
            assert c.get(url).status_code == 403, (roles, url)


def test_campos_de_fecha_del_panel_usan_formato_iso_del_navegador():
    """<input type="date"> solo acepta AAAA-MM-DD: con el formato local (dd/mm/aaaa) el campo se ve vacío."""
    from datetime import date, datetime

    from apps.panel.finance_views import SettlementForm
    from apps.panel.fleet_views import ServiceForm

    html = str(SettlementForm(drivers=[], initial={"period_start": date(2026, 11, 1), "period_end": date(2026, 11, 29)}))
    assert 'value="2026-11-01"' in html and 'value="2026-11-29"' in html
    for name, field in ServiceForm.base_fields.items():
        if getattr(field.widget, "input_type", "") == "datetime-local":
            assert field.widget.format == "%Y-%m-%dT%H:%M", name
    assert datetime(2026, 11, 29, 8, 0).strftime("%Y-%m-%dT%H:%M") == "2026-11-29T08:00"
