"""API de documentos, mantenimiento e incidentes (Sprint 08)."""

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounts.permissions import can
from apps.core.errors import BusinessError
from apps.documents import services as docs
from apps.documents.models import Document, DocumentStatus
from apps.incidents import services as incidents
from apps.incidents.models import Incident, IncidentPhoto
from apps.maintenance import services as maint

from .base import TenantAPIView


class DocumentsView(TenantAPIView):
    action_perms = {"GET": "documents.view"}
    required_module = "DOCUMENTS"

    @extend_schema(summary="Documentos actuales con su estado")
    def get(self, request):
        day, days = docs.today(request.tenant_id), docs.alert_days(request.tenant_id)
        return Response(
            {
                "results": [
                    {
                        "id": str(d.pk),
                        "type": d.type,
                        "label": d.label,
                        "subject": {"kind": "vehicle" if d.vehicle_id else "driver", "name": str(d.subject)},
                        "expires_at": d.expires_at.isoformat(),
                        "state": docs.state(d.expires_at, day, days)["code"],
                        "has_file": bool(d.object_key),
                    }
                    for d in Document.objects.filter(status=DocumentStatus.CURRENT)
                    .select_related("vehicle", "driver")
                    .order_by("expires_at")
                ]
            }
        )


class MaintenanceView(TenantAPIView):
    action_perms = {"GET": "maintenance.view"}
    required_module = "MAINTENANCE"

    @extend_schema(summary="Planes de mantenimiento con su estado")
    def get(self, request):
        return Response(
            {
                "results": [
                    {
                        "id": str(r["plan"].pk),
                        "vehicle": r["plan"].vehicle.plate,
                        "name": r["plan"].name,
                        "state": r["code"],
                        "next_km": r["next_km"],
                        "next_date": r["next_date"].isoformat() if r["next_date"] else None,
                        "open_order": str(r["order"].pk) if r["order"] else None,
                    }
                    for r in maint.plans_with_state(request.tenant_id)
                ]
            }
        )


class PhotoUploadSerializer(serializers.Serializer):
    photo_id = serializers.UUIDField()
    incident_id = serializers.UUIDField()
    sha256 = serializers.RegexField(r"^[0-9a-fA-F]{64}$")
    file = serializers.FileField()


class IncidentPhotoUploadView(TenantAPIView):
    action_perms = {"POST": "incident.report"}
    parser_classes = [MultiPartParser]

    @extend_schema(request=PhotoUploadSerializer, summary="Cargar foto de incidente (idempotente)")
    def post(self, request):
        ser = PhotoUploadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        inc = Incident.objects.filter(pk=d["incident_id"], deleted_at__isnull=True).first()
        # Solo agrega fotos quien lo reportó o quien lo gestiona.
        if inc is None or not (inc.reported_by_id == request.user.pk or can(request.roles, "incident.manage")):
            raise NotFound()
        if d["file"].size > settings.MAX_ATTACHMENT_BYTES:
            raise BusinessError(status_code=413, code="file_too_large", title="La foto supera 10 MB.")
        p = incidents.add_photo(
            inc, actor=request.user, data=d["file"].read(), declared_sha256=d["sha256"], photo_id=d["photo_id"], request=request
        )
        return Response({"id": str(p.pk), "sha256": p.sha256, "mime": p.mime, "size": p.size}, status=status.HTTP_201_CREATED)


class IncidentPhotoView(TenantAPIView):
    action_perms = {"GET": "sync.use"}

    @extend_schema(summary="Descargar foto de incidente")
    def get(self, request, pk):
        p = IncidentPhoto.objects.select_related("incident").filter(pk=pk).first()
        if p is None or not incidents.visible_to(p.incident, request.user, request.roles):
            raise NotFound()
        return FileResponse(default_storage.open(p.object_key, "rb"), content_type=p.mime)
