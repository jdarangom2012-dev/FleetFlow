"""Valor mensual, periodos, pagos, estados por mora, cuotas e indicadores comerciales (ADR-024)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import context
from apps.core.errors import BusinessError, QuotaExceeded
from apps.licensing import services as licensing
from apps.licensing.models import OPERATIVE_STATUSES, Subscription, SubscriptionStatus

from .models import (
    BillingPeriod,
    DiscountKind,
    DiscountRule,
    OnExceed,
    Payment,
    PeriodStatus,
    Promotion,
    PromotionAssignment,
    PromotionKind,
    UsageQuota,
    UsageRecord,
)

BILLABLE_STATUSES = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
OPEN_PERIODS = (PeriodStatus.ISSUED, PeriodStatus.PARTIAL)


# ------------------------------------------------------------- valor mensual


@dataclass(frozen=True)
class Quote:
    vehicles: int
    unit_price_cop: int
    gross_cop: int
    discount_cop: int
    net_cop: int
    benefit_label: str = ""
    rule: DiscountRule | None = None
    promotion: Promotion | None = None


def to_pesos(value: Decimal) -> int:
    """Redondeo único al peso, mitad hacia arriba. Nunca float."""
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def volume_discount(vehicles: int, unit_price: int, tiers) -> int:
    """Descuento MARGINAL: cada vehículo recibe el porcentaje de su tramo, así agregar uno nunca baja el total."""
    total = Decimal(0)
    for t in tiers:
        top = vehicles if t.max_vehicles is None else min(vehicles, t.max_vehicles)
        in_tier = max(0, top - t.min_vehicles + 1)
        total += Decimal(in_tier) * Decimal(unit_price) * Decimal(t.percent) / Decimal(100)
    return to_pesos(total)


def _active_on(qs, day: date):
    return qs.filter(valid_from__lte=day).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=day))


def quote(sub: Subscription, on: date | None = None, *, extra_rules: tuple = ()) -> Quote:
    """Valor mensual antes de impuestos. A lo sumo UN beneficio: promoción > personalizado > volumen.

    Se calcula en alcance system: la empresa no lee las reglas comerciales, solo su resultado.
    """
    on = on or timezone.localdate()
    vehicles, price = sub.max_vehicles, sub.unit_price_cop or 0
    gross = vehicles * price
    with context.db_context(scope="system"):
        promo = (
            PromotionAssignment.objects.select_related("promotion")
            .filter(subscription=sub, starts_on__lte=on, ends_on__gte=on, promotion__active=True)
            .order_by("-starts_on", "-created_at")
            .first()
        )
        if promo is not None:
            p = promo.promotion
            if p.kind == PromotionKind.FREE:
                off = gross
            elif p.kind == PromotionKind.PERCENT:
                off = to_pesos(Decimal(gross) * p.value / Decimal(100))
            else:
                off = max(0, gross - vehicles * int(p.value))
            return Quote(vehicles, price, gross, off, gross - off, f"Promoción {p.code}", promotion=p)
        ids = [r.pk for r in extra_rules]
        rules = (
            _active_on(DiscountRule.objects.filter(Q(active=True) | Q(pk__in=ids)), on)
            .filter(Q(plan__isnull=True) | Q(plan_id=sub.plan_id))
            .prefetch_related("tiers")
            .order_by("-priority", "created_at")
        )
        custom = [r for r in rules if r.kind == DiscountKind.CUSTOM and r.tenant_id == sub.tenant_id]
        if custom:
            r = custom[0]
            off = to_pesos(Decimal(gross) * r.percent / Decimal(100))
            return Quote(vehicles, price, gross, off, gross - off, f"{r.name} ({r.percent.normalize():f} %)", rule=r)
        volume = [r for r in rules if r.kind == DiscountKind.VOLUME]
        if volume:
            off = volume_discount(vehicles, price, volume[0].tiers.all())
            if off:
                return Quote(vehicles, price, gross, off, gross - off, volume[0].name, rule=volume[0])
    return Quote(vehicles, price, gross, 0, gross)


# ------------------------------------------------------------------- periodos


def add_months(anchor: date, months: int) -> date:
    y, m = divmod(anchor.month - 1 + months, 12)
    year, month = anchor.year + y, m + 1
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


def issue_periods(sub: Subscription, today: date | None = None) -> list[BillingPeriod]:
    """Emite los periodos mensuales que falten hasta hoy. Idempotente: un periodo por suscripción y mes.

    Periodos desde el aniversario de inicio de cobro, así no hay prorrateo. Un cambio de cupo o de precio
    aplica al periodo siguiente: el ya emitido no cambia.
    """
    today = today or timezone.localdate()
    if sub.status not in BILLABLE_STATUSES or sub.billing_starts_at is None or sub.unit_price_cop is None:
        return []
    with transaction.atomic():
        sub = Subscription.objects.select_for_update().select_related("plan").get(pk=sub.pk)
        existing = set(
            BillingPeriod.objects.filter(subscription=sub).exclude(status=PeriodStatus.VOID).values_list("period_start", flat=True)
        )
        last = max(existing) if existing else None
        out, k = [], 0
        while (start := add_months(sub.billing_starts_at, k)) <= today:
            k += 1
            if start in existing or (last is not None and start < last):
                continue  # ya emitido, o hueco anulado a propósito
            q = quote(sub, start)
            p = BillingPeriod.objects.create(
                tenant_id=sub.tenant_id,
                subscription=sub,
                period_start=start,
                period_end=add_months(sub.billing_starts_at, k) - timedelta(days=1),
                plan_code=sub.plan.code,
                unit_price_cop=q.unit_price_cop,
                vehicles_billed=q.vehicles,
                gross_cop=q.gross_cop,
                discount_cop=q.discount_cop,
                net_cop=q.net_cop,
                benefit_label=q.benefit_label,
                discount_rule=q.rule,
                promotion=q.promotion,
                status=PeriodStatus.PAID if q.net_cop == 0 else PeriodStatus.ISSUED,
                due_date=start + timedelta(days=sub.plan.payment_due_days),
            )
            _audit("Periodo de cobro emitido", p, changes={"neto": p.net_cop, "vehículos": p.vehicles_billed, "desde": start.isoformat()})
            out.append(p)
        return out


def paid_amount(period: BillingPeriod) -> int:
    return period.payments.filter(voided_at__isnull=True).aggregate(t=Sum("amount_cop"))["t"] or 0


def balance(period: BillingPeriod) -> int:
    return 0 if period.status == PeriodStatus.VOID else period.net_cop - paid_amount(period)


def _refresh_period(period: BillingPeriod) -> None:
    paid = paid_amount(period)
    if paid >= period.net_cop:
        period.status = PeriodStatus.PAID
    else:
        period.status = PeriodStatus.PARTIAL if paid else PeriodStatus.ISSUED
    period.save(update_fields=["status"])


def _need_reason(reason: str) -> str:
    if not reason or not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo es obligatorio.")
    return reason.strip()


@transaction.atomic
def register_payment(*, period, amount_cop, paid_at, method, reference, actor, note="", request=None, today=None) -> Payment:
    """Registra un pago. La misma referencia en el mismo periodo devuelve el pago existente (no duplica)."""
    period = BillingPeriod.objects.select_for_update().get(pk=period.pk)
    reference = (reference or "").strip()
    if not reference:
        raise BusinessError(status_code=422, code="reference_required", title="La referencia del pago es obligatoria.")
    existing = Payment.objects.filter(period=period, reference=reference, voided_at__isnull=True).first()
    if existing is not None:
        if existing.amount_cop != amount_cop:
            raise BusinessError(status_code=409, code="reference_reused", title="Esa referencia ya se registró con otro monto.")
        return existing
    if period.status == PeriodStatus.VOID:
        raise BusinessError(status_code=409, code="period_void", title="El periodo está anulado.")
    if amount_cop <= 0 or amount_cop > balance(period):
        raise BusinessError(
            status_code=422, code="invalid_amount", title=f"El monto debe estar entre 1 y el saldo ({balance(period):,} COP)."
        )
    pay = Payment.objects.create(
        tenant_id=period.tenant_id,
        period=period,
        amount_cop=amount_cop,
        paid_at=paid_at,
        method=method,
        reference=reference,
        note=note,
        registered_by=actor,
    )
    _refresh_period(period)
    _audit(
        "Pago registrado", pay, actor, request, {"monto": amount_cop, "referencia": reference, "periodo": period.period_start.isoformat()}
    )
    _recover_if_paid(period.subscription, actor, request, today)
    return pay


@transaction.atomic
def void_payment(payment, *, reason, actor, request=None) -> Payment:
    reason = _need_reason(reason)
    period = BillingPeriod.objects.select_for_update().get(pk=payment.period_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.voided_at:
        raise BusinessError(status_code=409, code="already_void", title="El pago ya estaba anulado.")
    payment.voided_at, payment.void_reason = timezone.now(), reason[:300]
    payment.save(update_fields=["voided_at", "void_reason"])
    _refresh_period(period)
    _audit("Pago anulado", payment, actor, request, {"monto": payment.amount_cop}, reason)
    return payment


@transaction.atomic
def void_period(period, *, reason, actor, request=None) -> BillingPeriod:
    reason = _need_reason(reason)
    period = BillingPeriod.objects.select_for_update().get(pk=period.pk)
    if period.status == PeriodStatus.VOID:
        raise BusinessError(status_code=409, code="already_void", title="El periodo ya estaba anulado.")
    if paid_amount(period):
        raise BusinessError(status_code=409, code="has_payments", title="Anula primero los pagos de este periodo.")
    period.status, period.void_reason = PeriodStatus.VOID, reason[:300]
    period.save(update_fields=["status", "void_reason"])
    _audit("Periodo de cobro anulado", period, actor, request, {"neto": period.net_cop}, reason)
    _recover_if_paid(period.subscription, actor, request)
    return period


# ------------------------------------------------------- estados por prueba y mora


def _overdue(sub, today):
    return BillingPeriod.objects.filter(subscription=sub, status__in=OPEN_PERIODS, due_date__lt=today).order_by("due_date")


def grace_ends_at(sub, today: date | None = None) -> date | None:
    oldest = _overdue(sub, today or timezone.localdate()).first()
    return oldest.due_date + timedelta(days=sub.effective_grace_days) if oldest else None


def _recover_if_paid(sub, actor, request=None, today: date | None = None) -> None:
    """Sin mora, la empresa vuelve a ACTIVA. Nunca levanta una suspensión administrativa ni una vigencia terminada."""
    today = today or timezone.localdate()
    sub = Subscription.objects.select_related("plan").get(pk=sub.pk)
    if sub.status not in (SubscriptionStatus.PAST_DUE, SubscriptionStatus.EXPIRED) or _overdue(sub, today).exists():
        return
    if sub.status == SubscriptionStatus.EXPIRED and (sub.billing_starts_at is None or (sub.ends_at and sub.ends_at < today)):
        return
    sub.status = SubscriptionStatus.ACTIVE
    licensing.save_subscription(sub, actor=actor, reason="Pagos al día", request=request)


def refresh_status(sub: Subscription, today: date | None = None) -> str:
    """Transiciones automáticas de la tarea diaria. No toca SUSPENDIDA ni CANCELADA."""
    today = today or timezone.localdate()
    target, reason = sub.status, ""
    if sub.status in OPERATIVE_STATUSES and sub.ends_at and sub.ends_at < today:
        target, reason = SubscriptionStatus.EXPIRED, "Terminó la vigencia"
    elif sub.status == SubscriptionStatus.TRIAL and sub.trial_ends_at and sub.trial_ends_at < today:
        target, reason = SubscriptionStatus.EXPIRED, "Terminó la prueba sin conversión"
    elif sub.status in BILLABLE_STATUSES:
        end = grace_ends_at(sub, today)
        if end is None:
            target, reason = SubscriptionStatus.ACTIVE, "Pagos al día"
        elif end < today:
            target, reason = SubscriptionStatus.EXPIRED, "Se cumplió el periodo de gracia sin pago"
        else:
            target, reason = SubscriptionStatus.PAST_DUE, "Periodo vencido sin pago"
    if target != sub.status:
        sub.status = target
        licensing.save_subscription(sub, actor=None, reason=reason)
    return target


def run_daily(today: date | None = None) -> dict:
    """Emite periodos y actualiza estados de todas las empresas. Repetible sin efectos duplicados."""
    issued = changed = failed = 0
    for pk in Subscription.objects.exclude(status=SubscriptionStatus.CANCELLED).values_list("pk", flat=True):
        try:
            with transaction.atomic():
                sub = Subscription.objects.select_for_update(of=("self",)).select_related("plan").get(pk=pk)
                before = sub.status
                issued += len(issue_periods(sub, today))
                changed += refresh_status(sub, today) != before
        except Exception:  # una empresa con error no detiene a las demás
            import logging

            logging.getLogger(__name__).exception("Tarea diaria de cobro: falló la suscripción %s", pk)
            failed += 1
    return {"issued": issued, "changed": changed, "failed": failed}


# ------------------------------------------------------- descuentos y promociones


@transaction.atomic
def set_active(obj, active: bool, *, actor, reason, request=None):
    """Activa o desactiva un descuento o promoción. Aprobar es activar, con motivo y auditoría."""
    reason = _need_reason(reason)
    obj.active = active
    obj.approved_by = actor if active else None
    obj.save(update_fields=["active", "approved_by", "updated_at"])
    _audit(
        f"{obj._meta.verbose_name.capitalize()} {'activado' if active else 'desactivado'}",
        obj,
        actor,
        request,
        {"nombre": str(obj)},
        reason,
    )
    return obj


def impact(rule: DiscountRule) -> dict:
    """Cuántas empresas cambian y cuánto baja el ingreso mensual si se activa la regla."""
    companies = delta = 0
    for sub in Subscription.objects.filter(status__in=BILLABLE_STATUSES).select_related("plan"):
        diff = quote(sub).net_cop - quote(sub, extra_rules=(rule,)).net_cop
        companies += diff != 0
        delta += diff
    return {"companies": companies, "mrr_delta": delta}


# --------------------------------------------------------------------- cuotas


def month_start(now=None):
    now = timezone.localtime(now or timezone.now())
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month_start(now=None) -> date:
    return add_months(month_start(now).date(), 1)


def used_this_month(tenant_id, metric, now=None) -> int:
    qs = UsageRecord.objects.filter(tenant_id=tenant_id, metric=metric, at__gte=month_start(now))
    return qs.aggregate(t=Sum("quantity"))["t"] or 0


def quota_summary(sub) -> dict:
    return {
        q.metric: {
            "limit": q.limit_per_vehicle * sub.max_vehicles,
            "used": used_this_month(sub.tenant_id, q.metric),
            "resets_at": next_month_start().isoformat(),
        }
        for q in UsageQuota.objects.filter(plan_id=sub.plan_id)
    }


@transaction.atomic
def consume_quota(tenant_id, metric, quantity: int, ref: str, *, provider="", estimated_cost_cop=0) -> UsageRecord:
    """Registra consumo externo. Idempotente por `ref`; serializa por empresa para no superar la cuota en paralelo.

    Bloquea solo la función externa: la captura manual nunca pasa por aquí.
    """
    if quantity <= 0:
        raise ValueError("La cantidad debe ser positiva.")
    with context.db_context(scope="system"):
        sub = (
            Subscription.objects.select_for_update(of=("self",))
            .select_related("plan")
            .filter(tenant_id=tenant_id)
            .exclude(status=SubscriptionStatus.CANCELLED)
            .first()
        )
        existing = UsageRecord.objects.filter(tenant_id=tenant_id, metric=metric, ref=ref).first()
        if existing is not None:
            return existing
        if sub is None or licensing.effective_status(sub) not in OPERATIVE_STATUSES:
            raise licensing.not_operative_error(sub)
        q = UsageQuota.objects.filter(plan_id=sub.plan_id, metric=metric).first()
        if q is not None and q.on_exceed == OnExceed.BLOCK:
            limit, used = q.limit_per_vehicle * sub.max_vehicles, used_this_month(tenant_id, metric)
            if used + quantity > limit:
                raise QuotaExceeded(metric=metric, limit=limit, used=used, resets_at=next_month_start().isoformat())
        try:
            with transaction.atomic():
                return UsageRecord.objects.create(
                    tenant_id=tenant_id,
                    metric=metric,
                    quantity=quantity,
                    ref=ref,
                    provider=provider,
                    estimated_cost_cop=estimated_cost_cop,
                )
        except IntegrityError:
            return UsageRecord.objects.get(tenant_id=tenant_id, metric=metric, ref=ref)


# ------------------------------------------------------------- indicadores


def commercial_kpis(today: date | None = None) -> dict:
    """MRR = valor mensual neto de ACTIVA y PENDIENTE_PAGO; excluye pruebas. No es lo mismo que pagos recibidos."""
    today = today or timezone.localdate()
    subs = list(Subscription.objects.exclude(status=SubscriptionStatus.CANCELLED).select_related("plan"))
    eff = {s.pk: licensing.effective_status(s) for s in subs}
    paying = [s for s in subs if eff[s.pk] in BILLABLE_STATUSES]
    mrr = sum(quote(s, today).net_cop for s in paying)
    by_plan: dict[str, dict] = {}
    for s in paying:
        row = by_plan.setdefault(s.plan.name, {"companies": 0, "vehicles": 0, "mrr": 0})
        row["companies"] += 1
        row["vehicles"] += s.max_vehicles
        row["mrr"] += quote(s, today).net_cop
    start = today.replace(day=1)
    received = (
        Payment.objects.filter(voided_at__isnull=True, paid_at__gte=start, paid_at__lte=today).aggregate(t=Sum("amount_cop"))["t"] or 0
    )
    pending = sum(balance(p) for p in BillingPeriod.objects.filter(status__in=OPEN_PERIODS))
    cost = UsageRecord.objects.filter(at__gte=month_start()).aggregate(t=Sum("estimated_cost_cop"))["t"] or 0
    return {
        "mrr": mrr,
        "arr": mrr * 12,
        "paying": len(paying),
        "trial": sum(1 for s in eff.values() if s == SubscriptionStatus.TRIAL),
        "past_due": sum(1 for s in eff.values() if s == SubscriptionStatus.PAST_DUE),
        "blocked": sum(1 for s in eff.values() if s in (SubscriptionStatus.EXPIRED, SubscriptionStatus.SUSPENDED)),
        "trials_ending": sum(
            1 for s in subs if eff[s.pk] == SubscriptionStatus.TRIAL and s.trial_ends_at and 0 <= (s.trial_ends_at - today).days <= 7
        ),
        "received": received,
        "pending": pending,
        "external_cost": cost,
        "by_plan": [{"plan": k, **v} for k, v in sorted(by_plan.items())],
    }


def _audit(action, obj, actor=None, request=None, changes=None, reason=""):
    audit.record(
        category=Category.BILLING,
        action=action,
        request=request,
        actor=actor,
        tenant_id=getattr(obj, "tenant_id", None),
        scope=Scope.PLATFORM,
        obj=obj,
        changes=changes or {},
        reason=reason,
    )
