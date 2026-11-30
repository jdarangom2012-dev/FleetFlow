"""Rastreo por API: recepción de lotes del teléfono, última posición, historial y ticket de tiempo real."""

from uuid import UUID

from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError
from apps.fleet.models import Vehicle
from apps.sync.models import Device
from apps.tracking import realtime, services
from apps.tracking.models import Geofence

from .base import TenantAPIView


class BatchSerializer(serializers.Serializer):
    device_id = serializers.UUIDField()
    points = serializers.ListField(child=serializers.JSONField(), max_length=services.MAX_BATCH)


class BatchView(TenantAPIView):
    required_module = "GPS"
    action_perms = {"POST": "tracking.send"}

    @extend_schema(request=BatchSerializer, summary="Enviar posiciones de los propios viajes (hasta 500, idempotente por id)")
    def post(self, request):
        ser = BatchSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        device = Device.objects.filter(pk=d["device_id"], user_id=request.user.pk).first()
        if device is None or device.revoked_at is not None:
            raise BusinessError(status_code=403, code="device_revoked", title="Este dispositivo no está autorizado.")
        out = services.ingest(tenant_id=request.tenant_id, user=request.user, device_id=device.pk, raw_points=d["points"])
        return Response(out)


class LatestView(TenantAPIView):
    required_module = "GPS"
    action_perms = {"GET": "tracking.view"}

    @extend_schema(summary="Última posición de cada vehículo")
    def get(self, request):
        return Response({"vehicles": services.latest()})


class HistoryView(TenantAPIView):
    required_module = "GPS"
    action_perms = {"GET": "tracking.view"}

    @extend_schema(
        parameters=[OpenApiParameter("vehicle", str), OpenApiParameter("from", str), OpenApiParameter("to", str)],
        summary="Recorrido de un vehículo (hasta dos días). La consulta queda auditada",
    )
    def get(self, request):
        try:
            vid = UUID(request.query_params.get("vehicle", ""))
            since, until = (parse_datetime(request.query_params.get(k, "")) for k in ("from", "to"))
        except ValueError:
            vid = since = until = None
        if vid is None or since is None or until is None or since.tzinfo is None or until.tzinfo is None:
            raise BusinessError(status_code=422, code="invalid_filter", title="Indica vehículo, desde y hasta con zona horaria.")
        vehicle = Vehicle.objects.filter(pk=vid).first()
        if vehicle is None:
            raise BusinessError(status_code=404, code="not_found", title="Vehículo no encontrado.")
        data = services.history(vehicle_id=vehicle.pk, since=since, until=until)
        audit.record(
            category=Category.DATA,
            action="Historial de recorrido consultado",
            request=request,
            tenant_id=request.tenant_id,
            scope=Scope.TENANT,
            obj=vehicle,
            changes={"desde": since.isoformat(), "hasta": until.isoformat(), "posiciones": data["points"]},
        )
        return Response(data)


class TicketView(TenantAPIView):
    required_module = "GPS"
    action_perms = {"POST": "tracking.view"}
    allow_writes_when_suspended = True  # solo lectura

    @extend_schema(request=None, summary="Ticket de un solo uso (60 s) para WS /ws/fleet")
    def post(self, request):
        return Response({"ticket": realtime.issue_ticket(request.user, request.tenant_id), "expires_in": realtime.TICKET_TTL})


class GeofenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Geofence
        fields = ["id", "name", "kind", "latitude", "longitude", "radius_m", "ring", "speed_limit_kmh", "active"]


class GeofencesView(TenantAPIView):
    required_module = "GEOFENCES"
    action_perms = {"GET": "tracking.view"}

    @extend_schema(responses=GeofenceSerializer(many=True), summary="Geocercas de la empresa")
    def get(self, request):
        return Response(GeofenceSerializer(Geofence.objects.filter(deleted_at__isnull=True), many=True).data)
