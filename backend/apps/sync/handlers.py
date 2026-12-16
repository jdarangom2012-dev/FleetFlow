"""Manejadores de entidades sincronizables. Sprint 02: novedad (entidad piloto)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from apps.accounts.permissions import can
from apps.incidents.models import Incident, IncidentStatus, IncidentType, Severity

from .registry import EntityHandler, SyncConflict, SyncRejected, register

MAX_FUTURE_SKEW = timedelta(hours=24)  # relojes adelantados: se acepta hasta 24 h; más es un error


class IncidentPayload(serializers.Serializer):
    type = serializers.ChoiceField(choices=IncidentType.choices)
    severity = serializers.ChoiceField(choices=Severity.choices, default=Severity.MEDIUM)
    description = serializers.CharField(max_length=1000, min_length=3, trim_whitespace=True)
    occurred_at = serializers.DateTimeField()
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False, allow_null=True)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, allow_null=True)
    service_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_occurred_at(self, value):
        if value > timezone.now() + MAX_FUTURE_SKEW:
            raise serializers.ValidationError("La fecha está en el futuro. Revisa la hora del teléfono.")
        return value

    def validate(self, data):
        if (data.get("latitude") is None) != (data.get("longitude") is None):
            raise serializers.ValidationError("Latitud y longitud van juntas.")
        return data


def _errors(exc: serializers.ValidationError):
    out = []
    detail = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
    for fname, msgs in detail.items():
        for m in msgs if isinstance(msgs, list) else [msgs]:
            out.append({"field": None if fname == "non_field_errors" else fname, "message": str(m)})
    return out


class IncidentHandler(EntityHandler):
    def __init__(self):
        super().__init__(entity="incident", module="CORE")

    def serialize(self, obj: Incident) -> dict:
        return {
            "id": str(obj.id),
            "type": obj.type,
            "severity": obj.severity,
            "description": obj.description,
            "occurred_at": obj.occurred_at.isoformat(),
            "latitude": str(obj.latitude) if obj.latitude is not None else None,
            "longitude": str(obj.longitude) if obj.longitude is not None else None,
            "service_id": str(obj.service_id) if obj.service_id else None,
            "status": obj.status,
            "reported_by": str(obj.reported_by_id),
            "version": obj.version,
            "updated_at": obj.updated_at.isoformat(),
        }

    def visible_queryset(self, ctx):
        qs = Incident.objects.all()
        if can(ctx.roles, "incident.view_all"):
            return qs
        return qs.filter(reported_by_id=ctx.user.pk)

    def owner_user_id(self, obj):
        return obj.reported_by_id

    @staticmethod
    def _service(service_id, ctx):
        """Solo un servicio que fue del propio conductor. Si no lo es, la novedad se guarda sin vínculo: no se pierde."""
        if not service_id:
            return None, None
        from apps.dispatch.models import Assignment

        a = (
            Assignment.objects.filter(service_id=service_id, driver__user_id=ctx.user.pk)
            .select_related("service", "vehicle")
            .order_by("-created_at")
            .first()
        )
        return (a.service, a.vehicle) if a else (None, None)

    def apply(self, *, operation, entity_id, payload, base_version, ctx):
        if not can(ctx.roles, "incident.report"):
            raise SyncRejected("permission_denied", "Tu rol no permite reportar novedades.")
        obj = Incident.objects.filter(pk=entity_id).first()
        if operation == "create":
            if obj is not None:
                # Mismo ID ya creado (p. ej. por otro evento): se trata como actualización idempotente.
                if obj.reported_by_id != ctx.user.pk:
                    raise SyncRejected("permission_denied", "El registro pertenece a otra persona.")
                return obj
            ser = IncidentPayload(data=payload)
            if not ser.is_valid():
                raise SyncRejected("validation_error", "Datos inválidos", _errors(serializers.ValidationError(ser.errors)))
            data = dict(ser.validated_data)
            service, vehicle = self._service(data.pop("service_id", None), ctx)
            return Incident.objects.create(id=entity_id, reported_by=ctx.user, service=service, vehicle=vehicle, **data)
        if obj is None or obj.deleted_at is not None:
            raise SyncRejected("not_found", "El registro no existe o fue eliminado.")
        if obj.reported_by_id != ctx.user.pk and not can(ctx.roles, "incident.view_all"):
            raise SyncRejected("not_found", "El registro no existe o fue eliminado.")
        if obj.reported_by_id != ctx.user.pk or obj.status != IncidentStatus.OPEN:
            raise SyncRejected("permission_denied", "Solo quien la reportó puede cambiarla mientras está abierta.")
        if base_version is None or base_version != obj.version:
            raise SyncConflict(self.serialize(obj), obj.version)
        if operation == "update":
            ser = IncidentPayload(obj, data={**self.serialize(obj), **payload}, partial=True)
            if not ser.is_valid():
                raise SyncRejected("validation_error", "Datos inválidos", _errors(serializers.ValidationError(ser.errors)))
            for k, v in ser.validated_data.items():
                if k != "service_id":  # el servicio no cambia después de reportar
                    setattr(obj, k, v)
            obj.save()
            return obj
        if operation == "delete":
            obj.deleted_at = timezone.now()
            obj.save(update_fields=["deleted_at", "updated_at", "version"])
            return obj
        raise SyncRejected("invalid_operation", f"Operación no soportada: {operation}")


register(IncidentHandler())


def _docs(vehicle) -> list[dict]:
    from apps.documents.models import Document

    return [
        {"label": d.label, "expires_at": d.expires_at.isoformat()}
        for d in Document.objects.filter(vehicle=vehicle, status="VIGENTE").order_by("expires_at")
    ]


class DocumentHandler(EntityHandler):
    """Solo lectura: los documentos del propio conductor. Los del vehículo llegan con su servicio."""

    def __init__(self):
        super().__init__(entity="document", module="DOCUMENTS", operations=())

    def visible_queryset(self, ctx):
        from apps.documents.models import Document

        return Document.objects.filter(driver__user_id=ctx.user.pk, status="VIGENTE")

    def owner_user_id(self, obj):
        return obj.driver.user_id

    def is_deleted(self, obj):
        return False

    def serialize(self, obj) -> dict:
        return {
            "id": str(obj.id),
            "label": obj.label,
            "number": obj.number,
            "expires_at": obj.expires_at.isoformat(),
            "version": obj.version,
        }

    def apply(self, **kw):  # pragma: no cover - solo lectura
        raise SyncRejected("invalid_operation", "Los documentos se registran en el panel.")


register(DocumentHandler())


# ----------------------------------------------------------------- Sprint 03


class ServiceHandler(EntityHandler):
    """Solo lectura para el teléfono: servicios asignados al conductor, con paradas y vehículo."""

    def __init__(self):
        super().__init__(entity="service", module="CORE", operations=())

    def visible_queryset(self, ctx):
        from apps.dispatch.models import Service

        return (
            Service.objects.filter(assignments__status="VIGENTE", assignments__driver__user_id=ctx.user.pk)
            .exclude(status="BORRADOR")
            .distinct()
        )

    def owner_user_id(self, obj):
        return None

    def is_deleted(self, obj):
        return False

    def serialize(self, obj) -> dict:
        from apps.dispatch.services import current_assignment

        a = current_assignment(obj)
        trip = obj.trips.order_by("-started_at").first()
        return {
            "id": str(obj.id),
            "reference": obj.reference,
            "customer": obj.customer.name,
            "scheduled_start": obj.scheduled_start.isoformat(),
            "scheduled_end": obj.scheduled_end.isoformat(),
            "passengers_count": obj.passengers_count,
            "notes": obj.notes,
            "status": obj.status,
            "version": obj.version,
            "vehicle": {
                "id": str(a.vehicle_id),
                "plate": a.vehicle.plate,
                "odometer_km": a.vehicle.odometer_km,
                "documents": _docs(a.vehicle),
            }
            if a
            else None,
            "driver_id": str(a.driver_id) if a else None,
            "odometer_start": trip.odometer_start if trip else None,
            "stops": [
                {"id": str(s.id), "sequence": s.sequence, "kind": s.kind, "address": s.address, "status": s.status}
                for s in obj.stops.order_by("sequence")
            ],
            "updated_at": obj.updated_at.isoformat(),
        }

    def apply(self, **kw):  # pragma: no cover - el teléfono no crea servicios
        raise SyncRejected("invalid_operation", "Los servicios se crean en el panel.")


class TransitionPayload(serializers.Serializer):
    service_id = serializers.UUIDField()
    to = serializers.ChoiceField(choices=["EN_CAMINO", "RECOGIDO", "FINALIZADO"])
    occurred_at = serializers.DateTimeField()
    odometer_km = serializers.IntegerField(min_value=0, max_value=9_999_999, required=False, allow_null=True)

    def validate_occurred_at(self, value):
        if value > timezone.now() + MAX_FUTURE_SKEW:
            raise serializers.ValidationError("La fecha está en el futuro. Revisa la hora del teléfono.")
        return value


class ServiceTransitionHandler(EntityHandler):
    """Avance del servicio registrado sin conexión. El servidor decide con la asignación VIGENTE."""

    def __init__(self):
        super().__init__(entity="service_transition", module="CORE", operations=("create",))

    def apply(self, *, operation, entity_id, payload, base_version, ctx):
        from apps.core.errors import BusinessError
        from apps.dispatch import services as dispatch
        from apps.dispatch.models import Service

        ser = TransitionPayload(data=payload)
        if not ser.is_valid():
            raise SyncRejected("validation_error", "Datos inválidos", _errors(serializers.ValidationError(ser.errors)))
        data = ser.validated_data
        service = Service.objects.filter(pk=data["service_id"]).first()
        if service is None:
            raise SyncRejected("not_found", "El servicio no existe.")
        view = ServiceHandler()
        assignment = dispatch.current_assignment(service)
        if not assignment or assignment.driver.user_id != ctx.user.pk:
            # Reasignado mientras el conductor estaba sin señal: el servidor manda y lo local queda para revisión.
            raise SyncConflict(
                view.serialize(service), service.version, "El servicio fue reasignado o cancelado mientras estabas sin conexión."
            )
        try:
            dispatch.transition(
                service,
                data["to"],
                actor=ctx.user,
                actor_roles=ctx.roles,
                occurred_at=data["occurred_at"],
                odometer_km=data.get("odometer_km"),
                source="app",
            )
        except BusinessError as exc:
            if exc.code == "invalid_transition":
                service.refresh_from_db()
                raise SyncConflict(view.serialize(service), service.version, str(exc.detail)) from None
            raise SyncRejected(exc.code, str(exc.detail)) from None
        service.refresh_from_db()
        return service

    def record_change(self, ctx, obj, op):
        """`dispatch.transition` ya registró el cambio del servicio para el pull."""

    def serialize(self, obj) -> dict:
        return ServiceHandler().serialize(obj)

    def visible_queryset(self, ctx):
        from apps.dispatch.models import Service

        return Service.objects.none()

    def owner_user_id(self, obj):
        return None


class InspectionItemPayload(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    ok = serializers.BooleanField()
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class InspectionPayload(serializers.Serializer):
    vehicle_id = serializers.UUIDField()
    service_id = serializers.UUIDField(required=False, allow_null=True)
    performed_at = serializers.DateTimeField()
    items = InspectionItemPayload(many=True)


class InspectionHandler(EntityHandler):
    def __init__(self):
        super().__init__(entity="inspection", module="INSPECTIONS", operations=("create",))

    def visible_queryset(self, ctx):
        from apps.inspections.models import Inspection

        return Inspection.objects.filter(driver__user_id=ctx.user.pk)

    def owner_user_id(self, obj):
        return obj.driver.user_id

    def is_deleted(self, obj):
        return False

    def serialize(self, obj) -> dict:
        return {
            "id": str(obj.id),
            "vehicle_id": str(obj.vehicle_id),
            "service_id": str(obj.service_id) if obj.service_id else None,
            "performed_at": obj.performed_at.isoformat(),
            "result": obj.result,
            "resolved": obj.resolved_at is not None,
            "version": obj.version,
            "items": [{"code": i.code, "label": i.label, "ok": i.ok, "critical": i.critical} for i in obj.items.all()],
        }

    def apply(self, *, operation, entity_id, payload, base_version, ctx):
        from apps.core.errors import BusinessError
        from apps.dispatch.models import Service
        from apps.fleet.models import Driver, Vehicle
        from apps.inspections import services as inspections
        from apps.inspections.models import Inspection

        if not can(ctx.roles, "inspection.record"):
            raise SyncRejected("permission_denied", "Solo el conductor registra inspecciones.")
        existing = Inspection.objects.filter(pk=entity_id).first()
        if existing:
            return existing
        ser = InspectionPayload(data=payload)
        if not ser.is_valid():
            raise SyncRejected("validation_error", "Datos inválidos", _errors(serializers.ValidationError(ser.errors)))
        data = ser.validated_data
        driver = Driver.objects.filter(user_id=ctx.user.pk, deleted_at__isnull=True).first()
        vehicle = Vehicle.objects.filter(pk=data["vehicle_id"], deleted_at__isnull=True).first()
        if driver is None or vehicle is None:
            raise SyncRejected("not_found", "Conductor o vehículo no encontrado en la empresa.")
        service = Service.objects.filter(pk=data.get("service_id")).first() if data.get("service_id") else None
        try:
            return inspections.record_inspection(
                tenant_id=ctx.tenant_id,
                vehicle=vehicle,
                driver=driver,
                items=[dict(i) for i in data["items"]],
                performed_at=data["performed_at"],
                service=service,
                inspection_id=entity_id,
                actor=ctx.user,
            )
        except BusinessError as exc:
            raise SyncRejected(exc.code, str(exc.detail)) from None


register(ServiceHandler())
register(ServiceTransitionHandler())
register(InspectionHandler())


# ----------------------------------------------------------------- Sprint 04


class FuelPayload(serializers.Serializer):
    fuel_type = serializers.ChoiceField(choices=["ACPM", "GASOLINA", "EXTRA", "GNV"])
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    unit = serializers.ChoiceField(choices=["GAL", "L"], default="GAL")
    odometer_km = serializers.IntegerField(min_value=0, max_value=9_999_999)
    full_tank = serializers.BooleanField(default=False)


class ExpensePayload(serializers.Serializer):
    vehicle_id = serializers.UUIDField()
    ai_job_id = serializers.UUIDField(required=False, allow_null=True)
    service_id = serializers.UUIDField(required=False, allow_null=True)
    category = serializers.CharField(max_length=20)
    amount_cop = serializers.IntegerField(min_value=1, max_value=50_000_000)
    occurred_at = serializers.DateTimeField()
    vendor_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    fuel = FuelPayload(required=False, allow_null=True)


class ExpenseHandler(EntityHandler):
    """Gasto creado o corregido sin conexión. Dinero: nunca gana la última escritura (conflicto a revisión)."""

    def __init__(self):
        super().__init__(entity="expense", module="CORE", operations=("create", "update"))

    def visible_queryset(self, ctx):
        from apps.expenses.models import Expense

        qs = Expense.objects.select_related("category", "vehicle").prefetch_related("attachments")
        if can(ctx.roles, "expenses.view_all"):
            return qs.filter(driver__user_id=ctx.user.pk) if ctx.roles <= {"DRIVER"} else qs
        return qs.filter(driver__user_id=ctx.user.pk)

    def owner_user_id(self, obj):
        return obj.driver.user_id

    def is_deleted(self, obj):
        return False

    def serialize(self, obj) -> dict:
        fuel = getattr(obj, "fuel", None)
        return {
            "id": str(obj.id),
            "vehicle_id": str(obj.vehicle_id),
            "vehicle_plate": obj.vehicle.plate,
            "service_id": str(obj.service_id) if obj.service_id else None,
            "category": obj.category.code,
            "category_name": obj.category.name,
            "amount_cop": obj.amount_cop,
            "occurred_at": obj.occurred_at.isoformat(),
            "vendor_name": obj.vendor_name,
            "notes": obj.notes,
            "status": obj.status,
            "status_reason": obj.status_reason,
            "source": obj.source,
            "possible_duplicate": obj.possible_duplicate_of_id is not None,
            "receipts": obj.attachments.count(),
            "settled": obj.settlement_lines.filter(active=True, settlement__status="CERRADA").exists(),
            "fuel": {
                "fuel_type": fuel.fuel_type,
                "quantity": str(fuel.quantity),
                "unit": fuel.unit,
                "odometer_km": fuel.odometer_km,
                "full_tank": fuel.full_tank,
            }
            if fuel
            else None,
            "version": obj.version,
        }

    def apply(self, *, operation, entity_id, payload, base_version, ctx):
        from apps.core.errors import BusinessError
        from apps.dispatch.models import Service
        from apps.expenses import services as money
        from apps.expenses.models import Expense, ExpenseCategory
        from apps.fleet.models import Driver, Vehicle

        if not can(ctx.roles, "expenses.create"):
            raise SyncRejected("permission_denied", "Tu rol no permite registrar gastos.")
        money.ensure_categories(ctx.tenant_id)
        existing = Expense.objects.filter(pk=entity_id).first()
        ser = ExpensePayload(data=payload, partial=operation == "update")
        if not ser.is_valid():
            raise SyncRejected("validation_error", "Datos inválidos", _errors(serializers.ValidationError(ser.errors)))
        data = ser.validated_data
        category = None
        if "category" in data:
            category = ExpenseCategory.objects.filter(code=data["category"], active=True).first()
            if category is None:
                raise SyncRejected("validation_error", "Categoría no válida.")
        try:
            if operation == "create":
                if existing:
                    return existing  # mismo id ya creado: reintento idempotente
                driver = Driver.objects.filter(user_id=ctx.user.pk, deleted_at__isnull=True).first()
                vehicle = Vehicle.objects.filter(pk=data["vehicle_id"], deleted_at__isnull=True).first()
                if driver is None or vehicle is None:
                    raise SyncRejected("not_found", "Conductor o vehículo no encontrado en la empresa.")
                service = Service.objects.filter(pk=data.get("service_id")).first() if data.get("service_id") else None
                fuel = dict(data["fuel"]) if data.get("fuel") else None
                expense = money.create_expense(
                    tenant_id=ctx.tenant_id,
                    actor=ctx.user,
                    actor_roles=ctx.roles,
                    driver=driver,
                    vehicle=vehicle,
                    category=category,
                    amount_cop=data["amount_cop"],
                    occurred_at=data["occurred_at"],
                    vendor_name=data.get("vendor_name", ""),
                    notes=data.get("notes", ""),
                    service=service,
                    fuel=fuel,
                    expense_id=entity_id,
                )
                if data.get("ai_job_id"):
                    from apps.ai.services import confirm

                    confirm(data["ai_job_id"], user=ctx.user, expense=expense)
                return expense
            if existing is None:
                raise SyncRejected("not_found", "El gasto no existe.")
            changes = {k: v for k, v in data.items() if k in ("amount_cop", "occurred_at", "vendor_name", "notes", "fuel")}
            if category:
                changes["category"] = category
            if changes.get("fuel"):
                changes["fuel"] = dict(changes["fuel"])
            return money.update_pending(existing, actor=ctx.user, base_version=base_version, changes=changes)
        except BusinessError as exc:
            if exc.code in ("version_conflict", "expense_not_editable") and existing is not None:
                existing.refresh_from_db()
                raise SyncConflict(self.serialize(existing), existing.version, str(exc.detail)) from None
            raise SyncRejected(exc.code, str(exc.detail)) from None


class AdvanceHandler(EntityHandler):
    """Solo lectura en el teléfono: el conductor ve la base (anticipos) que le entregaron para conocer su saldo."""

    def __init__(self):
        super().__init__(entity="advance", module="SETTLEMENTS", operations=())

    def visible_queryset(self, ctx):
        from apps.expenses.models import Advance

        return Advance.objects.filter(driver__user_id=ctx.user.pk)

    def owner_user_id(self, obj):
        return obj.driver.user_id

    def is_deleted(self, obj):
        return False

    def serialize(self, obj) -> dict:
        return {
            "id": str(obj.id),
            "amount_cop": obj.amount_cop,
            "delivered_at": obj.delivered_at.isoformat(),
            "status": obj.status,
            "version": obj.version,
        }

    def apply(self, **kw):  # pragma: no cover
        raise SyncRejected("invalid_operation", "Los anticipos se registran en el panel.")


register(ExpenseHandler())
register(AdvanceHandler())
