"""Sprint 04: reglas de dinero, estados, comprobantes, anticipos, liquidaciones y sincronización."""

import hashlib
import uuid
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.core import context
from apps.core.errors import BusinessError
from apps.expenses import services as money
from apps.expenses.models import Advance, Expense, ExpenseCategory, Settlement
from apps.fleet import services as fleet
from apps.fleet.models import Driver
from apps.tenancy.models import TenantSettings

from .conftest import add_totp, api_as, make_member, make_tenant

pytestmark = pytest.mark.django_db

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"factura-ficticia"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def setup():
    t = make_tenant()
    owner = make_member(t, roles=("OWNER",))
    finance = make_member(t, roles=("FINANCE",))
    finance2 = make_member(t, roles=("FINANCE",))
    driver_user = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        money.ensure_categories(t.id)
        v = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="GAS001", type="VAN", capacity=12, odometer_km=5000)
        d = Driver.objects.create(full_name="Conductor Gastos", user=driver_user)
    return t, owner, finance, finance2, driver_user, v, d


def cat(code):
    return ExpenseCategory.objects.get(code=code)


def expense(t, user, d, v, code="PEAJE", amount=15000, **kw):
    with context.tenant_context(t.id, user_id=user.pk):
        return money.create_expense(
            tenant_id=t.id,
            actor=user,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=cat(code),
            amount_cop=amount,
            occurred_at=kw.pop("at", timezone.now()),
            **kw,
        )


# ------------------------------------------------------------- reglas


def test_valor_entero_positivo_y_combustible_completo():
    t, owner, fin, _, du, v, d = setup()
    with context.tenant_context(t.id, user_id=du.pk):
        for bad in (0, -100, 12.5):
            with pytest.raises(BusinessError):
                money.create_expense(
                    tenant_id=t.id,
                    actor=du,
                    actor_roles={"DRIVER"},
                    driver=d,
                    vehicle=v,
                    category=cat("PEAJE"),
                    amount_cop=bad,
                    occurred_at=timezone.now(),
                )
        with pytest.raises(BusinessError) as e:
            money.create_expense(
                tenant_id=t.id,
                actor=du,
                actor_roles={"DRIVER"},
                driver=d,
                vehicle=v,
                category=cat("COMBUSTIBLE"),
                amount_cop=120000,
                occurred_at=timezone.now(),
            )
        assert e.value.code == "fuel_details_required"
        exp = money.create_expense(
            tenant_id=t.id,
            actor=du,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=cat("COMBUSTIBLE"),
            amount_cop=120000,
            occurred_at=timezone.now(),
            fuel={"fuel_type": "ACPM", "quantity": "8.500", "unit": "GAL", "odometer_km": 5100, "full_tank": True},
        )
        exp.fuel.refresh_from_db()
        assert float(exp.fuel.quantity) == 8.5 and exp.status == "PENDIENTE"


def test_conductor_solo_registra_gastos_propios():
    t, owner, fin, _, du, v, d = setup()
    other = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=other.pk), pytest.raises(BusinessError) as e:
        money.create_expense(
            tenant_id=t.id,
            actor=other,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=cat("PEAJE"),
            amount_cop=1000,
            occurred_at=timezone.now(),
        )
    assert e.value.code == "permission_denied"


def test_nadie_aprueba_sus_propios_gastos():
    t, owner, fin, _, du, v, d = setup()
    with context.tenant_context(t.id, user_id=fin.pk):
        fin_driver = Driver.objects.create(full_name="Financiero que también conduce", user=fin)
        own = money.create_expense(
            tenant_id=t.id,
            actor=fin,
            actor_roles={"FINANCE"},
            driver=fin_driver,
            vehicle=v,
            category=cat("PEAJE"),
            amount_cop=9000,
            occurred_at=timezone.now(),
        )
        with pytest.raises(BusinessError) as e:
            money.approve(own, actor=fin)
        assert e.value.code == "self_approval"


def test_aprobado_no_se_edita_se_reversa_y_reemplaza():
    t, owner, fin, _, du, v, d = setup()
    exp = expense(t, du, d, v, amount=20000)
    with context.tenant_context(t.id, user_id=fin.pk):
        money.approve(exp, actor=fin)
        exp.refresh_from_db()
        with pytest.raises(BusinessError) as e:
            money.update_pending(exp, actor=du, base_version=exp.version, changes={"amount_cop": 25000})
        assert e.value.code in ("permission_denied", "expense_not_editable")
        # Ni siquiera saltándose el servicio: el trigger de la BD lo impide.
        with pytest.raises(DatabaseError), transaction.atomic():
            Expense.objects.filter(pk=exp.pk).update(amount_cop=1)
        with pytest.raises(BusinessError):
            money.void(exp, actor=fin, reason="")
        voided, new = money.void(exp, actor=fin, reason="El valor real era 25.000", replacement={"amount_cop": 25000})
        assert voided.status == "ANULADO" and new.status == "PENDIENTE" and new.reversal_of_id == exp.id


def test_rechazo_exige_motivo_y_es_final():
    t, owner, fin, _, du, v, d = setup()
    exp = expense(t, du, d, v)
    with context.tenant_context(t.id, user_id=fin.pk):
        with pytest.raises(BusinessError):
            money.reject(exp, actor=fin, reason="  ")
        money.reject(exp, actor=fin, reason="No corresponde a la ruta")
        with pytest.raises(BusinessError):
            money.approve(exp, actor=fin)


def test_comprobante_obligatorio_segun_categoria():
    t, owner, fin, _, du, v, d = setup()
    exp = expense(t, du, d, v, code="REPUESTOS", amount=300000)
    with context.tenant_context(t.id, user_id=fin.pk):
        with pytest.raises(BusinessError) as e:
            money.approve(exp, actor=fin)
        assert e.value.code == "receipt_required"
        money.store_attachment(expense=exp, data=JPEG, declared_sha256=hashlib.sha256(JPEG).hexdigest(), actor=du, max_bytes=10_000_000)
        money.approve(exp, actor=fin)


def test_duplicado_sugerido_no_borrado():
    t, owner, fin, _, du, v, d = setup()
    a = expense(t, du, d, v, amount=11800)
    b = expense(t, du, d, v, amount=11800)
    with context.tenant_context(t.id):
        assert Expense.objects.get(pk=b.pk).possible_duplicate_of_id == a.id
        assert Expense.objects.count() == 2


# ---------------------------------------------------------- comprobantes


def test_comprobante_verifica_tipo_tamano_y_hash():
    t, owner, fin, _, du, v, d = setup()
    exp = expense(t, du, d, v)
    with context.tenant_context(t.id, user_id=du.pk):
        with pytest.raises(BusinessError) as e:
            money.store_attachment(expense=exp, data=b"MZ\x90\x00 ejecutable", declared_sha256="", actor=du, max_bytes=1000)
        assert e.value.code == "unsupported_file"
        with pytest.raises(BusinessError) as e:
            money.store_attachment(expense=exp, data=JPEG, declared_sha256="0" * 64, actor=du, max_bytes=10_000)
        assert e.value.code == "checksum_mismatch"
        with pytest.raises(BusinessError) as e:
            money.store_attachment(expense=exp, data=JPEG, declared_sha256="", actor=du, max_bytes=50)
        assert e.value.code == "file_too_large"
        sha = hashlib.sha256(PNG).hexdigest()
        a1 = money.store_attachment(expense=exp, data=PNG, declared_sha256=sha, actor=du, max_bytes=10_000)
        a2 = money.store_attachment(expense=exp, data=PNG, declared_sha256=sha, actor=du, max_bytes=10_000)
        assert a1.pk == a2.pk and a1.mime == "image/png"  # reintento idempotente
        assert a1.object_key.startswith(f"tenants/{t.id}/")


def test_api_carga_y_descarga_con_aislamiento():
    t, owner, fin, _, du, v, d = setup()
    exp = expense(t, du, d, v)
    add_totp(fin)
    client = api_as(du, t)
    up = client.post(
        "/api/v1/attachments",
        {
            "attachment_id": str(uuid.uuid4()),
            "expense_id": str(exp.id),
            "sha256": hashlib.sha256(JPEG).hexdigest(),
            "file": SimpleUploadedFile("factura.jpg", JPEG, "image/jpeg"),
        },
        format="multipart",
    )
    assert up.status_code == 201, up.data
    att_id = up.data["id"]
    r = api_as(fin, t).get(f"/api/v1/attachments/{att_id}")
    assert r.status_code == 200 and b"".join(r.streaming_content).endswith(b"factura-ficticia")
    other_driver = make_member(t, roles=("DRIVER",))
    assert api_as(other_driver, t).get(f"/api/v1/attachments/{att_id}").status_code == 404
    t2 = make_tenant()
    o2 = make_member(t2, roles=("OWNER",))
    add_totp(o2)
    assert api_as(o2, t2).get(f"/api/v1/attachments/{att_id}").status_code == 404


# ---------------------------------------------------- anticipos y liquidación


def test_liquidacion_saldo_cierre_y_reembolso():
    t, owner, fin, fin2, du, v, d = setup()
    today = timezone.localdate()
    with context.tenant_context(t.id, user_id=fin.pk):
        money.create_advance(tenant_id=t.id, driver=d, amount_cop=200000, delivered_at=timezone.now(), actor=fin)
    e1 = expense(t, du, d, v, amount=120000, code="PEAJE")
    e2 = expense(t, du, d, v, amount=47000, code="ALIMENTACION")
    with context.tenant_context(t.id, user_id=fin.pk):
        money.approve(e1, actor=fin)
        p = money.preview(d, today, today)
        assert p["pending_count"] == 1 and p["balance"] == 200000 - 120000
        st = money.create_settlement(tenant_id=t.id, driver=d, start=today, end=today, actor=fin)
        with pytest.raises(BusinessError) as e:
            money.close_settlement(st, actor=fin2)
        assert e.value.code == "pending_expenses"
        money.reject(e2, actor=fin, reason="Sin soporte")
        st = money.close_settlement(st, actor=fin2)
        assert (st.advances_total_cop, st.expenses_total_cop, st.balance_cop, st.status) == (200000, 120000, 80000, "CERRADA")
        assert Advance.objects.get().status == "LIQUIDADO"
        with pytest.raises(BusinessError) as e:
            money.void(e1, actor=fin2, reason="tarde")
        assert e.value.code == "in_closed_settlement"
    # Saldo negativo: la empresa reembolsa
    e3 = expense(t, du, d, v, amount=90000, code="HOSPEDAJE", at=timezone.now() + timedelta(minutes=1))
    with context.tenant_context(t.id, user_id=fin.pk):
        money.store_attachment(expense=e3, data=JPEG, declared_sha256="", actor=du, max_bytes=10_000)
        money.approve(e3, actor=fin)
        st2 = money.create_settlement(tenant_id=t.id, driver=d, start=today, end=today, actor=fin)
        assert st2.balance_cop == -90000


def test_gasto_en_una_sola_liquidacion_activa_y_doble_control():
    t, owner, fin, fin2, du, v, d = setup()
    today = timezone.localdate()
    e1 = expense(t, du, d, v, amount=30000)
    with context.tenant_context(t.id, user_id=fin.pk):
        TenantSettings.objects.filter(tenant_id=t.id).update(double_control=True)
        money.approve(e1, actor=fin)
        st = money.create_settlement(tenant_id=t.id, driver=d, start=today, end=today, actor=fin)
        with pytest.raises(BusinessError) as e:
            money.create_settlement(tenant_id=t.id, driver=d, start=today, end=today, actor=fin)
        assert e.value.code == "nothing_to_settle"
        with pytest.raises(BusinessError) as e:
            money.close_settlement(st, actor=fin)
        assert e.value.code == "double_control"
        money.close_settlement(st, actor=fin2)


def test_anular_liquidacion_libera_gastos_y_anticipos():
    t, owner, fin, _, du, v, d = setup()
    today = timezone.localdate()
    with context.tenant_context(t.id, user_id=fin.pk):
        money.create_advance(tenant_id=t.id, driver=d, amount_cop=50000, delivered_at=timezone.now(), actor=fin)
        st = money.create_settlement(tenant_id=t.id, driver=d, start=today, end=today, actor=fin)
        assert Advance.objects.get().status == "EN_LIQUIDACION"
        money.void_settlement(st, actor=fin, reason="Periodo equivocado")
        assert Advance.objects.get().status == "ENTREGADO"
        assert money.create_settlement(tenant_id=t.id, driver=d, start=today, end=today, actor=fin).advances_total_cop == 50000
        assert Settlement.objects.count() == 2


# ------------------------------------------------------------ sincronización


def _push(client, events):
    did = str(uuid.uuid4())
    client.post("/api/v1/devices/register", {"id": did, "platform": "android"}, format="json")
    return client.post("/api/v1/sync/push", {"device_id": did, "events": events}, format="json").data["results"]


def _ev(entity_id, op, payload, base=None):
    return {
        "event_id": str(uuid.uuid4()),
        "entity": "expense",
        "entity_id": entity_id,
        "operation": op,
        "base_version": base,
        "schema_version": 1,
        "occurred_at": timezone.now().isoformat(),
        "payload": payload,
    }


def test_gasto_offline_y_conflicto_financiero_nunca_last_write_wins():
    t, owner, fin, _, du, v, d = setup()
    client = api_as(du, t)
    eid = str(uuid.uuid4())
    payload = {
        "vehicle_id": str(v.id),
        "category": "COMBUSTIBLE",
        "amount_cop": 150000,
        "occurred_at": timezone.now().isoformat(),
        "vendor_name": "EDS Ficticia La 80",
        "fuel": {"fuel_type": "ACPM", "quantity": "10.250", "unit": "GAL", "odometer_km": 5200, "full_tank": True},
    }
    create = _ev(eid, "create", payload)
    [r] = _push(client, [create])
    assert r["status"] == "acked" and r["record"]["fuel"]["quantity"] == "10.250"
    assert _push(client, [create])[0]["status"] == "acked"  # reintento sin duplicar
    with context.tenant_context(t.id, user_id=fin.pk):
        assert Expense.objects.filter(pk=eid).count() == 1
        exp = Expense.objects.get(pk=eid)
        money.store_attachment(expense=exp, data=JPEG, declared_sha256="", actor=du, max_bytes=10_000)
        money.approve(exp, actor=fin)
    # El conductor corrigió sin señal antes de saber que ya fue aprobado: conflicto, no se pisa el dinero.
    [r] = _push(client, [_ev(eid, "update", {"amount_cop": 160000}, base=1)])
    assert r["status"] == "conflict" and r["server_record"]["status"] == "APROBADO"
    with context.tenant_context(t.id):
        assert Expense.objects.get(pk=eid).amount_cop == 150000


def test_conductor_recibe_estado_de_sus_gastos_y_anticipos_por_pull():
    t, owner, fin, _, du, v, d = setup()
    client = api_as(du, t)
    cursor = client.get("/api/v1/sync/bootstrap").data["cursor"]
    exp = expense(t, du, d, v, amount=8000)
    with context.tenant_context(t.id, user_id=fin.pk):
        money.reject(exp, actor=fin, reason="Duplicado de otro recibo")
        money.create_advance(tenant_id=t.id, driver=d, amount_cop=100000, delivered_at=timezone.now(), actor=fin)
    changes = client.get("/api/v1/sync/pull", {"cursor": cursor}).data["changes"]
    by = {(c["entity"], c["data"].get("status")) for c in changes if c["op"] == "upsert"}
    assert ("expense", "RECHAZADO") in by and ("advance", "ENTREGADO") in by
    other = make_member(t, roles=("DRIVER",))
    assert [c for c in api_as(other, t).get("/api/v1/sync/bootstrap").data["records"] if c["entity"] in ("expense", "advance")] == []
