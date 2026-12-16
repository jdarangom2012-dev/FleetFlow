"""Reglas de servicios: transiciones validadas en el servidor, asignación sin solapes, viajes y odómetro."""

from __future__ import annotations

from datetime import datetime

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError
from apps.fleet.models import Driver, PersonStatus, Vehicle, VehicleStatus
from apps.sync.models import ChangeLog

from .models import Assignment, AssignmentStatus, Service, ServiceEvent, ServiceStatus, Stop, StopKind, StopStatus, Trip, TripStatus

S = ServiceStatus

# Transiciones permitidas (docs/01-producto.md). ASIGNADO se alcanza solo con `assign()`.
ALLOWED = {
    S.DRAFT: {S.SCHEDULED, S.CANCELLED},
    S.SCHEDULED: {S.CANCELLED},
    S.ASSIGNED: {S.EN_ROUTE, S.CANCELLED},
    S.EN_ROUTE: {S.PICKED_UP, S.CANCELLED},
    S.PICKED_UP: {S.FINISHED, S.CANCELLED},
    S.FINISHED: set(),
    S.CANCELLED: set(),
}
DRIVER_TRANSITIONS = {S.EN_ROUTE, S.PICKED_UP, S.FINISHED}
ACTIVE_STATUSES = {S.ASSIGNED, S.EN_ROUTE, S.PICKED_UP}


class TransitionError(BusinessError):
    status_code = 409
    default_code = "invalid_transition"
    title = "Esa transición no es válida en el estado actual del servicio."


def current_assignment(service: Service) -> Assignment | None:
    return service.assignments.filter(status=AssignmentStatus.CURRENT).select_related("driver", "vehicle").first()


def _log(service: Service, owner_user_ids: set):
    """Cambio para el pull: un registro por conductor afectado (incluido el reemplazado, que recibe el borrado)."""
    for uid in owner_user_ids or {None}:
        ChangeLog.objects.create(
            tenant_id=service.tenant_id, entity="service", entity_id=service.pk, version=service.version, op="upsert", owner_user_id=uid
        )


def _driver_users(service: Service) -> set:
    a = current_assignment(service)
    return {a.driver.user_id} if a and a.driver.user_id else set()


def _event(service, from_status, to_status, actor, occurred_at, source, note=""):
    ServiceEvent.objects.create(
        tenant_id=service.tenant_id,
        service=service,
        from_status=from_status,
        to_status=to_status,
        actor=actor,
        occurred_at=occurred_at,
        source=source,
        note=note[:300],
    )


@transaction.atomic
def create_service(*, tenant_id, actor, stops: list[dict], request=None, **data) -> Service:
    if not stops:
        raise BusinessError(status_code=422, code="stops_required", title="Agrega al menos la recogida y el destino.")
    service = Service.objects.create(tenant_id=tenant_id, created_by=actor, **data)
    for i, st in enumerate(stops, start=1):
        Stop.objects.create(
            tenant_id=tenant_id,
            service=service,
            sequence=i,
            kind=st.get("kind", StopKind.PICKUP if i == 1 else StopKind.DROPOFF),
            address=st["address"],
            latitude=st.get("latitude"),
            longitude=st.get("longitude"),
        )
    _event(service, "", service.status, actor, timezone.now(), "panel")
    audit.record(
        category=Category.DATA, action="Servicio creado", request=request, actor=actor, tenant_id=tenant_id, scope=Scope.TENANT, obj=service
    )
    return service


@transaction.atomic
def assign(service: Service, *, driver: Driver, vehicle: Vehicle, actor, request=None) -> Assignment:
    service = Service.objects.select_for_update().get(pk=service.pk)
    if service.status not in (S.SCHEDULED, S.ASSIGNED):
        raise TransitionError(detail="Solo se asignan servicios programados o ya asignados (reasignación).")
    if driver.status != PersonStatus.ACTIVE or driver.deleted_at is not None:
        raise BusinessError(status_code=422, code="driver_inactive", title="El conductor no está activo.")
    if vehicle.status != VehicleStatus.ACTIVE or vehicle.deleted_at is not None:
        raise BusinessError(status_code=422, code="vehicle_unavailable", title="El vehículo no está activo (inactivo o en taller).")
    if service.passengers_count > vehicle.capacity:
        raise BusinessError(
            status_code=422, code="capacity_exceeded", title=f"El vehículo tiene capacidad para {vehicle.capacity} pasajeros."
        )
    previous = current_assignment(service)
    previous_users = {previous.driver.user_id} if previous and previous.driver.user_id else set()
    if previous:
        previous.status = AssignmentStatus.REPLACED
        previous.save(update_fields=["status", "updated_at", "version"])
    try:
        with transaction.atomic():
            a = Assignment.objects.create(
                tenant_id=service.tenant_id,
                service=service,
                driver=driver,
                vehicle=vehicle,
                period=DateTimeTZRange(service.scheduled_start, service.scheduled_end, "[)"),
                assigned_by=actor,
            )
    except IntegrityError as exc:
        msg = str(exc)
        if "assignment_driver_no_overlap" in msg:
            raise BusinessError(
                status_code=409, code="driver_overlap", title="El conductor ya tiene otro servicio en ese horario."
            ) from None
        if "assignment_vehicle_no_overlap" in msg:
            raise BusinessError(
                status_code=409, code="vehicle_overlap", title="El vehículo ya tiene otro servicio en ese horario."
            ) from None
        raise
    from_status = service.status
    service.status = S.ASSIGNED
    service.save(update_fields=["status", "updated_at", "version"])
    _event(service, from_status, S.ASSIGNED, actor, timezone.now(), "panel", note=f"{driver.full_name} · {vehicle.plate}")
    _log(service, previous_users | ({driver.user_id} if driver.user_id else set()))
    audit.record(
        category=Category.DATA,
        action="Servicio asignado" if not previous else "Servicio reasignado",
        request=request,
        actor=actor,
        tenant_id=service.tenant_id,
        scope=Scope.TENANT,
        obj=service,
        changes={"conductor": driver.full_name, "vehiculo": vehicle.plate},
    )
    return a


def _open_trip(service: Service) -> Trip | None:
    return service.trips.filter(status=TripStatus.OPEN).first()


@transaction.atomic
def transition(
    service: Service,
    to: str,
    *,
    actor,
    actor_roles: set[str],
    occurred_at: datetime | None = None,
    odometer_km: int | None = None,
    reason: str = "",
    source: str = "panel",
    request=None,
) -> Service:
    """Aplica una transición validada. Idempotente: pedir el estado actual no cambia nada."""
    from apps.accounts.permissions import can
    from apps.inspections.services import has_blocking_inspection

    service = Service.objects.select_for_update().get(pk=service.pk)
    occurred_at = occurred_at or timezone.now()
    if service.status == to:
        return service
    if to not in ALLOWED.get(service.status, set()):
        raise TransitionError(detail=f"No se puede pasar de {service.get_status_display()} a {S(to).label}.")
    assignment = current_assignment(service)
    is_assigned_driver = bool(assignment and assignment.driver.user_id == actor.pk)
    manages = can(actor_roles, "services.manage")
    if to in DRIVER_TRANSITIONS:
        if not is_assigned_driver and not manages:
            raise BusinessError(status_code=403, code="not_assigned", title="Solo el conductor asignado registra el avance del servicio.")
        if not is_assigned_driver and not reason.strip():
            raise BusinessError(
                status_code=422, code="reason_required", title="Indica el motivo al registrar el avance en nombre del conductor."
            )
    elif to == S.CANCELLED:
        if not manages:
            raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite cancelar servicios.")
        if not reason.strip():
            raise BusinessError(status_code=422, code="reason_required", title="El motivo de cancelación es obligatorio.")
    elif not manages:
        raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite esta acción.")

    from_status = service.status
    trip = _open_trip(service)
    if to == S.SCHEDULED and not service.stops.exists():
        raise BusinessError(status_code=422, code="stops_required", title="Agrega al menos la recogida y el destino.")
    if to == S.EN_ROUTE:
        vehicle = assignment.vehicle
        if has_blocking_inspection(vehicle):
            raise BusinessError(
                status_code=409, code="critical_inspection", title="El vehículo tiene un hallazgo crítico sin resolver. No puede salir."
            )
        if not vehicle_has_recent_inspection(vehicle, assignment.driver, occurred_at):
            raise BusinessError(status_code=409, code="inspection_required", title="Haz la inspección del vehículo antes de salir.")
        if odometer_km is None:
            raise BusinessError(status_code=422, code="odometer_required", title="Registra el odómetro inicial.")
        if odometer_km < vehicle.odometer_km:
            raise BusinessError(
                status_code=422,
                code="odometer_lower",
                title=f"El odómetro no puede ser menor que la última lectura ({vehicle.odometer_km} km).",
            )
        Trip.objects.create(
            tenant_id=service.tenant_id, service=service, assignment=assignment, started_at=occurred_at, odometer_start=odometer_km
        )
    if to == S.PICKED_UP:
        Stop.objects.filter(service=service, kind=StopKind.PICKUP, status=StopStatus.PENDING).update(
            status=StopStatus.DONE, completed_at=occurred_at
        )
    if to == S.FINISHED or (to == S.CANCELLED and trip is not None):
        if trip is None:
            raise TransitionError(detail="No hay un viaje abierto.")
        if odometer_km is None:
            raise BusinessError(status_code=422, code="odometer_required", title="Registra el odómetro final.")
        if odometer_km < trip.odometer_start:
            raise BusinessError(
                status_code=422,
                code="odometer_lower",
                title=f"El odómetro final debe ser mayor o igual al inicial ({trip.odometer_start} km).",
            )
        trip.odometer_end = odometer_km
        trip.ended_at = occurred_at
        trip.status = TripStatus.CLOSED
        trip.save(update_fields=["odometer_end", "ended_at", "status", "updated_at", "version"])
        from apps.tracking.services import close_alerts_for_trip

        close_alerts_for_trip(trip)
        vehicle = assignment.vehicle
        if odometer_km > vehicle.odometer_km:
            Vehicle.objects.filter(pk=vehicle.pk).update(odometer_km=odometer_km)
        if to == S.FINISHED:
            Stop.objects.filter(service=service, status__in=[StopStatus.PENDING, StopStatus.ARRIVED]).update(
                status=StopStatus.DONE, completed_at=occurred_at
            )
    if to == S.CANCELLED:
        service.cancel_reason = reason.strip()[:300]
        if trip is None and assignment is not None:
            # Libera el horario: un rango vacío no se cruza con nada y el conductor sigue viendo la cancelación.
            assignment.period = DateTimeTZRange(empty=True)
            assignment.save(update_fields=["period", "updated_at", "version"])
    service.status = to
    service.save(update_fields=["status", "cancel_reason", "updated_at", "version"])
    _event(service, from_status, to, actor, occurred_at, source, note=reason)
    _log(service, _driver_users(service))
    audit.record(
        category=Category.DATA,
        action=f"Servicio: {S(from_status).label} → {S(to).label}",
        request=request,
        actor=actor,
        tenant_id=service.tenant_id,
        scope=Scope.TENANT,
        obj=service,
        changes={"odometro": odometer_km} if odometer_km is not None else {},
        reason=reason,
    )
    return service


def vehicle_has_recent_inspection(vehicle, driver, at) -> bool:
    """Inspección del mismo vehículo y conductor en las 12 horas previas (configurable más adelante)."""
    from datetime import timedelta

    from apps.inspections.models import Inspection

    return Inspection.objects.filter(
        vehicle=vehicle, driver=driver, performed_at__gte=at - timedelta(hours=12), performed_at__lte=at + timedelta(hours=1)
    ).exists()


@transaction.atomic
def correct_odometer(trip: Trip, *, odometer_start: int, odometer_end: int | None, actor, reason: str, request=None) -> Trip:
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="La corrección de odómetro exige motivo.")
    if odometer_end is not None and odometer_end < odometer_start:
        raise BusinessError(status_code=422, code="odometer_lower", title="El odómetro final debe ser mayor o igual al inicial.")
    before = {"inicio": trip.odometer_start, "fin": trip.odometer_end}
    trip.odometer_start, trip.odometer_end = odometer_start, odometer_end
    if trip.status == TripStatus.CLOSED:
        trip.status = TripStatus.CORRECTED
    trip.save()
    audit.record(
        category=Category.DATA,
        action="Corrección de odómetro",
        request=request,
        actor=actor,
        tenant_id=trip.tenant_id,
        scope=Scope.TENANT,
        obj=trip,
        changes={"anterior": before, "nuevo": {"inicio": odometer_start, "fin": odometer_end}},
        reason=reason,
    )
    return trip


@transaction.atomic
def set_billing(service: Service, *, fare_cop: int, invoiced: bool, actor, actor_roles: set[str], request=None) -> Service:
    """Tarifa y «facturado sí/no». Solo Dueño y Administrador (Juan, 10-dic-2026). No viaja al teléfono del conductor."""
    from apps.accounts.permissions import can

    if not can(actor_roles, "services.billing"):
        raise BusinessError(status_code=403, code="permission_denied", title="Solo el Administrador o el Dueño manejan la facturación.")
    if fare_cop is None or fare_cop < 0 or fare_cop > 999_999_999:
        raise BusinessError(status_code=422, code="invalid_amount", title="La tarifa debe ser un número entero de pesos, cero o mayor.")
    service = Service.objects.select_for_update().get(pk=service.pk)
    if service.status == S.CANCELLED and invoiced and not service.invoiced:
        raise BusinessError(status_code=422, code="cancelled_service", title="Un servicio cancelado no se marca como facturado.")
    changes = {}
    if service.fare_cop != fare_cop:
        changes["tarifa"] = [service.fare_cop, fare_cop]
        service.fare_cop = fare_cop
    if service.invoiced != invoiced:
        changes["facturado"] = ["sí" if service.invoiced else "no", "sí" if invoiced else "no"]
        service.invoiced = invoiced
        service.invoiced_at = timezone.now() if invoiced else None
    if not changes:
        return service
    service.save(update_fields=["fare_cop", "invoiced", "invoiced_at", "updated_at", "version"])
    audit.record(
        category=Category.DATA,
        action="Servicio: facturación actualizada",
        request=request,
        actor=actor,
        tenant_id=service.tenant_id,
        scope=Scope.TENANT,
        obj=service,
        changes=changes,
    )
    return service


def parse_local_date(value):
    """«AAAA-MM-DD» → fecha; vacío o inválido → None (el filtro se ignora)."""
    from datetime import date

    try:
        return date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def local_day_start(d):
    from datetime import time

    return timezone.make_aware(datetime.combine(d, time.min), timezone.get_default_timezone())


def filter_by_dates(qs, date_from, date_to):
    """Filtra por día de inicio en hora de Colombia (ambas fechas incluidas)."""
    from datetime import timedelta

    f, t = parse_local_date(date_from), parse_local_date(date_to)
    if f:
        qs = qs.filter(scheduled_start__gte=local_day_start(f))
    if t:
        qs = qs.filter(scheduled_start__lt=local_day_start(t + timedelta(days=1)))
    return qs


EDITABLE_STATUSES = {S.DRAFT, S.SCHEDULED, S.ASSIGNED}  # aún no ha empezado
DELETABLE_STATUSES = {S.DRAFT, S.SCHEDULED, S.ASSIGNED, S.CANCELLED}


@transaction.atomic
def update_service(service: Service, *, actor, request=None, pickup=None, destination=None, **data) -> Service:
    """Corrige un servicio que aún no empieza. Si está asignado, mueve el horario de la asignación sin solapes."""
    service = Service.objects.select_for_update().get(pk=service.pk)
    if service.status not in EDITABLE_STATUSES:
        raise TransitionError(detail="Solo se modifican servicios que aún no empiezan. Si ya está en curso, cancélalo con un motivo.")
    start, end = data.get("scheduled_start", service.scheduled_start), data.get("scheduled_end", service.scheduled_end)
    if end <= start:
        raise BusinessError(status_code=422, code="invalid_period", title="El fin debe ser posterior al inicio.")
    changes = {}
    for field, value in data.items():
        old = getattr(service, field if field != "customer" else "customer_id")
        new = value.pk if field == "customer" else value
        if old != new:
            changes[field] = {"anterior": str(getattr(service, field)), "nuevo": str(value)}
            setattr(service, field, value)
    stops = list(service.stops.order_by("sequence"))
    for stop, address in ((stops[0] if stops else None, pickup), (stops[-1] if len(stops) > 1 else None, destination)):
        if stop is not None and address is not None and stop.address != address:
            changes[f"parada {stop.sequence}"] = {"anterior": stop.address, "nuevo": address}
            stop.address, stop.latitude, stop.longitude = address, None, None
            stop.save(update_fields=["address", "latitude", "longitude", "updated_at", "version"])
    if not changes:
        return service
    a = current_assignment(service)
    if a and service.passengers_count > a.vehicle.capacity:
        raise BusinessError(
            status_code=422, code="capacity_exceeded", title=f"El vehículo asignado tiene capacidad para {a.vehicle.capacity} pasajeros."
        )
    if "scheduled_start" in changes:
        service.reminder_24h_sent_at = service.reminder_3h_sent_at = None  # se vuelven a enviar con la hora nueva
    try:
        with transaction.atomic():
            service.save()
            if a and ("scheduled_start" in changes or "scheduled_end" in changes):
                a.period = DateTimeTZRange(service.scheduled_start, service.scheduled_end, "[)")
                a.save(update_fields=["period", "updated_at", "version"])
    except IntegrityError as exc:
        msg = str(exc)
        if "assignment_driver_no_overlap" in msg:
            raise BusinessError(
                status_code=409, code="driver_overlap", title="El conductor ya tiene otro servicio en ese horario."
            ) from None
        if "assignment_vehicle_no_overlap" in msg:
            raise BusinessError(
                status_code=409, code="vehicle_overlap", title="El vehículo ya tiene otro servicio en ese horario."
            ) from None
        raise
    _log(service, _driver_users(service))
    audit.record(
        category=Category.DATA,
        action="Servicio modificado",
        request=request,
        actor=actor,
        tenant_id=service.tenant_id,
        scope=Scope.TENANT,
        obj=service,
        changes=changes,
    )
    return service


@transaction.atomic
def delete_service(service: Service, *, actor, request=None) -> None:
    """Borra un servicio que nunca se ejecutó (sin viajes ni novedades). Lo ejecutado se conserva siempre."""
    service = Service.objects.select_for_update().select_related("customer").get(pk=service.pk)
    if service.status not in DELETABLE_STATUSES or service.trips.exists():
        raise TransitionError(
            detail="Un servicio que ya empezó o terminó no se elimina: queda en el historial. Puedes cancelarlo con un motivo."
        )
    if service.incidents.exists():
        raise BusinessError(status_code=409, code="service_has_incidents", title="El servicio tiene novedades registradas; no se elimina.")
    if service.invoiced:
        raise BusinessError(
            status_code=409, code="service_invoiced", title="El servicio ya está facturado; desmárcalo antes de eliminarlo."
        )
    users = {a.driver.user_id for a in service.assignments.select_related("driver") if a.driver.user_id}
    summary = {
        "cliente": service.customer.name,
        "inicio": timezone.localtime(service.scheduled_start).strftime("%Y-%m-%d %H:%M"),
        "estado": service.status,
        "referencia": service.reference,
    }
    audit.record(
        category=Category.DATA,
        action="Servicio eliminado",
        request=request,
        actor=actor,
        tenant_id=service.tenant_id,
        scope=Scope.TENANT,
        obj=service,
        changes=summary,
    )
    for uid in users or {None}:  # el teléfono del conductor lo quita en la próxima sincronización
        ChangeLog.objects.create(
            tenant_id=service.tenant_id, entity="service", entity_id=service.pk, version=service.version + 1, op="delete", owner_user_id=uid
        )
    service.delete()
