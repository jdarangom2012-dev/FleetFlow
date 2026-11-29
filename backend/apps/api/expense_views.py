"""Comprobantes (Sprint 04): carga a través del backend con verificación, descarga con permisos."""

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.accounts.permissions import can
from apps.expenses import services as money
from apps.expenses.models import Attachment, Expense

from .base import TenantAPIView


class UploadSerializer(serializers.Serializer):
    attachment_id = serializers.UUIDField()
    expense_id = serializers.UUIDField()
    sha256 = serializers.RegexField(r"^[0-9a-fA-F]{64}$")
    file = serializers.FileField()


def _expense_for(request, expense_id) -> Expense:
    exp = Expense.objects.select_related("driver").filter(pk=expense_id).first()
    if exp is None:
        raise NotFound()
    if not can(request.roles, "expenses.view_all") and exp.driver.user_id != request.user.pk:
        raise NotFound()  # otro conductor o empresa: no se revela que existe
    return exp


class AttachmentUploadView(TenantAPIView):
    action_perms = {"POST": "expenses.create"}
    parser_classes = [MultiPartParser]
    allow_writes_when_suspended = False

    @extend_schema(request=UploadSerializer, summary="Cargar comprobante (idempotente por SHA-256 y por id)")
    def post(self, request):
        ser = UploadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        exp = _expense_for(request, d["expense_id"])
        if exp.driver.user_id != request.user.pk and not can(request.roles, "expenses.approve"):
            raise PermissionDenied("Solo el conductor del gasto o el área financiera cargan comprobantes.")
        f = d["file"]
        if f.size > settings.MAX_ATTACHMENT_BYTES:
            from apps.core.errors import BusinessError

            raise BusinessError(status_code=413, code="file_too_large", title="El comprobante supera 10 MB.")
        att = money.store_attachment(
            expense=exp,
            data=f.read(),
            declared_sha256=d["sha256"],
            actor=request.user,
            attachment_id=d["attachment_id"],
            max_bytes=settings.MAX_ATTACHMENT_BYTES,
            request=request,
        )
        money._changelog(exp, "expense")
        return Response(
            {"id": str(att.id), "sha256": att.sha256, "mime": att.mime, "size": att.size, "status": att.status},
            status=status.HTTP_201_CREATED,
        )


class AttachmentDownloadView(TenantAPIView):
    # Cualquier rol de la empresa; `_expense_for` limita: el conductor solo sus gastos, otros roles según la matriz.
    action_perms = {"GET": "sync.use"}

    def get(self, request, pk):
        att = Attachment.objects.select_related("expense__driver").filter(pk=pk).first()
        if att is None:
            raise NotFound()
        _expense_for(request, att.expense_id)
        return FileResponse(default_storage.open(att.object_key, "rb"), content_type=att.mime)
