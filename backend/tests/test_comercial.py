"""Modelo comercial (documento 06 §13, ADR-024). Datos ficticios."""

import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module

import pytest
from django.conf import settings
from django.db import DatabaseError, IntegrityError, connections, transaction
from django.test import Client
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.billing import services as billing
from apps.billing.models import (
    BillingPeriod,
    DiscountRule,
    DiscountTier,
    Metric,
    Payment,
    Promotion,
    PromotionAssignment,
    UsageQuota,
    UsageRecord,
)
from apps.core import context
from apps.core.errors import BusinessError, ModuleNotInPlan, QuotaExceeded, SubscriptionExpired
from apps.expenses.models import Advance
from apps.fleet.models import Driver
from apps.licensing import services as licensing
from apps.licensing.models import ModuleWithdrawal, Plan, PlanPrice, PriceSource, Subscription, SubscriptionChange
from apps.sync import services as sync
from apps.sync.models import SyncEvent

from .conftest import add_totp, api_as, current_code, make_member, make_staff, make_tenant, staff_client

pytestmark = pytest.mark.django_db
TODAY = date(2026, 12, 15)
ADMIN = f"/{settings.ADMIN_URL}"


@pytest.fixture
def platform(db):
    staff, _ = make_staff()
    with context.platform_context(user_id=staff.pk):
        yield staff


def subscription(tenant, *, anchor=None, **kw):
    """Suscripción con precio de lista y, si se indica, inicio de cobro."""
    with context.system_context():
        sub = Subscription.objects.select_related("plan").get(tenant=tenant)
        sub.unit_price_cop = licensing.list_price(sub.plan, date(2026, 12, 1))
        sub.billing_starts_at = anchor
        for k, v in kw.items():
            setattr(sub, k, v)
        sub.save()
    return sub


def volume_rule(active=True):
    rule = DiscountRule.objects.create(name="Volumen", kind="VOLUMEN", active=active, valid_from=date(2026, 1, 1))
    for lo, hi, pct in [(1, 9, 0), (10, 24, 5), (25, 49, 10), (50, 99, 15)]:
        DiscountTier.objects.create(rule=rule, min_vehicles=lo, max_vehicles=hi, percent=pct)
    return rule


def custom_rule(tenant, percent, **kw):
    return DiscountRule.objects.create(
        name="Autorizado", kind="PERSONALIZADO", tenant=tenant, percent=Decimal(percent), active=True, valid_from=date(2026, 1, 1), **kw
    )


# ------------------------------------------------------------------- catálogo


@pytest.mark.parametrize(
    ("code", "name", "price"),
    [("ESENCIAL", "Esencial", 15000), ("PROFESIONAL", "Profesional", 30000), ("INTELIGENTE", "Inteligente AI", 50000)],
)
def test_catalogo_oficial(code, name, price):
    make_tenant()  # garantiza el catálogo
    plan = Plan.objects.get(code=code)
    assert plan.name == name and licensing.list_price(plan, date(2026, 12, 1)) == price
    assert not hasattr(plan, "min_monthly_cop")  # no se cobra por empresa


def test_siembra_idempotente_respeta_precios_cambiados(platform):
    make_tenant()
    plan = Plan.objects.get(code="ESENCIAL")
    licensing.add_price_version(
        plan=plan, price_cop=16000, valid_from=timezone.localdate() + timedelta(days=40), reason="Ajuste", actor=platform
    )
    from django.apps import apps

    import_module("apps.licensing.migrations.0004_catalogo_comercial").seed_catalog(apps)
    assert PlanPrice.objects.filter(plan=plan).count() == 2


def test_version_de_precio_no_se_edita_ni_se_solapa(platform):
    make_tenant()
    plan = Plan.objects.get(code="ESENCIAL")
    first = PlanPrice.objects.get(plan=plan)
    start = timezone.localdate() + timedelta(days=30)
    with pytest.raises(ValueError, match="motivo"):
        licensing.add_price_version(plan=plan, price_cop=18000, valid_from=start, reason=" ", actor=platform)
    with pytest.raises(ValueError, match="futura"):
        licensing.add_price_version(plan=plan, price_cop=18000, valid_from=date(2020, 1, 1), reason="x", actor=platform)
    licensing.add_price_version(plan=plan, price_cop=18000, valid_from=start, reason="Ajuste anual", actor=platform)
    first.refresh_from_db()
    assert first.price_per_vehicle_cop == 15000 and first.valid_to == start - timedelta(days=1)
    assert licensing.list_price(plan, start - timedelta(days=1)) == 15000 and licensing.list_price(plan, start) == 18000
    with pytest.raises(IntegrityError), transaction.atomic():
        PlanPrice.objects.filter(pk=first.pk).update(price_per_vehicle_cop=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        PlanPrice.objects.create(plan=plan, price_per_vehicle_cop=9, valid_from=start + timedelta(days=5), reason="solape")
    assert AuditEvent.objects.filter(category="BILLING", action="Nueva versión de precio").exists()


def test_precio_pactado_no_cambia_con_la_lista(platform):
    t = make_tenant(plan="PROFESIONAL")
    sub = Subscription.objects.get(tenant=t)
    licensing.save_subscription(sub, actor=platform, reason="Fija precio")
    assert sub.unit_price_cop == 30000
    licensing.add_price_version(
        plan=sub.plan, price_cop=35000, valid_from=timezone.localdate() + timedelta(days=1), reason="Sube", actor=platform
    )
    sub.max_vehicles = 30
    sub.unit_price_cop = 1  # un precio de lista no se escribe a mano
    licensing.save_subscription(sub, actor=platform, reason="Más cupos")
    sub.refresh_from_db()
    assert sub.unit_price_cop == 30000
    sub.price_source, sub.unit_price_cop = PriceSource.SPECIAL, 27000
    licensing.save_subscription(sub, actor=platform, reason="Precio especial autorizado")
    sub.refresh_from_db()
    assert sub.unit_price_cop == 27000
    assert SubscriptionChange.objects.filter(subscription=sub, field="precio por vehículo", new_value="27000").exists()


# ----------------------------------------------------------------- descuentos


def test_ejemplo_del_documento_20_por_30000_menos_5_por_ciento(platform):
    t = make_tenant(max_vehicles=20)
    sub = subscription(t)
    custom_rule(t, "5")
    q = billing.quote(sub, TODAY)
    assert (q.gross_cop, q.discount_cop, q.net_cop) == (600_000, 30_000, 570_000)


def test_descuento_marginal_agregar_un_vehiculo_nunca_baja_el_total(platform):
    volume_rule()
    sub = subscription(make_tenant())
    last = 0
    for n in range(1, 151):
        sub.max_vehicles = n
        net = billing.quote(sub, TODAY).net_cop
        assert net > last, n
        last = net
    expected = {
        9: 270_000,
        10: 298_500,  # solo el décimo recibe 5 %
        24: 697_500,
        25: 724_500,
        49: 1_372_500,
        50: 1_398_000,
        99: 2_647_500,
        100: 2_677_500,  # desde 100 se negocia: el vehículo 100 va sin descuento automático
    }
    for n, net in expected.items():
        sub.max_vehicles = n
        assert billing.quote(sub, TODAY).net_cop == net, n


def test_descuento_inactivo_no_se_aplica_y_activarlo_exige_motivo(platform):
    rule = volume_rule(active=False)
    sub = subscription(make_tenant(max_vehicles=20))
    assert billing.quote(sub, TODAY).discount_cop == 0
    assert billing.impact(rule) == {"companies": 1, "mrr_delta": 16_500}
    with pytest.raises(BusinessError):
        billing.set_active(rule, True, actor=platform, reason="")
    billing.set_active(rule, True, actor=platform, reason="Aprobado por NautilusTech")
    assert billing.quote(sub, TODAY).discount_cop == 16_500
    assert AuditEvent.objects.filter(category="BILLING", reason="Aprobado por NautilusTech").exists()


def test_los_descuentos_sembrados_estan_inactivos(platform):
    from django.apps import apps

    import_module("apps.billing.migrations.0002_descuentos").seed_discounts(apps)
    rule = DiscountRule.objects.get(name__startswith="Volumen por tramos")
    assert rule.active is False and rule.tiers.count() == 4


def test_tramos_solapados_se_rechazan(platform):
    rule = volume_rule()
    with pytest.raises(IntegrityError), transaction.atomic():
        DiscountTier.objects.create(rule=rule, min_vehicles=20, max_vehicles=30, percent=5)


def test_un_solo_beneficio_promocion_antes_que_personalizado_antes_que_volumen(platform):
    volume_rule()
    t = make_tenant(max_vehicles=20)
    sub = subscription(t)
    assert billing.quote(sub, TODAY).benefit_label == "Volumen"
    custom_rule(t, "8")
    assert billing.quote(sub, TODAY).discount_cop == 48_000  # no se acumula con volumen
    promo = Promotion.objects.create(code="GRATIS1", description="Un mes", kind="MESES_GRATIS")
    PromotionAssignment.objects.create(
        tenant=t, subscription=sub, promotion=promo, starts_on=TODAY, ends_on=TODAY + timedelta(days=30), reason="Lanzamiento"
    )
    assert billing.quote(sub, TODAY).discount_cop == 48_000  # promoción inactiva: no aplica
    billing.set_active(promo, True, actor=platform, reason="ok")
    assert billing.quote(sub, TODAY).net_cop == 0
    assert billing.quote(sub, TODAY + timedelta(days=31)).discount_cop == 48_000  # terminó la promoción


def test_redondeo_al_peso_mitad_hacia_arriba(platform):
    t = make_tenant(max_vehicles=1)
    sub = subscription(t, unit_price_cop=10_001, price_source="ESPECIAL")
    custom_rule(t, "50")
    assert billing.quote(sub, TODAY).discount_cop == 5_001  # 5.000,5 → 5.001


# ------------------------------------------------------------ periodos y pagos


def test_periodos_mensuales_sin_doble_cobro_y_fin_de_mes(platform):
    sub = subscription(make_tenant(max_vehicles=10), anchor=date(2027, 1, 31))
    made = billing.issue_periods(sub, date(2027, 4, 1))
    assert [(p.period_start, p.period_end) for p in made] == [
        (date(2027, 1, 31), date(2027, 2, 27)),
        (date(2027, 2, 28), date(2027, 3, 30)),
        (date(2027, 3, 31), date(2027, 4, 29)),
    ]
    assert billing.issue_periods(sub, date(2027, 4, 1)) == []
    assert made[0].net_cop == 300_000


def test_periodo_emitido_es_inmutable_y_el_cambio_aplica_al_siguiente(platform):
    sub = subscription(make_tenant(max_vehicles=10), anchor=date(2026, 12, 1))
    p1 = billing.issue_periods(sub, date(2026, 12, 2))[0]
    sub.refresh_from_db()
    sub.max_vehicles = 20
    licensing.save_subscription(sub, actor=platform, reason="Más cupos")
    p2 = billing.issue_periods(sub, date(2027, 1, 2))[0]
    p1.refresh_from_db()
    assert (p1.vehicles_billed, p2.vehicles_billed) == (10, 20)
    with pytest.raises(IntegrityError), transaction.atomic():
        BillingPeriod.objects.filter(pk=p1.pk).update(net_cop=1, gross_cop=1)
    p1_pk = p1.pk
    BillingPeriod.objects.filter(pk=p1_pk)._raw_delete("default")  # la RLS no deja borrar
    assert BillingPeriod.objects.filter(pk=p1_pk).exists()


def test_prueba_no_se_cobra(platform):
    sub = subscription(make_tenant(status="PRUEBA"), anchor=date(2026, 12, 1))
    assert billing.issue_periods(sub, TODAY) == []


def pay(period, amount, ref="REF-1", actor=None, today=None):
    return billing.register_payment(
        period=period, amount_cop=amount, paid_at=date(2026, 12, 3), method="TRANSFERENCIA", reference=ref, actor=actor, today=today
    )


def test_pago_idempotente_parcial_y_anulable_con_motivo(platform):
    sub = subscription(make_tenant(max_vehicles=10), anchor=date(2026, 12, 1))
    p = billing.issue_periods(sub, date(2026, 12, 2))[0]
    a = pay(p, 100_000, actor=platform)
    assert pay(p, 100_000, actor=platform).pk == a.pk and Payment.objects.count() == 1
    with pytest.raises(BusinessError) as exc:
        pay(p, 50_000, actor=platform)
    assert exc.value.code == "reference_reused"
    p.refresh_from_db()
    assert p.status == "PARCIAL" and billing.balance(p) == 200_000
    with pytest.raises(BusinessError):
        pay(p, 200_001, "REF-2")
    with pytest.raises(BusinessError):
        pay(p, 0, "REF-2")
    with pytest.raises(BusinessError):
        pay(p, 10, "  ")
    pay(p, 200_000, "REF-2")
    p.refresh_from_db()
    assert p.status == "PAGADO"
    with pytest.raises(BusinessError):
        billing.void_payment(a, reason="", actor=platform)
    billing.void_payment(a, reason="Consignación devuelta", actor=platform)
    p.refresh_from_db()
    assert p.status == "PARCIAL" and Payment.objects.count() == 2
    with pytest.raises(DatabaseError), transaction.atomic():
        Payment.objects.filter(pk=a.pk).update(amount_cop=5)
    with pytest.raises(BusinessError) as exc:
        billing.void_period(p, reason="error", actor=platform)
    assert exc.value.code == "has_payments"


def test_periodo_anulado_no_se_vuelve_a_emitir_solo_si_hay_posteriores(platform):
    sub = subscription(make_tenant(max_vehicles=10), anchor=date(2026, 11, 30))
    p1, p2 = billing.issue_periods(sub, date(2026, 12, 31))
    billing.void_period(p1, reason="Mes de cortesía", actor=platform)
    assert billing.issue_periods(sub, date(2026, 12, 31)) == []
    assert billing.balance(BillingPeriod.objects.get(pk=p1.pk)) == 0 and billing.balance(p2) == 300_000


# ------------------------------------------------------------------- estados


def status_of(sub):
    sub.refresh_from_db()
    return sub.status


def test_mora_gracia_y_recuperacion_con_reloj_simulado(platform):
    t = make_tenant(max_vehicles=10)
    sub = subscription(t, anchor=date(2026, 12, 1))  # vence el 6, gracia de 10 días hasta el 16
    expected = {date(2026, 12, 6): "ACTIVA", date(2026, 12, 7): "PENDIENTE_PAGO", date(2026, 12, 16): "PENDIENTE_PAGO"}
    for day, st in expected.items():
        billing.run_daily(day)
        assert status_of(sub) == st, day
        assert licensing.effective_status(sub) == st
    billing.run_daily(date(2026, 12, 17))
    assert status_of(sub) == "VENCIDA"
    assert billing.run_daily(date(2026, 12, 17))["changed"] == 0  # repetible
    with pytest.raises(SubscriptionExpired):
        licensing.assert_operative(t.id)
    p = BillingPeriod.objects.get(subscription=sub)
    pay(p, 100_000, "A", today=date(2026, 12, 18))
    assert status_of(sub) == "VENCIDA"  # parcial no reactiva
    pay(p, 200_000, "B", today=date(2026, 12, 18))
    assert status_of(sub) == "ACTIVA"
    assert SubscriptionChange.objects.filter(subscription=sub, field="estado").count() == 3
    assert AuditEvent.objects.filter(tenant=t, actor_type="SISTEMA", category="SUBSCRIPTION").count() >= 2


def test_gracia_configurable_por_empresa(platform):
    sub = subscription(make_tenant(), anchor=date(2026, 12, 1), grace_days=0)
    billing.run_daily(date(2026, 12, 7))
    assert status_of(sub) == "VENCIDA"


def test_prueba_termina_en_vencida_y_pagar_no_levanta_suspension(platform):
    trial = subscription(make_tenant(status="PRUEBA"), trial_ends_at=date(2026, 12, 10))
    billing.run_daily(date(2026, 12, 10))
    assert status_of(trial) == "PRUEBA"
    billing.run_daily(date(2026, 12, 11))
    assert status_of(trial) == "VENCIDA"

    sub = subscription(make_tenant(max_vehicles=10), anchor=date(2026, 12, 1))
    p = billing.issue_periods(sub, date(2026, 12, 2))[0]
    sub.refresh_from_db()
    sub.status = "SUSPENDIDA"
    licensing.save_subscription(sub, actor=platform, reason="Decisión administrativa")
    pay(p, p.net_cop)
    billing.run_daily(date(2026, 12, 20))
    assert status_of(sub) == "SUSPENDIDA"


def test_conversion_de_prueba_fija_precio_e_inicio_de_cobro(platform):
    t = make_tenant(status="PRUEBA")
    sub = Subscription.objects.get(tenant=t)
    sub.status = "ACTIVA"
    licensing.save_subscription(sub, actor=platform, reason="Contrató")
    assert sub.unit_price_cop == 30000 and sub.billing_starts_at == timezone.localdate()


def test_un_error_en_una_empresa_no_detiene_a_las_demas(platform, monkeypatch):
    bad, good = subscription(make_tenant()), subscription(make_tenant(), anchor=date(2026, 12, 1))
    real = billing.issue_periods
    monkeypatch.setattr(billing, "issue_periods", lambda s, d=None: 1 / 0 if s.pk == bad.pk else real(s, d))
    out = billing.run_daily(date(2026, 12, 7))
    assert out["failed"] == 1 and status_of(good) == "PENDIENTE_PAGO"


@pytest.mark.parametrize(
    ("status", "kw", "ok"),
    [
        ("ACTIVA", {}, True),
        ("PENDIENTE_PAGO", {}, True),
        ("PRUEBA", {"trial_ends_at": date(2099, 1, 1)}, True),
        ("PRUEBA", {"trial_ends_at": date(2020, 1, 1)}, False),
        ("VENCIDA", {}, False),
        ("SUSPENDIDA", {}, False),
    ],
)
def test_alta_de_vehiculo_por_estado_en_servicio_y_en_trigger(status, kw, ok):
    from apps.fleet import services as fleet
    from apps.fleet.models import Vehicle

    t = make_tenant(status=status)
    subscription(t, **kw)
    owner = make_member(t, roles=("OWNER",))

    def create_by_service():
        fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="AAA111", type="VAN", capacity=5, odometer_km=0)

    def create_skipping_service():
        Vehicle.objects.create(tenant_id=t.id, plate="BBB222", type="VAN", capacity=5, odometer_km=0)

    with context.tenant_context(t.id, user_id=owner.pk):
        for fn in (create_by_service, create_skipping_service):
            if ok:
                fn()
            else:
                with pytest.raises((BusinessError, IntegrityError)), transaction.atomic():
                    fn()


# ------------------------------------------------------------- módulos por plan


MATRIZ = {
    "ESENCIAL": {"CORE", "INSPECTIONS", "DOCUMENTS", "MAINTENANCE", "REPORTS"},
    "PROFESIONAL": {"SETTLEMENTS", "REPORTS_ADVANCED", "GPS", "GEOFENCES", "PASSENGER_LINK"},
    "INTELIGENTE": {"VOICE", "OCR", "ASSISTANT", "ANOMALIES", "SMART_REPORTS"},
}


@pytest.mark.parametrize("plan", list(MATRIZ))
def test_matriz_de_funcionalidades_exacta(plan):
    t = make_tenant(plan=plan)
    order = list(MATRIZ)
    expected = set().union(*(MATRIZ[p] for p in order[: order.index(plan) + 1]))
    with context.tenant_context(t.id):
        assert set(licensing.entitlements(t.id).modules) == expected


def test_modulo_no_incluido_dice_que_plan_lo_habilita():
    t = make_tenant(plan="ESENCIAL")
    with context.tenant_context(t.id), pytest.raises(ModuleNotInPlan) as exc:
        licensing.assert_module(t.id, "SETTLEMENTS")
    assert exc.value.extra["available_in"] == ["PROFESIONAL", "INTELIGENTE"]


def panel_client(user, tenant):
    device = add_totp(user)
    c = Client()
    from .conftest import PASSWORD

    c.post("/app/ingresar/", {"email": user.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(device)})
    s = c.session
    s["ff_tenant_id"] = str(tenant.id)
    s.save()
    return c


def test_panel_esencial_bloquea_anticipos_y_explica_el_plan():
    t = make_tenant(plan="ESENCIAL")
    c = panel_client(make_member(t, roles=("OWNER",)), t)
    for url in ("/app/anticipos/", "/app/liquidaciones/"):
        r = c.get(url)
        assert r.status_code == 403 and "Profesional" in r.content.decode()
        assert c.post(url, {}).status_code == 403
    html = c.get("/app/gastos/").content.decode()
    assert "Disponible en Profesional" in html  # candado en el menú


def test_bajar_de_plan_conserva_anticipos_en_solo_lectura(platform):
    t = make_tenant(plan="PROFESIONAL")
    owner = make_member(t, roles=("OWNER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        driver = Driver.objects.create(full_name="Conductor Ficticio")
        Advance.objects.create(driver=driver, amount_cop=100000, delivered_at=timezone.now(), created_by=owner)
    sub = Subscription.objects.get(tenant=t)
    sub.plan = Plan.objects.get(code="ESENCIAL")
    licensing.save_subscription(sub, actor=platform, reason="Baja de plan")
    assert ModuleWithdrawal.objects.filter(tenant=t, module_id="SETTLEMENTS").exists()
    c = panel_client(owner, t)
    r = c.get("/app/anticipos/")
    assert r.status_code == 200 and "Solo lectura" in r.content.decode()
    assert c.post("/app/anticipos/", {"driver": str(driver.pk), "amount_cop": 5000}).status_code == 403
    assert c.get("/app/liquidaciones/").status_code == 403  # sin datos previos no hay nada que leer
    with context.tenant_context(t.id):
        assert Advance.objects.count() == 1


def inspection_event(occurred_at):
    return {
        "event_id": str(uuid.uuid4()),
        "entity": "inspection",
        "entity_id": str(uuid.uuid4()),
        "operation": "create",
        "occurred_at": occurred_at.isoformat(),
        "payload": {},
    }


def test_evento_offline_de_modulo_retirado_se_retiene_o_se_evalua_segun_su_fecha(platform):
    t = make_tenant()
    user = make_member(t, roles=("DRIVER",))
    plan = Subscription.objects.get(tenant=t).plan
    before = set(plan.modules.values_list("code", flat=True))
    licensing.set_plan_modules(plan, before - {"INSPECTIONS"}, actor=platform)
    now = timezone.now()
    with context.tenant_context(t.id, user_id=user.pk):
        ctx = sync.SyncContext(tenant_id=str(t.id), user=user, roles={"DRIVER"})
        old, new = sync.push(ctx, [inspection_event(now - timedelta(hours=2)), inspection_event(now + timedelta(minutes=1))])
    assert old["code"] != "module_not_in_plan"  # anterior al retiro: pasa a las validaciones normales
    assert new["status"] == "held" and new["code"] == "module_not_in_plan"
    # La hora la pone el teléfono: pasada la ventana offline, una fecha antigua ya no basta.
    w = ModuleWithdrawal.objects.get(tenant=t)
    late = licensing.withdrawn_module_decision(t.id, "INSPECTIONS", w.at - timedelta(days=1), w.at + timedelta(hours=73))
    assert late == "hold"
    # Sigue retenido mientras falte el módulo y se evalúa cuando vuelve.
    with context.system_context(tenant_id=t.id):
        assert sync.apply_held_events(t.id)["still_held"] == 1
    with context.platform_context(user_id=platform.pk):
        licensing.set_plan_modules(plan, before, actor=platform)
    with context.system_context(tenant_id=t.id):
        sync.apply_held_events(t.id)
        assert not SyncEvent.objects.filter(tenant=t, result="held").exists()


def test_evento_de_modulo_que_nunca_tuvo_se_rechaza(platform):
    plan = None
    t0 = make_tenant()
    plan = Subscription.objects.get(tenant=t0).plan
    licensing.set_plan_modules(plan, set(plan.modules.values_list("code", flat=True)) - {"INSPECTIONS"}, actor=platform)
    t = make_tenant()  # contrata cuando el plan ya no lo incluye
    user = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=user.pk):
        ctx = sync.SyncContext(tenant_id=str(t.id), user=user, roles={"DRIVER"})
        assert sync.push(ctx, [inspection_event(timezone.now())])[0]["status"] == "rejected"


def test_vencida_retiene_la_sincronizacion_y_no_aplica_hasta_reactivar():
    t = make_tenant(status="VENCIDA")
    user = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=user.pk):
        ctx = sync.SyncContext(tenant_id=str(t.id), user=user, roles={"DRIVER"})
        ev = {**inspection_event(timezone.now()), "entity": "incident"}
        r = sync.push(ctx, [ev])[0]
    assert r["status"] == "held" and r["code"] == "subscription_expired"
    with context.system_context(tenant_id=t.id):
        assert sync.apply_held_events(t.id)["applied"] == 0
        assert SyncEvent.objects.get(tenant=t).result == "held"


# --------------------------------------------------------------------- cuotas


def test_cuota_bloquea_y_es_idempotente(platform):
    t = make_tenant(plan="INTELIGENTE", max_vehicles=2)
    UsageQuota.objects.create(plan=Plan.objects.get(code="INTELIGENTE"), metric=Metric.OCR, limit_per_vehicle=5)
    with context.tenant_context(t.id):
        first = billing.consume_quota(t.id, Metric.OCR, 8, "job-1", estimated_cost_cop=1200)
        assert billing.consume_quota(t.id, Metric.OCR, 8, "job-1").pk == first.pk
        with pytest.raises(QuotaExceeded) as exc:
            billing.consume_quota(t.id, Metric.OCR, 3, "job-2")
        assert exc.value.extra["limit"] == 10 and exc.value.extra["used"] == 8
        billing.consume_quota(t.id, Metric.OCR, 2, "job-3")
        assert licensing.entitlements(t.id).quotas[Metric.OCR]["used"] == 10
        billing.consume_quota(t.id, Metric.VOICE, 500, "job-v")  # sin cuota definida no hay límite
    assert UsageRecord.objects.filter(pk=first.pk).update(quantity=1) == 0  # solo inserción


def test_cuota_solo_avisar_no_bloquea_y_vencida_no_consume(platform):
    t = make_tenant(plan="INTELIGENTE", max_vehicles=1)
    UsageQuota.objects.create(plan=Plan.objects.get(code="INTELIGENTE"), metric=Metric.OCR, limit_per_vehicle=1, on_exceed="AVISAR")
    billing.consume_quota(t.id, Metric.OCR, 9, "a")
    subscription(t, status="VENCIDA")
    with pytest.raises(SubscriptionExpired):
        billing.consume_quota(t.id, Metric.OCR, 1, "b")


def _in_threads(tenant_id, n, fn):
    out, barrier = [], threading.Barrier(n)

    def worker(i):
        try:
            with context.system_context():
                barrier.wait()
                fn(i)
                out.append("ok")
        except BusinessError as e:
            out.append(e.code)
        finally:
            connections.close_all()

    ths = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    [x.start() for x in ths]
    [x.join() for x in ths]
    return out


@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_concurrencia_cuota_pagos_y_periodos():
    t = make_tenant(plan="INTELIGENTE", max_vehicles=1)
    sub = subscription(t, anchor=date(2026, 12, 1))
    with context.system_context():
        UsageQuota.objects.create(plan=Plan.objects.get(code="INTELIGENTE"), metric=Metric.OCR, limit_per_vehicle=3)
    out = _in_threads(t.id, 8, lambda i: billing.consume_quota(t.id, Metric.OCR, 1, f"c-{i}"))
    assert out.count("ok") == 3 and out.count("quota_exceeded") == 5
    _in_threads(t.id, 5, lambda i: billing.issue_periods(sub, date(2026, 12, 2)))
    with context.system_context():
        p = BillingPeriod.objects.get(subscription=sub)  # exactamente uno
    _in_threads(t.id, 6, lambda i: pay(p, 50_000, "MISMA"))
    out = _in_threads(t.id, 4, lambda i: pay(p, 1, f"EXTRA-{i}"))
    with context.system_context():
        assert Payment.objects.filter(period=p).count() == 1 and billing.balance(p) == 0
    assert out.count("ok") == 0


# ------------------------------------------------- aislamiento, permisos y consola


def test_empresa_no_ve_ni_modifica_cobros_de_otra_ni_reglas_comerciales(platform):
    a, b = make_tenant(max_vehicles=3), make_tenant(max_vehicles=4)
    for t in (a, b):
        billing.issue_periods(subscription(t, anchor=date(2026, 12, 1)), date(2026, 12, 2))
    volume_rule()
    with context.tenant_context(a.id):
        assert {p.tenant_id for p in BillingPeriod.objects.all()} == {a.id}
        assert DiscountRule.objects.count() == 0 and Promotion.objects.count() == 0
        assert BillingPeriod.objects.update(status="PAGADO") == 0
        with pytest.raises(DatabaseError), transaction.atomic():
            Payment.objects.create(tenant=a, period=BillingPeriod.objects.get(), amount_cop=1, method="OTRO", reference="x")
        assert billing.quote(Subscription.objects.get(tenant=a)).net_cop == 90_000  # ve el resultado, no las reglas


@pytest.mark.parametrize(
    ("role", "sub_code", "periods_code"),
    [
        ("OWNER", 200, 200),
        ("FINANCE", 200, 200),
        ("AUDITOR", 200, 200),
        ("ADMIN", 200, 403),
        ("DISPATCHER", 403, 403),
        ("DRIVER", 403, 403),
    ],
)
def test_api_suscripcion_y_estado_de_cuenta_por_rol(role, sub_code, periods_code):
    t = make_tenant(max_vehicles=20)
    sub = subscription(t, anchor=date(2026, 12, 1))
    with context.system_context():
        billing.issue_periods(sub, date(2026, 12, 2))
    c = api_as(make_member(t, roles=(role,)), t)
    r = c.get("/api/v1/tenant/subscription")
    assert r.status_code == sub_code
    if sub_code == 200:
        assert r.data["monthly_estimate"]["net_cop"] == 600_000 and r.data["fetched_at"]
    p = c.get("/api/v1/tenant/billing-periods")
    assert p.status_code == periods_code
    if periods_code == 200:
        assert p.data[0]["balance_cop"] == 600_000
    assert c.post("/api/v1/tenant/billing-periods", {}).status_code in (403, 405)


def test_panel_suscripcion_muestra_valor_y_aviso_de_pago_pendiente():
    t = make_tenant(max_vehicles=20)
    subscription(t, status="PENDIENTE_PAGO", anchor=date(2026, 12, 1))
    html = panel_client(make_member(t, roles=("OWNER",)), t).get("/app/suscripcion/").content.decode()
    assert "$600.000" in html and "Pago pendiente" in html and "No es factura electrónica" in html


COMERCIAL = ["billing/billingperiod/", "billing/payment/", "billing/discountrule/", "billing/promotion/", "billing/promotionassignment/"]


def test_soporte_no_ve_montos_en_la_consola():
    t = make_tenant(max_vehicles=20)
    sub = subscription(t)
    staff, device = make_staff(superuser=False)
    c = staff_client(staff, device)
    for url in COMERCIAL:
        assert c.get(ADMIN + url).status_code == 403, url
    for url in ("licensing/subscription/", f"licensing/subscription/{sub.pk}/change/", ""):
        html = c.get(ADMIN + url).content.decode()
        assert "600.000" not in html and "30.000" not in html and "MRR" not in html, url
    assert c.post(ADMIN + "billing/discountrule/activar/", {"ids": "", "active": "1", "reason": "x"}).status_code == 302
    assert c.get(ADMIN + "licensing/planprice/add/").status_code == 403


def test_usuario_de_empresa_no_entra_a_la_administracion_comercial(tenant_a):
    c = panel_client(make_member(tenant_a, roles=("OWNER",)), tenant_a)
    for url in COMERCIAL:
        assert c.get(ADMIN + url).status_code == 302  # al login de personal


def test_consola_comercial_de_punta_a_punta():
    t = make_tenant(max_vehicles=20)
    sub = subscription(t, anchor=date(2026, 12, 1))
    with context.system_context():
        period = billing.issue_periods(sub, date(2026, 12, 2))[0]
        rule = volume_rule(active=False)
    staff, device = make_staff()
    c = staff_client(staff, device)
    for url in [*COMERCIAL, "billing/usagequota/", "billing/usagerecord/", "licensing/planprice/", "licensing/plan/", ""]:
        assert c.get(ADMIN + url).status_code == 200, url
    home = c.get(ADMIN).content.decode()
    assert "Ingreso mensual (MRR)" in home and "$600.000" in home
    # Descuento: la confirmación muestra el impacto y sin motivo no se activa
    r = c.post(ADMIN + "billing/discountrule/", {"action": "activate", "_selected_action": [rule.pk]})
    assert "1 empresa(s)" in r.content.decode() and "16.500" in r.content.decode()
    for reason, active in (("", False), ("Aprobado", True)):
        c.post(ADMIN + "billing/discountrule/activar/", {"ids": str(rule.pk), "active": "1", "reason": reason})
        with context.system_context():
            assert DiscountRule.objects.get(pk=rule.pk).active is active
    # Pago
    data = {"period": period.pk, "amount_cop": 600001, "paid_at": "2026-12-03", "method": "TRANSFERENCIA", "reference": "R1", "note": ""}
    assert c.post(ADMIN + "billing/payment/add/", data).status_code == 200  # supera el saldo
    assert c.post(ADMIN + "billing/payment/add/", {**data, "amount_cop": 600000}).status_code == 302
    with context.system_context():
        pay_ = Payment.objects.get(period=period)
    c.post(ADMIN + "billing/payment/anular/", {"ids": str(pay_.pk), "reason": "Error de registro"})
    with context.system_context():
        assert Payment.objects.get(pk=pay_.pk).voided_at and BillingPeriod.objects.get(pk=period.pk).status == "EMITIDO"
    # Versión de precio
    plan = Plan.objects.get(code="PROFESIONAL")
    start = timezone.localdate() + timedelta(days=60)
    form = {"plan": plan.pk, "price_per_vehicle_cop": 32000, "valid_from": start.isoformat(), "reason": "Ajuste"}
    assert c.post(ADMIN + "licensing/planprice/add/", {**form, "valid_from": "2020-01-01"}).status_code == 200
    assert c.post(ADMIN + "licensing/planprice/add/", form).status_code == 302
    assert c.post(ADMIN + "licensing/planprice/add/", form).status_code == 200  # no se solapa
    assert licensing.list_price(plan, start) == 32000
    for url in (f"billing/payment/{pay_.pk}/delete/", f"billing/billingperiod/{period.pk}/delete/"):
        assert c.get(ADMIN + url).status_code == 403


def test_reactivar_vuelve_al_estado_anterior():
    t = make_tenant(status="PRUEBA")
    subscription(t, trial_ends_at=date(2099, 1, 1))
    staff, device = make_staff()
    c = staff_client(staff, device)
    with context.system_context():
        pk = Subscription.objects.get(tenant=t).pk
    for target, expected in (("SUSPENDIDA", "SUSPENDIDA"), ("ACTIVA", "PRUEBA")):
        c.post(ADMIN + "licensing/subscription/cambiar-estado/", {"ids": str(pk), "target": target, "reason": "x"})
        with context.system_context():
            assert Subscription.objects.get(pk=pk).status == expected


def test_mrr_excluye_pruebas_y_no_confunde_pagos(platform):
    subscription(make_tenant(max_vehicles=10))
    subscription(make_tenant(max_vehicles=5, status="PENDIENTE_PAGO"))
    subscription(make_tenant(max_vehicles=50, status="PRUEBA"))
    subscription(make_tenant(max_vehicles=50, status="VENCIDA"))
    k = billing.commercial_kpis()
    assert k["mrr"] == 450_000 and k["arr"] == 5_400_000 and k["trial"] == 1 and k["past_due"] == 1 and k["received"] == 0
