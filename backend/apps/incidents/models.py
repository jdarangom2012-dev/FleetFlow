"""Novedad (incidente) — entidad piloto de la sincronización offline (Sprint 02).

Versión mínima: el conductor la reporta sin conexión; la gestión web completa llega en el Sprint 08.
"""

from django.conf import settings
from django.db import models

from apps.core.models import TenantScopedModel


class IncidentType(models.TextChoices):
    MECHANICAL = "MECANICA", "Falla mecánica"
    ACCIDENT = "ACCIDENTE", "Accidente"
    ROAD = "VIA", "Problema en la vía"
    PASSENGER = "PASAJERO", "Novedad con pasajero"
    OTHER = "OTRA", "Otra"


class Severity(models.TextChoices):
    LOW = "BAJA", "Baja"
    MEDIUM = "MEDIA", "Media"
    HIGH = "ALTA", "Alta"
    CRITICAL = "CRITICA", "Crítica"


class IncidentStatus(models.TextChoices):
    OPEN = "ABIERTA", "Abierta"
    IN_PROGRESS = "EN_GESTION", "En gestión"
    CLOSED = "CERRADA", "Cerrada"


class Incident(TenantScopedModel):
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    type = models.CharField("tipo", max_length=12, choices=IncidentType.choices)
    severity = models.CharField("gravedad", max_length=8, choices=Severity.choices, default=Severity.MEDIUM)
    description = models.CharField("descripción", max_length=1000)
    occurred_at = models.DateTimeField("fecha original", help_text="Hora en que ocurrió, según el dispositivo.")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    status = models.CharField("estado", max_length=12, choices=IncidentStatus.choices, default=IncidentStatus.OPEN)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "novedad"
        verbose_name_plural = "novedades"
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["tenant", "-occurred_at"], name="incident_tenant_occurred_idx")]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(latitude__isnull=True) & models.Q(longitude__isnull=True))
                | (models.Q(latitude__gte=-90, latitude__lte=90) & models.Q(longitude__gte=-180, longitude__lte=180)),
                name="incident_valid_coordinates",
            )
        ]

    def __str__(self):
        return f"{self.get_type_display()} · {self.occurred_at:%Y-%m-%d %H:%M}"
