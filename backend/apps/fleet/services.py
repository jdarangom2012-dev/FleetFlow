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


EDITABLE_VEHICLE_FIELDS = ("plate", "type", "brand_model", "capacity", "odometer_km")


@transaction.atomic
def update_vehicle(vehicle: Vehicle, *, actor, request=None, **data) -> Vehicle:
    """Edita los datos del vehículo. El estado (y su licencia) se cambia con `change_vehicle_status`."""
    vehicle = Vehicle.objects.select_for_update().get(pk=vehicle.pk, deleted_at__isnull=True)
    if "plate" in data:
        data["plate"] = normalize_plate(data["plate"])
        if len(data["plate"]) < 5:
            raise BusinessError(status_code=422, code="invalid_plate", title="Escribe una placa válida. Ejemplo: ABC123.")
    changes = {}
    for field in EDITABLE_VEHICLE_FIELDS:
        if field in data and data[field] != getattr(vehicle, field):
            changes[field] = {"anterior": getattr(vehicle, field), "nuevo": data[field]}
            setattr(vehicle, field, data[field])
    if not changes:
        return vehicle
    try:
        with transaction.atomic():
            vehicle.save(update_fields=[*changes, "updated_at", "version"])
    except IntegrityError as exc:
        _translate_db_error(exc, vehicle.tenant_id)
    audit.record(
        category=Category.DATA,
        action="Vehículo modificado",
        request=request,
        actor=actor,
        tenant_id=vehicle.tenant_id,
        scope=Scope.TENANT,
        obj=vehicle,
        changes=changes,
    )
    return vehicle


ACTIVE_SERVICE_STATUSES = ["ASIGNADO", "EN_CAMINO", "RECOGIDO"]
EDITABLE_DRIVER_FIELDS = ("full_name", "user_id", "phone", "license_category", "license_expiry", "status")


@transaction.atomic
def update_driver(driver, *, actor, request=None, **data):
    from .models import Driver

    driver = Driver.objects.select_for_update().get(pk=driver.pk, deleted_at__isnull=True)
    changes = {}
    for field in EDITABLE_DRIVER_FIELDS:
        if field in data and str(data[field] or "") != str(getattr(driver, field) or ""):
            changes[field] = {"anterior": str(getattr(driver, field) or ""), "nuevo": str(data[field] or "")}
            setattr(driver, field, data[field])
    if not changes:
        return driver
    if driver.status == "INACTIVO" and driver.assignments.filter(status="VIGENTE", service__status__in=ACTIVE_SERVICE_STATUSES).exists():
        raise BusinessError(
            status_code=409,
            code="driver_in_use",
            title="El conductor tiene servicios asignados o en curso. Reasígnalos antes de inactivarlo.",
        )
    try:
        with transaction.atomic():
            driver.save(update_fields=[*changes, "updated_at", "version"])
    except IntegrityError as exc:
        if "fleet_driver_tenant_user_uniq" in str(exc):
            raise BusinessError(status_code=409, code="driver_user_taken", title="Esa cuenta ya está vinculada a otro conductor.") from None
        raise
    audit.record(
        category=Category.DATA,
        action="Conductor modificado",
        request=request,
        actor=actor,
        tenant_id=driver.tenant_id,
        scope=Scope.TENANT,
        obj=driver,
        changes=changes,
    )
    return driver


@transaction.atomic
def delete_driver(driver, *, actor, request=None) -> None:
    """Eliminación lógica: conserva gastos, anticipos e historial. No toca la cuenta del usuario (eso se hace en Usuarios)."""
    if driver.assignments.filter(status="VIGENTE", service__status__in=ACTIVE_SERVICE_STATUSES).exists():
        raise BusinessError(
            status_code=409,
            code="driver_in_use",
            title="El conductor tiene servicios asignados o en curso. Reasígnalos antes de eliminarlo.",
        )
    driver.deleted_at = timezone.now()
    driver.save(update_fields=["deleted_at", "updated_at", "version"])
    audit.record(
        category=Category.DATA,
        action="Conductor eliminado",
        request=request,
        actor=actor,
        tenant_id=driver.tenant_id,
        scope=Scope.TENANT,
        obj=driver,
        changes={"nombre": driver.full_name},
    )


EDITABLE_CUSTOMER_FIELDS = ("name", "contact_name", "phone", "nit")
OPEN_SERVICE_STATUSES = ["BORRADOR", "PROGRAMADO", "ASIGNADO", "EN_CAMINO", "RECOGIDO"]


@transaction.atomic
def update_customer(customer, *, actor, request=None, **data):
    changes = {}
    for field in EDITABLE_CUSTOMER_FIELDS:
        if field in data and data[field] != getattr(customer, field):
            changes[field] = {"anterior": getattr(customer, field), "nuevo": data[field]}
            setattr(customer, field, data[field])
    if not changes:
        return customer
    customer.save(update_fields=[*changes, "updated_at", "version"])
    audit.record(
        category=Category.DATA,
        action="Cliente modificado",
        request=request,
        actor=actor,
        tenant_id=customer.tenant_id,
        scope=Scope.TENANT,
        obj=customer,
        changes=changes,
    )
    return customer


@transaction.atomic
def delete_customer(customer, *, actor, request=None) -> None:
    """Eliminación lógica: sus servicios anteriores conservan el nombre del cliente."""
    from apps.dispatch.models import Service

    if Service.objects.filter(customer=customer, status__in=OPEN_SERVICE_STATUSES).exists():
        raise BusinessError(
            status_code=409,
            code="customer_in_use",
            title="El cliente tiene servicios agendados o en curso. Termínalos, cancélalos o elimínalos antes.",
        )
    customer.deleted_at = timezone.now()
    customer.save(update_fields=["deleted_at", "updated_at", "version"])
    audit.record(
        category=Category.DATA,
        action="Cliente eliminado",
        request=request,
        actor=actor,
        tenant_id=customer.tenant_id,
        scope=Scope.TENANT,
        obj=customer,
        changes={"nombre": customer.name},
    )
