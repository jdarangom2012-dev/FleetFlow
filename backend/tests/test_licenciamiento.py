"""Licenciamiento: módulos por plan, cupos transaccionales y suspensión (requisitos 5, 6, 7 y 10)."""

import threading
from datetime import date, timedelta

import pytest
from django.db import connection, transaction

from apps.audit.models import AuditEvent
from apps.core import context
from apps.core.errors import LicenseLimitReached, ModuleNotInPlan, SubscriptionExpired, SubscriptionSuspended
from apps.licensing import services
from apps.licensing.models import Subscription, SubscriptionChange, SubscriptionStatus

from .conftest import make_staff, make_tenant

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("plan", "incluidos", "excluidos"),
    [
        ("ESENCIAL", {"CORE", "INSPECTIONS", "DOCUMENTS", "REPORTS", "MAINTENANCE"}, {"GPS", "VOICE", "SETTLEMENTS"}),
        ("PROFESIONAL", {"GPS", "GEOFENCES", "MAINTENANCE", "PASSENGER_LINK"}, {"VOICE", "OCR", "ASSISTANT"}),
        ("INTELIGENTE", {"VOICE", "OCR", "ASSISTANT", "GPS", "CORE"}, set()),
    ],
)
def test_modulos_segun_plan(plan, incluidos, excluidos):
    t = make_tenant(plan=plan)
    with context.tenant_context(t.id):
        ent = services.entitlements(t.id)
        assert incluidos <= set(ent.modules)
        assert not (excluidos & set(ent.modules))
        for code in excluidos:
            with pytest.raises(ModuleNotInPlan):
                services.assert_module(t.id, code)


def test_suscripcion_fuera_de_vigencia_se_trata_como_vencida():
    t = make_tenant(ends_at=date.today() - timedelta(days=1))
    with context.tenant_context(t.id):
        assert services.entitlements(t.id).subscription_status == SubscriptionStatus.EXPIRED
        with pytest.raises(SubscriptionExpired):
            services.assert_operative(t.id)


def test_suspendida_no_opera_pero_conserva_datos():
    t = make_tenant(status=SubscriptionStatus.SUSPENDED)
    with context.tenant_context(t.id):
        with pytest.raises(SubscriptionSuspended):
            services.assert_operative(t.id)
        assert Subscription.objects.filter(tenant=t).exists()


def _count_slots(tenant_id):
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM tmp_slot WHERE tenant_id = %s", [str(tenant_id)])
        return cur.fetchone()[0]


def test_cupo_rechaza_al_llegar_al_limite():
    t = make_tenant(max_vehicles=2)
    with connection.cursor() as cur:
        cur.execute("CREATE TEMP TABLE tmp_slot (tenant_id uuid)")
    with context.system_context(tenant_id=t.id):
        for _ in range(2):
            with transaction.atomic():
                services.reserve_vehicle_slot(t.id, _count_slots)
                with connection.cursor() as cur:
                    cur.execute("INSERT INTO tmp_slot VALUES (%s)", [str(t.id)])
        with pytest.raises(LicenseLimitReached) as exc, transaction.atomic():
            services.reserve_vehicle_slot(t.id, _count_slots)
    assert exc.value.extra == {"used": 2, "max": 2}


@pytest.mark.django_db(transaction=True)
def test_cupo_exige_transaccion():
    t = make_tenant()
    with context.system_context(tenant_id=t.id), pytest.raises(RuntimeError):
        services.reserve_vehicle_slot(t.id, lambda tid: 0)


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_solicitudes_concurrentes_no_superan_el_limite():
    """10 altas simultáneas con 3 cupos libres: exactamente 3 se aceptan (bloqueo FOR UPDATE)."""
    t = make_tenant(max_vehicles=3)
    with connection.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS conc_slot (tenant_id uuid)")
    results = []
    barrier = threading.Barrier(10)

    def worker():
        from django.db import connections

        try:
            with context.system_context(tenant_id=t.id):
                barrier.wait()
                with transaction.atomic():
                    services.reserve_vehicle_slot(t.id, lambda tid: _count(tid))
                    with connection.cursor() as cur:
                        cur.execute("SELECT pg_sleep(0.05)")
                        cur.execute("INSERT INTO conc_slot VALUES (%s)", [str(t.id)])
                results.append("ok")
        except LicenseLimitReached:
            results.append("limite")
        finally:
            connections.close_all()

    def _count(tid):
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM conc_slot WHERE tenant_id = %s", [str(tid)])
            return cur.fetchone()[0]

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM conc_slot WHERE tenant_id = %s", [str(t.id)])
        inserted = cur.fetchone()[0]
        cur.execute("DROP TABLE conc_slot")
    assert results.count("ok") == 3
    assert results.count("limite") == 7
    assert inserted == 3


def test_cambio_de_suscripcion_exige_motivo_y_queda_auditado():
    staff, _ = make_staff()
    t = make_tenant(max_vehicles=10)
    with context.platform_context(user_id=staff.pk):
        sub = Subscription.objects.get(tenant=t)
        sub.max_vehicles = 15
        with pytest.raises(ValueError):
            services.save_subscription(sub, actor=staff, reason="  ")
        changes = services.save_subscription(sub, actor=staff, reason="Ampliación solicitada por el Dueño")
        assert [c.field for c in changes] == ["máximo de vehículos"]
        assert changes[0].old_value == "10" and changes[0].new_value == "15"
        assert SubscriptionChange.objects.filter(subscription=sub).count() == 1
        ev = AuditEvent.objects.filter(category="LICENSE", tenant=t).latest("at")
        assert ev.reason == "Ampliación solicitada por el Dueño"
        assert ev.changes["anterior"] == "10"


def test_suspender_y_reactivar_no_borra_nada():
    staff, _ = make_staff()
    t = make_tenant()
    with context.platform_context(user_id=staff.pk):
        sub = Subscription.objects.get(tenant=t)
        sub.status = SubscriptionStatus.SUSPENDED
        services.save_subscription(sub, actor=staff, reason="Mora")
        sub.refresh_from_db()
        assert sub.suspended_at is not None and sub.suspension_reason == "Mora"
        sub.status = SubscriptionStatus.ACTIVE
        services.save_subscription(sub, actor=staff, reason="Pago recibido")
        sub.refresh_from_db()
        assert sub.suspended_at is None
    with context.tenant_context(t.id):
        assert services.entitlements(t.id).subscription_status == SubscriptionStatus.ACTIVE
