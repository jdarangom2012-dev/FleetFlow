from __future__ import annotations

from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError
from apps.documents.services import today
from apps.fleet import services as fleet
from apps.fleet.models import Vehicle, VehicleStatus

from .models import OPEN_STATUSES, MaintenanceOrder, MaintenancePlan, OrderKind, OrderStatus

EXPIRED, SOON, OK = "VENCIDO", "POR_VENCER", "AL_DIA"


def _audit(action, obj, actor, request=None, **kw):
    audit.record(
        category=Category.DATA, action=action, request=request, actor=actor, tenant_id=obj.tenant_id, scope=Scope.TENANT, obj=obj, **kw
    )


def plan_state(plan: MaintenancePlan, day: date) -> dict:
    """Lo que ocurra primero: km (con el odómetro registrado) o fecha."""
    next_km = plan.last_km + plan.every_km if plan.every_km else None
    next_date = plan.last_date + timedelta(days=plan.every_days) if plan.every_days else None
    km_left = next_km - plan.vehicle.odometer_km if next_km is not None else None
    days_left = (next_date - day).days if next_date is not None else None
    code = OK
    if (km_left is not None and km_left <= plan.alert_km) or (days_left is not None and days_left <= plan.alert_days):
        code = SOON
    if (km_left is not None and km_left <= 0) or (days_left is not None and days_left < 0):
        code = EXPIRED
    return {"code": code, "next_km": next_km, "next_date": next_date, "km_left": km_left, "days_left": days_left}


def plans_with_state(tenant_id, day: date | None = None) -> list[dict]:
    day = day or today(tenant_id)
    open_orders = {
        o.plan_id: o for o in MaintenanceOrder.objects.filter(status__in=OPEN_STATUSES, plan__isnull=False).select_related("vehicle")
    }
    rows = [
        {"plan": p, "order": open_orders.get(p.pk), **plan_state(p, day)}
        for p in MaintenancePlan.objects.filter(active=True, vehicle__deleted_at__isnull=True)
        .exclude(vehicle__status=VehicleStatus.INACTIVE)
        .select_related("vehicle")
    ]
    rank = {EXPIRED: 0, SOON: 1, OK: 2}
    return sorted(rows, key=lambda r: (rank[r["code"]], r["plan"].vehicle.plate, r["plan"].name))


@transaction.atomic
def create_plan(
    *,
    tenant_id,
    actor,
    vehicle,
    name,
    every_km=None,
    every_days=None,
    last_km=None,
    last_date=None,
    alert_km=500,
    alert_days=15,
    request=None,
):
    if not every_km and not every_days:
        raise BusinessError(status_code=422, code="interval_required", title="Indica cada cuántos km, cada cuántos días, o ambos.")
    if every_km and every_km < 100:
        raise BusinessError(status_code=422, code="interval_too_small", title="El intervalo mínimo es de 100 km.")
    last_km = vehicle.odometer_km if last_km is None else last_km
    last_date = last_date or today(tenant_id)
    if last_km > vehicle.odometer_km:
        raise BusinessError(
            status_code=422,
            code="odometer_higher",
            title=f"El último mantenimiento no puede superar el odómetro actual ({vehicle.odometer_km} km).",
        )
    if last_date > today(tenant_id):
        raise BusinessError(status_code=422, code="future_date", title="La fecha del último mantenimiento está en el futuro.")
    try:
        with transaction.atomic():
            plan = MaintenancePlan.objects.create(
                tenant_id=tenant_id,
                vehicle=vehicle,
                name=name.strip()[:80],
                every_km=every_km or None,
                every_days=every_days or None,
                last_km=last_km,
                last_date=last_date,
                alert_km=alert_km,
                alert_days=alert_days,
                created_by=actor,
            )
    except IntegrityError as exc:
        if "maintenance_plan_active_name" not in str(exc):
            raise
        raise BusinessError(status_code=409, code="duplicate_plan", title="Ese vehículo ya tiene un plan activo con ese nombre.") from None
    _audit("Plan de mantenimiento creado", plan, actor, request, changes={"km": every_km, "dias": every_days})
    return plan


@transaction.atomic
def deactivate_plan(plan, *, actor, request=None):
    plan = MaintenancePlan.objects.select_for_update(of=("self",)).get(pk=plan.pk)
    if plan.orders.filter(status__in=OPEN_STATUSES).exists():
        raise BusinessError(status_code=409, code="open_order", title="Cierra o cancela primero su orden abierta.")
    if plan.active:
        plan.active = False
        plan.save(update_fields=["active", "updated_at", "version"])
        _audit("Plan de mantenimiento desactivado", plan, actor, request)
    return plan


@transaction.atomic
def create_order(
    *,
    tenant_id,
    actor,
    vehicle,
    title="",
    plan=None,
    incident=None,
    due_date=None,
    workshop="",
    vehicle_unavailable=True,
    notes="",
    request=None,
):
    if plan is not None and plan.vehicle_id != vehicle.pk:
        raise BusinessError(status_code=422, code="plan_mismatch", title="El plan es de otro vehículo.")
    if incident is not None and incident.vehicle_id and incident.vehicle_id != vehicle.pk:
        raise BusinessError(status_code=422, code="incident_mismatch", title="El incidente es de otro vehículo.")
    title = (title or (plan.name if plan else "")).strip()
    if not title:
        raise BusinessError(status_code=422, code="title_required", title="Describe el trabajo.")
    try:
        with transaction.atomic():
            order = MaintenanceOrder.objects.create(
                tenant_id=tenant_id,
                vehicle=vehicle,
                plan=plan,
                incident=incident,
                kind=OrderKind.PREVENTIVE if plan else OrderKind.CORRECTIVE,
                title=title[:120],
                due_date=due_date,
                workshop=workshop.strip()[:120],
                vehicle_unavailable=vehicle_unavailable,
                notes=notes.strip()[:500],
                created_by=actor,
            )
    except IntegrityError as exc:
        if "maintenance_order_one_open_per_plan" not in str(exc):
            raise
        raise BusinessError(status_code=409, code="open_order", title="Ese plan ya tiene una orden abierta.") from None
    _audit("Orden de mantenimiento creada", order, actor, request, changes={"vehiculo": vehicle.plate, "trabajo": title})
    return order


def _lock(order) -> tuple[MaintenanceOrder, Vehicle]:
    """Bloquea siempre vehículo y luego orden, en ese mismo orden."""
    vehicle = Vehicle.objects.select_for_update(of=("self",)).get(pk=order.vehicle_id)
    return MaintenanceOrder.objects.select_for_update(of=("self",)).get(pk=order.pk), vehicle


def affected_services(vehicle) -> int:
    return vehicle.assignments.filter(status="VIGENTE", service__status="ASIGNADO").count()


@transaction.atomic
def start(order, *, actor, request=None):
    order, vehicle = _lock(order)
    if order.status != OrderStatus.PLANNED:
        raise BusinessError(status_code=409, code="invalid_transition", title="Solo se inicia una orden programada.")
    if order.vehicle_unavailable:
        if vehicle.assignments.filter(status="VIGENTE", service__status__in=["EN_CAMINO", "RECOGIDO"]).exists():
            raise BusinessError(
                status_code=409, code="vehicle_in_service", title="El vehículo está en un servicio. Inicia la orden cuando termine."
            )
        if vehicle.status == VehicleStatus.ACTIVE:
            fleet.change_vehicle_status(vehicle, VehicleStatus.WORKSHOP, actor=actor, request=request)
            order.put_in_workshop = True
    order.status, order.started_at = OrderStatus.IN_PROGRESS, timezone.now()
    order.save(update_fields=["status", "started_at", "put_in_workshop", "updated_at", "version"])
    _audit("Orden de mantenimiento iniciada", order, actor, request)
    return order


def _release(order, vehicle, actor, request):
    """Devuelve el vehículo solo si esta orden lo puso en taller y ninguna otra lo necesita allí."""
    if not order.put_in_workshop:
        return
    other = (
        MaintenanceOrder.objects.filter(vehicle=vehicle, status=OrderStatus.IN_PROGRESS, vehicle_unavailable=True)
        .exclude(pk=order.pk)
        .first()
    )
    if other:
        other.put_in_workshop = True  # hereda la responsabilidad de devolverlo
        other.save(update_fields=["put_in_workshop", "updated_at", "version"])
    elif vehicle.status == VehicleStatus.WORKSHOP:
        fleet.change_vehicle_status(vehicle, VehicleStatus.ACTIVE, actor=actor, request=request)


@transaction.atomic
def close(order, *, actor, odometer_km: int, cost_cop: int | None = None, notes: str = "", request=None):
    order, vehicle = _lock(order)
    if order.status not in OPEN_STATUSES:
        raise BusinessError(status_code=409, code="invalid_transition", title="La orden ya está cerrada o cancelada.")
    if not isinstance(odometer_km, int) or odometer_km < vehicle.odometer_km:
        raise BusinessError(
            status_code=422,
            code="odometer_lower",
            title=f"El odómetro no puede ser menor que la última lectura ({vehicle.odometer_km} km).",
        )
    if odometer_km - vehicle.odometer_km > 50_000:
        raise BusinessError(status_code=422, code="odometer_jump", title="El odómetro sube más de 50.000 km. Revisa la lectura.")
    if cost_cop is not None and (not isinstance(cost_cop, int) or cost_cop < 0 or cost_cop > 500_000_000):
        raise BusinessError(status_code=422, code="invalid_amount", title="El costo debe ser un número entero de pesos.")
    if odometer_km > vehicle.odometer_km:
        vehicle.odometer_km = odometer_km
        vehicle.save(update_fields=["odometer_km", "updated_at", "version"])
    order.odometer_km, order.cost_cop = odometer_km, cost_cop
    if notes.strip():
        order.notes = notes.strip()[:500]
    order.status, order.closed_at = OrderStatus.CLOSED, timezone.now()
    order.save(update_fields=["odometer_km", "cost_cop", "notes", "status", "closed_at", "updated_at", "version"])
    if order.plan_id:
        plan = MaintenancePlan.objects.select_for_update(of=("self",)).get(pk=order.plan_id)
        plan.last_km, plan.last_date = odometer_km, today(order.tenant_id)
        plan.save(update_fields=["last_km", "last_date", "updated_at", "version"])
    _release(order, vehicle, actor, request)
    _audit("Orden de mantenimiento cerrada", order, actor, request, changes={"odometro": odometer_km, "costo": cost_cop})
    return order


@transaction.atomic
def cancel(order, *, actor, reason: str, request=None):
    order, vehicle = _lock(order)
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo es obligatorio.")
    if order.status not in OPEN_STATUSES:
        raise BusinessError(status_code=409, code="invalid_transition", title="La orden ya está cerrada o cancelada.")
    order.status, order.cancel_reason = OrderStatus.CANCELLED, reason.strip()[:300]
    order.save(update_fields=["status", "cancel_reason", "updated_at", "version"])
    _release(order, vehicle, actor, request)
    _audit("Orden de mantenimiento cancelada", order, actor, request, reason=reason)
    return order


@transaction.atomic
def update_plan(plan, *, actor, name, every_km=None, every_days=None, last_km=None, last_date=None, request=None):
    """Corrige un plan activo (Juan, 16-dic-2026). El vehículo no cambia: para otro vehículo se crea otro plan."""
    plan = MaintenancePlan.objects.select_for_update(of=("self",)).select_related("vehicle").get(pk=plan.pk)
    if not plan.active:
        raise BusinessError(status_code=409, code="inactive_plan", title="Solo se modifican planes activos.")
    if not every_km and not every_days:
        raise BusinessError(status_code=422, code="interval_required", title="Indica cada cuántos km, cada cuántos días, o ambos.")
    last_km = plan.last_km if last_km is None else last_km
    last_date = last_date or plan.last_date
    if last_km > plan.vehicle.odometer_km:
        raise BusinessError(
            status_code=422,
            code="odometer_higher",
            title=f"El último mantenimiento no puede superar el odómetro actual ({plan.vehicle.odometer_km} km).",
        )
    if last_date > today(plan.tenant_id):
        raise BusinessError(status_code=422, code="future_date", title="La fecha del último mantenimiento está en el futuro.")
    changes = {}
    values = {
        "name": name.strip()[:80],
        "every_km": every_km or None,
        "every_days": every_days or None,
        "last_km": last_km,
        "last_date": last_date,
    }
    for field, value in values.items():
        if getattr(plan, field) != value:
            changes[field] = {"anterior": str(getattr(plan, field)), "nuevo": str(value)}
            setattr(plan, field, value)
    if not changes:
        return plan
    try:
        with transaction.atomic():
            plan.save()
    except IntegrityError as exc:
        if "maintenance_plan_active_name" not in str(exc):
            raise
        raise BusinessError(status_code=409, code="duplicate_plan", title="Ese vehículo ya tiene un plan activo con ese nombre.") from None
    _audit("Plan de mantenimiento modificado", plan, actor, request, changes=changes)
    return plan


@transaction.atomic
def update_order(order, *, actor, title, due_date=None, workshop="", request=None):
    """Corrige el trabajo, la fecha o el taller de una orden abierta."""
    order = MaintenanceOrder.objects.select_for_update(of=("self",)).get(pk=order.pk)
    if order.status not in OPEN_STATUSES:
        raise BusinessError(status_code=409, code="closed_order", title="Solo se modifican órdenes abiertas.")
    changes = {}
    for field, value in (("title", title.strip()[:120]), ("due_date", due_date), ("workshop", (workshop or "").strip()[:120])):
        if getattr(order, field) != value:
            changes[field] = {"anterior": str(getattr(order, field)), "nuevo": str(value)}
            setattr(order, field, value)
    if changes:
        order.save()
        _audit("Orden de mantenimiento modificada", order, actor, request, changes=changes)
    return order
