"""Documentos con vencimiento de vehículos y conductores (Sprint 08, ADR-027).

El sistema avisa según la fecha escrita por la empresa; no valida la vigencia legal ante ninguna entidad.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TenantScopedModel


class DocumentType(models.TextChoices):
    SOAT = "SOAT", "SOAT"
    RTM = "RTM", "Revisión técnico-mecánica"
    OPERATION = "TARJETA", "Tarjeta de operación"
    POLICY = "POLIZA", "Póliza"
    LICENSE = "LICENCIA", "Licencia de conducción"
    OTHER = "OTRO", "Otro"


VEHICLE_ONLY = {DocumentType.SOAT, DocumentType.RTM, DocumentType.OPERATION, DocumentType.POLICY}
DRIVER_ONLY = {DocumentType.LICENSE}


class DocumentStatus(models.TextChoices):
    CURRENT = "VIGENTE", "Actual"
    REPLACED = "REEMPLAZADO", "Reemplazado"
    VOIDED = "ANULADO", "Anulado"


class Document(TenantScopedModel):
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, null=True, blank=True, related_name="documents")
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, null=True, blank=True, related_name="documents")
    type = models.CharField("tipo", max_length=10, choices=DocumentType.choices)
    name = models.CharField("nombre", max_length=80, blank=True)
    number = models.CharField("número", max_length=40, blank=True)
    expires_at = models.DateField("vence el")
    notes = models.CharField("notas", max_length=300, blank=True)
    status = models.CharField("estado", max_length=12, choices=DocumentStatus.choices, default=DocumentStatus.CURRENT)
    replaces = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    void_reason = models.CharField("motivo de anulación", max_length=300, blank=True)
    object_key = models.CharField(max_length=300, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    mime = models.CharField(max_length=40, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "documento"
        verbose_name_plural = "documentos"
        ordering = ["expires_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(vehicle__isnull=False, driver__isnull=True) | Q(vehicle__isnull=True, driver__isnull=False),
                name="document_one_subject",
            ),
            models.CheckConstraint(
                condition=Q(type="OTRO") | Q(type="LICENCIA", driver__isnull=False) | (~Q(type="LICENCIA") & Q(vehicle__isnull=False)),
                name="document_type_matches_subject",
            ),
            models.UniqueConstraint(
                fields=["vehicle", "type"],
                condition=Q(status="VIGENTE", vehicle__isnull=False) & ~Q(type="OTRO"),
                name="document_vehicle_current",
            ),
            models.UniqueConstraint(
                fields=["driver", "type"],
                condition=Q(status="VIGENTE", driver__isnull=False) & ~Q(type="OTRO"),
                name="document_driver_current",
            ),
        ]
        indexes = [models.Index(fields=["tenant", "status", "expires_at"], name="document_expiry_idx")]

    def __str__(self):
        return f"{self.label} · {self.subject}"

    @property
    def label(self) -> str:
        return self.name or self.get_type_display()

    @property
    def subject(self):
        return self.vehicle or self.driver
