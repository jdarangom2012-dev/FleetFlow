"""Licenciamiento (ADR-014, ADR-015, ADR-016).

Toda validación ocurre en el backend. `reserve_vehicle_slot` bloquea la fila de la
suscripción (`SELECT … FOR UPDATE`) para serializar las altas concurrentes de una empresa.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import LicenseLimitReached, ModuleNotInPlan, SubscriptionExpired, SubscriptionSuspended

from .models import (
    OPERATIVE_STATUSES,
    ModuleWithdrawal,
    Plan,
    PlanModule,
    PlanPrice,
    PriceSource,
    Subscription,
    SubscriptionChange,
    SubscriptionStatus,
)

# Lo capturado sin red ANTES de retirar un módulo se acepta solo dentro de la ventana offline (la hora la pone el teléfono).
WITHDRAWN_ACCEPT_WINDOW = timedelta(hours=72)


@dataclass(frozen=True)
class Entitlements:
    plan: str
    plan_name: str
    modules: tuple[str, ...]
    subscription_status: str
    max_vehicles: int
    vehicles_used: int
    starts_at: str
    ends_at: str | None
    trial_ends_at: str | None = None
    grace_ends_at: str | None = None
    quotas: dict = field(default_factory=dict)

    @property
    def grace_date(self):
        return date.fromisoformat(self.grace_ends_at) if self.grace_ends_at else None

    @property
    def status_label(self) -> str:
        return SubscriptionStatus(self.subscription_status).label

    @property
    def operative(self) -> bool:
        return self.subscription_status in OPERATIVE_STATUSES

    def as_dict(self) -> dict:
        return {
            "plan": self.plan,
            "plan_name": self.plan_name,
            "modules": list(self.modules),
            "subscription_status": self.subscription_status,
            "licenses": {"used": self.vehicles_used, "max": self.max_vehicles},
            "valid_from": self.starts_at,
            "valid_to": self.ends_at,
            "trial_ends_at": self.trial_ends_at,
            "grace_ends_at": self.grace_ends_at,
            "quotas": self.quotas,
            "fetched_at": timezone.now().isoformat(),
        }


def current_subscription(tenant_id) -> Subscription | None:
    return Subscription.objects.select_related("plan").filter(tenant_id=tenant_id).exclude(status=SubscriptionStatus.CANCELLED).first()


def vehicles_in_use(tenant_id) -> int:
    """Vehículos que ocupan licencia: no eliminados y en ACTIVO o TALLER.

    Es un conteo agregado (sin filas): se calcula en alcance system para que la consola también lo vea.
    """
    from apps.core import context

    with context.db_context(scope="system"), connection.cursor() as cur:
        cur.execute("SELECT to_regclass('fleet_vehicle') IS NOT NULL")
        if not cur.fetchone()[0]:
            return 0
        cur.execute(
            "SELECT count(*) FROM fleet_vehicle WHERE tenant_id = %s AND deleted_at IS NULL AND status IN ('ACTIVO', 'TALLER')",
            [str(tenant_id)],
        )
        return cur.fetchone()[0]


def entitlements(tenant_id) -> Entitlements | None:
    sub = current_subscription(tenant_id)
    if sub is None:
        return None
    modules = tuple(sorted(sub.plan.modules.values_list("code", flat=True)))
    return Entitlements(
        plan=sub.plan.code,
        plan_name=sub.plan.name,
        modules=modules,
        subscription_status=effective_status(sub),
        max_vehicles=sub.max_vehicles,
        vehicles_used=vehicles_in_use(tenant_id),
        starts_at=sub.starts_at.isoformat(),
        ends_at=sub.ends_at.isoformat() if sub.ends_at else None,
        trial_ends_at=sub.trial_ends_at.isoformat() if sub.trial_ends_at and sub.status == SubscriptionStatus.TRIAL else None,
        grace_ends_at=_grace_ends_at(sub),
        quotas=_quotas(sub),
    )


def _grace_ends_at(sub) -> str | None:
    if sub.status != SubscriptionStatus.PAST_DUE:
        return None
    from apps.billing.services import grace_ends_at

    end = grace_ends_at(sub)
    return end.isoformat() if end else None


def _quotas(sub) -> dict:
    from apps.billing.services import quota_summary

    return quota_summary(sub)


def effective_status(sub: Subscription) -> str:
    """Una suscripción fuera de vigencia se trata como suspendida aunque la tarea diaria no haya corrido."""
    today = timezone.localdate()
    if sub.status in OPERATIVE_STATUSES:
        if sub.starts_at > today:
            return SubscriptionStatus.SUSPENDED
        if sub.ends_at and sub.ends_at < today:
            return SubscriptionStatus.EXPIRED
        if sub.status == SubscriptionStatus.TRIAL and sub.trial_ends_at and sub.trial_ends_at < today:
            return SubscriptionStatus.EXPIRED
    return sub.status


def not_operative_error(sub):
    if sub is not None and effective_status(sub) == SubscriptionStatus.EXPIRED:
        return SubscriptionExpired()
    return SubscriptionSuspended()


def assert_operative(tenant_id) -> None:
    sub = current_subscription(tenant_id)
    if sub is None or effective_status(sub) not in OPERATIVE_STATUSES:
        raise not_operative_error(sub)


def plans_with(module_code: str) -> list[Plan]:
    return list(Plan.objects.filter(status="ACTIVO", modules__code=module_code).order_by("sort_order"))


def has_module(tenant_id, module_code: str) -> bool:
    ent = entitlements(tenant_id)
    return bool(ent and module_code in ent.modules)


def assert_module(tenant_id, module_code: str) -> None:
    if not has_module(tenant_id, module_code):
        plans = plans_with(module_code)
        raise ModuleNotInPlan(module=module_code, available_in=[p.code for p in plans])


def withdrawn_module_decision(tenant_id, module_code: str, occurred_at, received_at) -> str:
    """Qué hacer con un evento de un módulo que la empresa no tiene: 'apply', 'hold' o 'reject'.

    - Nunca lo tuvo: se rechaza (la app no debió ofrecerlo).
    - Se retiró y el hecho ocurrió antes, dentro de la ventana offline: se aplica.
    - Se retiró y el hecho es posterior (o llega muy tarde): se retiene, nunca se pierde.
    """
    w = ModuleWithdrawal.objects.filter(tenant_id=tenant_id, module_id=module_code).order_by("-at").first()
    if w is None:
        return "reject"
    if occurred_at is not None and occurred_at < w.at and received_at <= w.at + WITHDRAWN_ACCEPT_WINDOW:
        return "apply"
    return "hold"


def record_withdrawals(tenant_id, module_codes) -> None:
    ModuleWithdrawal.objects.bulk_create([ModuleWithdrawal(tenant_id=tenant_id, module_id=c) for c in module_codes])


def list_price(plan, on=None) -> int | None:
    """Precio de lista vigente del plan en una fecha."""
    on = on or timezone.localdate()
    return (
        PlanPrice.objects.filter(plan=plan, valid_from__lte=on)
        .exclude(valid_to__lt=on)
        .order_by("-valid_from")
        .values_list("price_per_vehicle_cop", flat=True)
        .first()
    )


@transaction.atomic
def add_price_version(*, plan, price_cop: int, valid_from, reason: str, actor, request=None) -> PlanPrice:
    """Nueva versión de precio. Cierra la vigente; no toca suscripciones ni periodos ya emitidos."""
    if not reason or not reason.strip():
        raise ValueError("El motivo es obligatorio.")
    if valid_from < timezone.localdate():
        raise ValueError("La nueva versión debe regir desde hoy o una fecha futura.")
    Plan.objects.select_for_update().get(pk=plan.pk)
    current = PlanPrice.objects.filter(plan=plan).order_by("-valid_from").first()
    if current is not None:
        if current.valid_from >= valid_from:
            raise ValueError(f"Ya existe una versión desde {current.valid_from:%d/%m/%Y}. Elige una fecha posterior.")
        current.valid_to = valid_from - timedelta(days=1)
        current.save(update_fields=["valid_to"])
    new = PlanPrice.objects.create(plan=plan, price_per_vehicle_cop=price_cop, valid_from=valid_from, reason=reason, created_by=actor)
    audit.record(
        category=Category.BILLING,
        action="Nueva versión de precio",
        request=request,
        actor=actor,
        scope=Scope.PLATFORM,
        obj=new,
        changes={
            "plan": plan.name,
            "anterior": current.price_per_vehicle_cop if current else None,
            "nuevo": price_cop,
            "desde": valid_from.isoformat(),
        },
        reason=reason,
    )
    return new


@transaction.atomic
def set_plan_modules(plan, codes: set[str], *, actor, request=None) -> None:
    """Cambia los módulos de un plan y registra el retiro para cada empresa que lo usa."""
    before = set(PlanModule.objects.filter(plan=plan).values_list("module_id", flat=True))
    PlanModule.objects.filter(plan=plan, module_id__in=before - codes).delete()
    for c in codes - before:
        PlanModule.objects.create(plan=plan, module_id=c)
    plan_modules_changed(plan, before, codes, actor=actor, request=request)


def plan_modules_changed(plan, before: set[str], after: set[str], *, actor, request=None) -> None:
    removed, added = before - after, after - before
    if not removed and not added:
        return
    for tenant_id in (
        Subscription.objects.filter(plan=plan).exclude(status=SubscriptionStatus.CANCELLED).values_list("tenant_id", flat=True)
    ):
        record_withdrawals(tenant_id, removed)
        if added:
            _apply_held_on_commit(tenant_id)
    audit.record(
        category=Category.SUBSCRIPTION,
        action="Módulos del plan modificados",
        request=request,
        actor=actor,
        scope=Scope.PLATFORM,
        obj=plan,
        changes={"plan": plan.name, "agregados": sorted(added), "retirados": sorted(removed)},
    )


def _apply_held_on_commit(tenant_id) -> None:
    from apps.sync.tasks import apply_held_events_task

    tid = str(tenant_id)
    transaction.on_commit(lambda: apply_held_events_task.delay(tid))


def reserve_vehicle_slot(tenant_id, count_fn: Callable[[object], int] | None = None) -> Subscription:
    """Verifica cupo para registrar o reactivar un vehículo. Debe llamarse dentro de la
    misma transacción que inserta o actualiza el vehículo.

    Lanza `SubscriptionSuspended` o `LicenseLimitReached`.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("reserve_vehicle_slot debe ejecutarse dentro de transaction.atomic()")
    from apps.core import context

    # La RLS solo permite bloquear (FOR UPDATE) la suscripción en alcance system: la empresa no la puede modificar.
    with context.db_context(scope="system"):
        sub = Subscription.objects.select_for_update().filter(tenant_id=tenant_id).exclude(status=SubscriptionStatus.CANCELLED).first()
        used = (count_fn or vehicles_in_use)(tenant_id) if sub is not None else 0
    if sub is None or effective_status(sub) not in OPERATIVE_STATUSES:
        raise not_operative_error(sub)
    if used + 1 > sub.max_vehicles:
        raise LicenseLimitReached(
            detail=f"Tu empresa usa {used} de {sub.max_vehicles} licencias. Inactiva un vehículo o solicita más licencias a NautilusTech.",
            used=used,
            max=sub.max_vehicles,
        )
    return sub


TRACKED_FIELDS = {
    "plan_id": ("plan", Category.SUBSCRIPTION),
    "status": ("estado", Category.SUBSCRIPTION),
    "max_vehicles": ("máximo de vehículos", Category.LICENSE),
    "starts_at": ("inicio de vigencia", Category.LICENSE),
    "ends_at": ("fin de vigencia", Category.LICENSE),
    "unit_price_cop": ("precio por vehículo", Category.BILLING),
    "price_source": ("origen del precio", Category.BILLING),
    "trial_ends_at": ("fin de la prueba", Category.SUBSCRIPTION),
    "grace_days": ("días de gracia", Category.BILLING),
    "billing_starts_at": ("inicio de cobro", Category.BILLING),
}


@transaction.atomic
def save_subscription(sub: Subscription, *, actor, reason: str, request=None) -> list[SubscriptionChange]:
    """Guarda cambios de suscripción con historial y auditoría en la misma transacción.

    Solo se invoca desde la consola de superadministración (alcance platform).
    """
    if not reason or not reason.strip():
        raise ValueError("El motivo del cambio es obligatorio.")
    before = None
    if not sub._state.adding:
        before = Subscription.objects.select_for_update().get(pk=sub.pk)
        sub.version = before.version + 1
    _apply_commercial_defaults(sub, before)
    if sub.status == SubscriptionStatus.SUSPENDED and (before is None or before.status != SubscriptionStatus.SUSPENDED):
        sub.suspended_at = timezone.now()
        sub.suspension_reason = reason[:300]
        sub.status_before_suspension = before.status if before else ""
    elif sub.status in OPERATIVE_STATUSES:
        sub.suspended_at = None
        sub.suspension_reason = ""
        sub.status_before_suspension = ""
    sub.save()
    plan_changed = before is not None and before.plan_id != sub.plan_id
    gained = False
    if plan_changed:
        old = set(PlanModule.objects.filter(plan_id=before.plan_id).values_list("module_id", flat=True))
        new = set(PlanModule.objects.filter(plan_id=sub.plan_id).values_list("module_id", flat=True))
        record_withdrawals(sub.tenant_id, old - new)
        gained = bool(new - old)
    was_operative = before is not None and effective_status(before) in OPERATIVE_STATUSES
    now_operative = effective_status(sub) in OPERATIVE_STATUSES
    if before is not None and now_operative and (not was_operative or gained):
        # Reactivación o módulo recuperado: aplicar los eventos de sincronización retenidos (ADR-016, ADR-024).
        _apply_held_on_commit(sub.tenant_id)
    changes = []
    for name, (label, category) in TRACKED_FIELDS.items():
        old = getattr(before, name) if before else None
        new = getattr(sub, name)
        if before is not None and old == new:
            continue
        old_s = _display(name, old)
        new_s = _display(name, new)
        changes.append(
            SubscriptionChange.objects.create(
                subscription=sub, tenant_id=sub.tenant_id, field=label, old_value=old_s, new_value=new_s, reason=reason, actor=actor
            )
        )
        audit.record(
            category=category,
            action=f"Cambio de {label}" if before else f"Alta de {label}",
            request=request,
            actor=actor,
            tenant_id=sub.tenant_id,
            scope=Scope.PLATFORM,
            obj=sub,
            changes={"campo": label, "anterior": old_s, "nuevo": new_s},
            reason=reason,
        )
    return changes


def _apply_commercial_defaults(sub, before) -> None:
    """Precio pactado, fin de prueba e inicio de cobro. El precio pactado se respeta aunque cambie la lista."""
    plan_changed = before is None or before.plan_id != sub.plan_id
    back_to_list = before is not None and before.price_source == PriceSource.SPECIAL and sub.price_source == PriceSource.LIST
    if sub.price_source == PriceSource.LIST:
        if plan_changed or back_to_list or sub.unit_price_cop is None:
            sub.unit_price_cop = list_price(sub.plan)
        elif before is not None:
            sub.unit_price_cop = before.unit_price_cop  # el precio de lista no se escribe a mano
    elif not sub.unit_price_cop:
        raise ValueError("Un precio especial exige indicar el valor por vehículo.")
    if sub.status == SubscriptionStatus.TRIAL and sub.trial_ends_at is None:
        sub.trial_ends_at = sub.starts_at + timedelta(days=sub.plan.trial_days)
    if (
        sub.status == SubscriptionStatus.ACTIVE
        and sub.billing_starts_at is None
        and (before is None or before.status == SubscriptionStatus.TRIAL)
    ):
        sub.billing_starts_at = max(sub.starts_at, timezone.localdate())


def _display(field, value) -> str:
    if value is None:
        return ""
    if field == "plan_id":
        from .models import Plan

        return Plan.objects.filter(pk=value).values_list("name", flat=True).first() or str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)
