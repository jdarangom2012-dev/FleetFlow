"""Trabajos de IA: voz y lectura de facturas (Sprint 09, ADR-028). Producen una propuesta; nunca un gasto."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TenantScopedModel


class JobKind(models.TextChoices):
    VOICE = "VOZ", "Voz"
    OCR = "OCR", "Factura"


class JobStatus(models.TextChoices):
    PENDING = "PENDIENTE", "Pendiente"
    PROCESSING = "PROCESANDO", "Procesando"
    READY = "LISTO", "Listo para revisar"
    FAILED = "FALLIDO", "No se pudo leer"
    QUOTA = "SIN_CUOTA", "Cuota agotada"
    CONFIRMED = "CONFIRMADO", "Confirmado"
    DISCARDED = "DESCARTADO", "Descartado"


FINAL = (JobStatus.CONFIRMED, JobStatus.DISCARDED)


class AIJob(TenantScopedModel):
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField("tipo", max_length=4, choices=JobKind.choices)
    status = models.CharField("estado", max_length=12, choices=JobStatus.choices, default=JobStatus.PENDING)
    captured_at = models.DateTimeField("capturado")
    object_key = models.CharField(max_length=300, blank=True)
    sha256 = models.CharField(max_length=64)
    mime = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    provider = models.CharField("motor", max_length=40, blank=True)
    seconds = models.PositiveIntegerField("segundos de audio", null=True, blank=True)
    text = models.TextField("texto", blank=True)
    result = models.JSONField("propuesta", null=True, blank=True)
    error_code = models.CharField(max_length=40, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    expense = models.ForeignKey("expenses.Expense", on_delete=models.PROTECT, null=True, blank=True, related_name="ai_jobs")

    class Meta:
        verbose_name = "trabajo de IA"
        verbose_name_plural = "trabajos de IA"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["tenant", "status", "created_at"], name="aijob_status_idx")]
        constraints = [
            models.CheckConstraint(condition=~Q(status="CONFIRMADO") | Q(expense__isnull=False), name="aijob_confirmed_has_expense"),
            models.UniqueConstraint(fields=["expense"], condition=Q(expense__isnull=False), name="aijob_one_per_expense"),
        ]
