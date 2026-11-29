"""Sincronización offline-first (ADR-006, ADR-016)."""

from django.conf import settings
from django.db import models

from apps.core.ids import uuid7
from apps.core.models import TenantScopedModel


class Platform(models.TextChoices):
    ANDROID = "android", "Android"
    IOS = "ios", "iOS"
    WEB = "web", "Web"


class Device(TenantScopedModel):
    """Dispositivo de un usuario en una empresa. El backend solo conoce el último estado reportado."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="devices")
    platform = models.CharField(max_length=10, choices=Platform.choices)
    app_version = models.CharField(max_length=30, blank=True)
    model_name = models.CharField("modelo", max_length=80, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    reported_pending = models.PositiveIntegerField("pendientes reportados", default=0)
    reported_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "dispositivo"
        verbose_name_plural = "dispositivos"


class SyncResult(models.TextChoices):
    ACKED = "acked", "Aplicado"
    HELD = "held", "Retenido por suspensión"
    CONFLICT = "conflict", "Conflicto"
    REJECTED = "rejected", "Rechazado"


class SyncEvent(models.Model):
    """Registro idempotente de cada evento recibido: UNIQUE(tenant, event_id)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+")
    event_id = models.UUIDField()
    device = models.ForeignKey(Device, on_delete=models.PROTECT, null=True, related_name="+")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    entity = models.CharField(max_length=40)
    entity_id = models.UUIDField()
    operation = models.CharField(max_length=12)
    base_version = models.PositiveIntegerField(null=True)
    schema_version = models.PositiveSmallIntegerField(default=1)
    occurred_at = models.DateTimeField()
    payload = models.JSONField()
    payload_hash = models.CharField(max_length=64)
    result = models.CharField(max_length=10, choices=SyncResult.choices)
    result_body = models.JSONField(default=dict)
    received_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tenant", "event_id"], name="sync_event_tenant_event_uniq")]
        indexes = [models.Index(fields=["tenant", "result", "received_at"], name="sync_event_result_idx")]

    def __str__(self):
        return f"{self.entity}:{self.operation} {self.result}"


class ChangeLog(models.Model):
    """Base del pull incremental: una fila por cambio aplicado (incluye tombstones)."""

    seq = models.BigAutoField(primary_key=True)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+")
    entity = models.CharField(max_length=40)
    entity_id = models.UUIDField()
    version = models.PositiveIntegerField()
    op = models.CharField(max_length=8)  # upsert | delete
    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+", help_text="Para filtrar lo que ve un conductor."
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["tenant", "seq"], name="changelog_tenant_seq_idx")]

    def __str__(self):
        return f"{self.seq} {self.entity}:{self.op}"
