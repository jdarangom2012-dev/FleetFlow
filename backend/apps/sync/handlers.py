"""Manejadores de entidades sincronizables. Sprint 02: novedad (entidad piloto)."""

from __future__ import annotations

from datetime import timedelta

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
            return Incident.objects.create(id=entity_id, reported_by=ctx.user, **ser.validated_data)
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
                setattr(obj, k, v)
            obj.save()
            return obj
        if operation == "delete":
            obj.deleted_at = timezone.now()
            obj.save(update_fields=["deleted_at", "updated_at", "version"])
            return obj
        raise SyncRejected("invalid_operation", f"Operación no soportada: {operation}")


register(IncidentHandler())
