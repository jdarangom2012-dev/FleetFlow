"""API de voz y lectura de facturas (Sprint 09)."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.ai import services as ai
from apps.ai.models import AIJob, JobKind
from apps.core.errors import BusinessError

from .base import TenantAPIView


class JobSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=JobKind.choices)
    sha256 = serializers.RegexField(r"^[0-9a-fA-F]{64}$")
    captured_at = serializers.DateTimeField()
    consent = serializers.BooleanField()
    file = serializers.FileField()

    def validate_captured_at(self, value):
        if value > timezone.now() + timedelta(hours=24):
            raise serializers.ValidationError("La fecha está en el futuro. Revisa la hora del teléfono.")
        return value


def payload(job: AIJob) -> dict:
    return {
        "id": str(job.pk),
        "kind": job.kind,
        "status": job.status,
        "text": job.text,
        "result": job.result,
        "error_code": job.error_code,
    }


class JobsView(TenantAPIView):
    action_perms = {"POST": "ai.capture"}
    parser_classes = [MultiPartParser]

    @extend_schema(request=JobSerializer, summary="Enviar un audio o una factura para proponer un gasto (idempotente)")
    def post(self, request):
        ser = JobSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        if d["file"].size > settings.MAX_ATTACHMENT_BYTES:
            raise BusinessError(status_code=413, code="file_too_large", title="El archivo supera 10 MB.")
        job = ai.create_job(
            tenant_id=request.tenant_id,
            user=request.user,
            job_id=d["job_id"],
            kind=d["kind"],
            data=d["file"].read(),
            sha256=d["sha256"],
            captured_at=d["captured_at"],
            consent=d["consent"],
            request=request,
        )
        job.refresh_from_db()
        return Response(payload(job), status=status.HTTP_202_ACCEPTED)


def _own(request, pk) -> AIJob:
    job = AIJob.objects.filter(pk=pk, created_by=request.user).first()
    if job is None:
        raise NotFound()  # ajeno o de otra empresa: no se revela
    return job


class JobView(TenantAPIView):
    action_perms = {"GET": "ai.capture"}

    @extend_schema(summary="Estado y propuesta de un trabajo propio")
    def get(self, request, pk):
        return Response(payload(_own(request, pk)))


class JobDiscardView(TenantAPIView):
    action_perms = {"POST": "ai.capture"}

    @extend_schema(request=None, summary="Descartar un trabajo propio y borrar su archivo")
    def post(self, request, pk):
        return Response(payload(ai.discard(_own(request, pk))))
