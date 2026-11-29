"""Licenciamiento (ADR-014, ADR-015, ADR-016).

Toda validación ocurre en el backend. `reserve_vehicle_slot` bloquea la fila de la
suscripción (`SELECT … FOR UPDATE`) para serializar las altas concurrentes de una empresa.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from django.db import connection, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import LicenseLimitReached, ModuleNotInPlan, SubscriptionSuspended

from .models import OPERATIVE_STATUSES, Subscription, SubscriptionChange, SubscriptionStatus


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

    def as_dict(self) -> dict:
        return {
            "plan": self.plan,
            "plan_name": self.plan_name,
            "modules": list(self.modules),
            "subscription_status": self.subscription_status,
            "licenses": {"used": self.vehicles_used, "max": self.max_vehicles},
            "valid_from": self.starts_at,
            "valid_to": self.ends_at,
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
    )


def effective_status(sub: Subscription) -> str:
    """Una suscripción fuera de vigencia se trata como suspendida aunque la tarea diaria no haya corrido."""
    today = timezone.localdate()
    if sub.status in OPERATIVE_STATUSES and (sub.starts_at > today or (sub.ends_at and sub.ends_at < today)):
        return SubscriptionStatus.SUSPENDED
    return sub.status


def assert_operative(tenant_id) -> None:
    sub = current_subscription(tenant_id)
    if sub is None or effective_status(sub) not in OPERATIVE_STATUSES:
        raise SubscriptionSuspended()


def has_module(tenant_id, module_code: str) -> bool:
    ent = entitlements(tenant_id)
    return bool(ent and module_code in ent.modules)


def assert_module(tenant_id, module_code: str) -> None:
    if not has_module(tenant_id, module_code):
        raise ModuleNotInPlan(module=module_code)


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
        raise SubscriptionSuspended()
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
    if sub.status == SubscriptionStatus.SUSPENDED and (before is None or before.status != SubscriptionStatus.SUSPENDED):
        sub.suspended_at = timezone.now()
        sub.suspension_reason = reason[:300]
    elif sub.status in OPERATIVE_STATUSES:
        sub.suspended_at = None
        sub.suspension_reason = ""
    sub.save()
    was_operative = before is not None and before.status in OPERATIVE_STATUSES
    if before is not None and not was_operative and sub.status in OPERATIVE_STATUSES:
        # Reactivación: aplicar los eventos de sincronización retenidos (ADR-016).
        from apps.sync.tasks import apply_held_events_task

        tenant_id = str(sub.tenant_id)
        transaction.on_commit(lambda: apply_held_events_task.delay(tenant_id))
    changes = []
    for field, (label, category) in TRACKED_FIELDS.items():
        old = getattr(before, field) if before else None
        new = getattr(sub, field)
        if before is not None and old == new:
            continue
        old_s = _display(field, old)
        new_s = _display(field, new)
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


def _display(field, value) -> str:
    if value is None:
        return ""
    if field == "plan_id":
        from .models import Plan

        return Plan.objects.filter(pk=value).values_list("name", flat=True).first() or str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)
