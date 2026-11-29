"""API de sincronización y dispositivos (contrato: docs/sprint-00/03-contratos-api.md §3)."""

from django.core import signing
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError
from apps.sync import services as sync
from apps.sync.models import Device, Platform

from .base import TenantAPIView


class SyncAPIView(TenantAPIView):
    """La sincronización funciona también con la empresa suspendida (los eventos quedan retenidos)."""

    allow_writes_when_suspended = True

    def ctx(self, request, device=None):
        return sync.SyncContext(tenant_id=request.tenant_id, user=request.user, roles=request.roles, device=device)


class DeviceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField()
    platform = serializers.ChoiceField(choices=Platform.choices)

    class Meta:
        model = Device
        fields = ["id", "platform", "app_version", "model_name", "last_sync_at", "reported_pending", "reported_at", "revoked_at"]
        read_only_fields = ["last_sync_at", "reported_pending", "reported_at", "revoked_at"]


class DeviceRegisterView(SyncAPIView):
    action_perms = {"POST": "sync.use"}

    @extend_schema(request=DeviceSerializer, responses=DeviceSerializer, summary="Registrar este dispositivo (idempotente por id)")
    def post(self, request):
        ser = DeviceSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        device = Device.objects.filter(pk=data["id"]).first()
        if device is not None and device.user_id != request.user.pk:
            raise BusinessError(status_code=409, code="device_conflict", title="Ese identificador de dispositivo ya está en uso.")
        if device is not None and device.revoked_at:
            raise BusinessError(status_code=403, code="device_revoked", title="Este dispositivo fue revocado. Pide ayuda al administrador.")
        if device is None:
            device = Device.objects.create(
                id=data["id"],
                user=request.user,
                platform=data["platform"],
                app_version=data.get("app_version", ""),
                model_name=data.get("model_name", ""),
            )
            audit.record(
                category=Category.AUTH,
                action="Dispositivo registrado",
                request=request,
                tenant_id=request.tenant_id,
                scope=Scope.TENANT,
                obj=device,
            )
        else:
            device.app_version = data.get("app_version", device.app_version)
            device.last_seen_at = timezone.now()
            device.save(update_fields=["app_version", "last_seen_at", "updated_at", "version"])
        return Response(DeviceSerializer(device).data, status=status.HTTP_200_OK)


class DeviceListView(SyncAPIView):
    action_perms = {"GET": "devices.view"}

    def get(self, request):
        return Response(DeviceSerializer(Device.objects.order_by("-last_sync_at"), many=True).data)


class DeviceRevokeView(SyncAPIView):
    action_perms = {"POST": "devices.revoke"}

    def post(self, request, pk):
        device = Device.objects.filter(pk=pk).first()
        if device is None:
            raise NotFound()
        if device.revoked_at is None:
            device.revoked_at = timezone.now()
            device.save(update_fields=["revoked_at", "updated_at", "version"])
            audit.record(
                category=Category.PERMISSION,
                action="Dispositivo revocado",
                request=request,
                tenant_id=request.tenant_id,
                scope=Scope.TENANT,
                obj=device,
            )
        return Response(DeviceSerializer(device).data)


def _device_for(request, device_id) -> Device:
    device = Device.objects.filter(pk=device_id, user=request.user).first()
    if device is None:
        raise BusinessError(status_code=409, code="device_not_registered", title="Registra el dispositivo antes de sincronizar.")
    if device.revoked_at:
        raise BusinessError(status_code=403, code="device_revoked", title="Este dispositivo fue revocado. Pide ayuda al administrador.")
    return device


class PushSerializer(serializers.Serializer):
    device_id = serializers.UUIDField()
    pending_count = serializers.IntegerField(min_value=0, required=False)
    events = serializers.ListField(child=serializers.DictField(), max_length=sync.MAX_PUSH_EVENTS)


class SyncPushView(SyncAPIView):
    action_perms = {"POST": "sync.use"}

    @extend_schema(request=PushSerializer, summary="Enviar lote del outbox (resultado individual por evento)")
    def post(self, request):
        ser = PushSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        device = _device_for(request, ser.validated_data["device_id"])
        if "pending_count" in ser.validated_data:
            Device.objects.filter(pk=device.pk).update(reported_pending=ser.validated_data["pending_count"], reported_at=timezone.now())
        results = sync.push(self.ctx(request, device), ser.validated_data["events"])
        return Response({"results": results})


class ResultsSerializer(serializers.Serializer):
    event_ids = serializers.ListField(child=serializers.UUIDField(), max_length=sync.MAX_PULL)


class SyncResultsView(SyncAPIView):
    action_perms = {"POST": "sync.use"}

    @extend_schema(request=ResultsSerializer, summary="Estado actual de eventos enviados (retenidos)")
    def post(self, request):
        ser = ResultsSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        return Response({"results": sync.event_results(self.ctx(request), [str(i) for i in ser.validated_data["event_ids"]])})


class SyncPullView(SyncAPIView):
    action_perms = {"GET": "sync.use"}

    @extend_schema(summary="Cambios incrementales desde un cursor opaco")
    def get(self, request):
        try:
            limit = int(request.query_params.get("limit", sync.MAX_PULL))
            return Response(sync.pull(self.ctx(request), request.query_params.get("cursor"), limit))
        except (signing.BadSignature, ValueError):
            raise BusinessError(
                status_code=400, code="invalid_cursor", title="Cursor no válido: vuelve a descargar los datos (bootstrap)."
            ) from None


class SyncBootstrapView(SyncAPIView):
    action_perms = {"GET": "sync.use"}

    @extend_schema(summary="Descarga inicial paginada con cursor consistente")
    def get(self, request):
        try:
            return Response(sync.bootstrap(self.ctx(request), request.query_params.get("page")))
        except signing.BadSignature:
            raise BusinessError(status_code=400, code="invalid_cursor", title="Token de página no válido.") from None
