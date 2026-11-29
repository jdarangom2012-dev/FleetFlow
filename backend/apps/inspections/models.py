"""Inspección preoperacional (docs/01-producto.md). Un hallazgo crítico sin resolver impide salir."""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel

DEFAULT_ITEMS = [
    {"code": "LLANTAS", "label": "Llantas (estado y presión)", "critical_if_fail": True},
    {"code": "LUCES", "label": "Luces y direccionales", "critical_if_fail": False},
    {"code": "FRENOS", "label": "Frenos y freno de mano", "critical_if_fail": True},
    {"code": "FLUIDOS", "label": "Aceite, refrigerante y frenos", "critical_if_fail": False},
    {"code": "CINTURONES", "label": "Cinturones de seguridad", "critical_if_fail": True},
]


def default_items():
    return [dict(i) for i in DEFAULT_ITEMS]


class InspectionTemplate(TenantScopedModel):
    name = models.CharField("nombre", max_length=80, default="Preoperacional")
    items = models.JSONField("elementos", default=default_items)
    active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "plantilla de inspección"
        verbose_name_plural = "plantillas de inspección"


class InspectionResult(models.TextChoices):
    OK = "OK", "Sin hallazgos"
    FINDINGS = "HALLAZGOS", "Con hallazgos"
    CRITICAL = "CRITICA", "Hallazgo crítico"


class Inspection(TenantScopedModel):
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="inspections")
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="inspections")
    service = models.ForeignKey("dispatch.Service", on_delete=models.SET_NULL, null=True, blank=True, related_name="inspections")
    template_version = models.PositiveIntegerField(default=1)
    performed_at = models.DateTimeField("fecha")
    result = models.CharField("resultado", max_length=10, choices=InspectionResult.choices)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.CharField("resolución", max_length=300, blank=True)

    class Meta:
        verbose_name = "inspección"
        verbose_name_plural = "inspecciones"
        ordering = ["-performed_at"]

    @property
    def blocks_departure(self) -> bool:
        return self.result == InspectionResult.CRITICAL and self.resolved_at is None


class InspectionItem(TenantScopedModel):
    inspection = models.ForeignKey(Inspection, on_delete=models.CASCADE, related_name="items")
    code = models.CharField(max_length=20)
    label = models.CharField(max_length=80)
    ok = models.BooleanField()
    critical = models.BooleanField(default=False)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["inspection", "code"], name="inspection_item_code_uniq")]
