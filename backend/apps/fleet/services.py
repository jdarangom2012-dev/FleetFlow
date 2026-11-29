"""Reglas de flota: alta y reactivación de vehículos con licencia transaccional (ADR-014)."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError, LicenseLimitReached, SubscriptionSuspended
from apps.licensing import services as licensing

from .models import LICENSED_STATUSES, Vehicle, VehicleStatus


def normalize_plate(plate: str) -> str:
    return "".join(ch for ch in (plate or "").upper() if ch.isalnum())


def _translate_db_error(exc: Exception, tenant_id):
    msg = str(exc)
    if "license_limit_reached" in msg:
        used = licensing.vehicles_in_use(tenant_id)
        sub = licensing.current_subscription(tenant_id)
        mx = sub.max_vehicles if sub else 0
        raise LicenseLimitReached(
            detail=f"Tu empresa usa {used} de {mx} licencias. Inactiva un vehículo o solicita más licencias a NautilusTech.",
            used=used,
            max=mx,
        ) from None
    if "subscription_suspended" in msg:
        raise SubscriptionSuspended() from None
    if "fleet_vehicle_tenant_plate_uniq" in msg:
        raise BusinessError(status_code=409, code="duplicate_plate", title="Ya existe un vehículo con esa placa en tu empresa.") from None
    raise exc


@transaction.atomic
def create_vehicle(*, tenant_id, actor, request=None, **data) -> Vehicle:
    data["plate"] = normalize_plate(data.get("plate", ""))
    if len(data["plate"]) < 5:
        raise BusinessError(status_code=422, code="invalid_plate", title="Escribe una placa válida. Ejemplo: ABC123.")
    status = data.get("status") or VehicleStatus.ACTIVE
    if status in LICENSED_STATUSES:
        licensing.reserve_vehicle_slot(tenant_id)  # capa 1: mensaje claro y bloqueo de la suscripción
    try:
        with transaction.atomic():
            vehicle = Vehicle.objects.create(tenant_id=tenant_id, **data)  # capa 2: trigger en la BD
    except IntegrityError as exc:
        _translate_db_error(exc, tenant_id)
    audit.record(
        category=Category.LICENSE,
        action="Vehículo registrado",
        request=request,
        actor=actor,
        tenant_id=tenant_id,
        scope=Scope.TENANT,
        obj=vehicle,
        changes={"placa": vehicle.plate, "estado": vehicle.status},
    )
    return vehicle


@transaction.atomic
def change_vehicle_status(vehicle: Vehicle, new_status: str, *, actor, request=None) -> Vehicle:
    if new_status not in VehicleStatus.values:
        raise BusinessError(status_code=422, code="invalid_status", title="Estado no válido.")
    old = vehicle.status
    if old == new_status:
        return vehicle
    if new_status in LICENSED_STATUSES and old not in LICENSED_STATUSES:
        licensing.reserve_vehicle_slot(vehicle.tenant_id)
    vehicle.status = new_status
    try:
        with transaction.atomic():
            vehicle.save(update_fields=["status", "updated_at", "version"])
    except IntegrityError as exc:
        _translate_db_error(exc, vehicle.tenant_id)
    audit.record(
        category=Category.LICENSE,
        action="Cambio de estado de vehículo",
        request=request,
        actor=actor,
        tenant_id=vehicle.tenant_id,
        scope=Scope.TENANT,
        obj=vehicle,
        changes={"anterior": old, "nuevo": new_status},
    )
    return vehicle


@transaction.atomic
def delete_vehicle(vehicle: Vehicle, *, actor, request=None) -> None:
    """Eliminación lógica: libera la licencia y conserva el historial."""
    if vehicle.assignments.filter(status="VIGENTE", service__status__in=["ASIGNADO", "EN_CAMINO", "RECOGIDO"]).exists():
        raise BusinessError(status_code=409, code="vehicle_in_use", title="El vehículo tiene servicios en curso o asignados.")
    vehicle.deleted_at = timezone.now()
    vehicle.save(update_fields=["deleted_at", "updated_at", "version"])
    audit.record(
        category=Category.LICENSE,
        action="Vehículo eliminado",
        request=request,
        actor=actor,
        tenant_id=vehicle.tenant_id,
        scope=Scope.TENANT,
        obj=vehicle,
    )
