"""Mantenimiento preventivo por km o por fecha, y órdenes de trabajo (Sprint 08, ADR-027)."""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TenantScopedModel


class MaintenancePlan(TenantScopedModel):
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="maintenance_plans")
    name = models.CharField("trabajo", max_length=80)
    every_km = models.PositiveIntegerField(
        "cada (km)", null=True, blank=True, validators=[MinValueValidator(100), MaxValueValidator(500_000)]
    )
    every_days = models.PositiveIntegerField(
        "cada (días)", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(3650)]
    )
    last_km = models.PositiveIntegerField("último (km)")
    last_date = models.DateField("último (fecha)")
    alert_km = models.PositiveIntegerField("avisar faltando (km)", default=500)
    alert_days = models.PositiveIntegerField("avisar faltando (días)", default=15)
    active = models.BooleanField("activo", default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "plan de mantenimiento"
        verbose_name_plural = "planes de mantenimiento"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(every_km__gte=100) | Q(every_days__gte=1), name="maintenance_plan_interval"),
            models.UniqueConstraint(fields=["vehicle", "name"], condition=Q(active=True), name="maintenance_plan_active_name"),
        ]

    def __str__(self):
        return f"{self.name} · {self.vehicle.plate}"


class OrderKind(models.TextChoices):
    PREVENTIVE = "PREVENTIVO", "Preventivo"
    CORRECTIVE = "CORRECTIVO", "Correctivo"


class OrderStatus(models.TextChoices):
    PLANNED = "PROGRAMADA", "Programada"
    IN_PROGRESS = "EN_CURSO", "En curso"
    CLOSED = "CERRADA", "Cerrada"
    CANCELLED = "CANCELADA", "Cancelada"


OPEN_STATUSES = (OrderStatus.PLANNED, OrderStatus.IN_PROGRESS)


class MaintenanceOrder(TenantScopedModel):
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="maintenance_orders")
    plan = models.ForeignKey(MaintenancePlan, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    incident = models.ForeignKey("incidents.Incident", on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    kind = models.CharField("tipo", max_length=10, choices=OrderKind.choices)
    title = models.CharField("trabajo", max_length=120)
    status = models.CharField("estado", max_length=10, choices=OrderStatus.choices, default=OrderStatus.PLANNED)
    due_date = models.DateField("fecha programada", null=True, blank=True)
    workshop = models.CharField("taller", max_length=120, blank=True)
    vehicle_unavailable = models.BooleanField("deja el vehículo en taller", default=True)
    put_in_workshop = models.BooleanField(default=False)  # la orden cambió el estado del vehículo y debe devolverlo
    odometer_km = models.PositiveIntegerField("odómetro al cerrar (km)", null=True, blank=True)
    cost_cop = models.PositiveBigIntegerField("costo (COP)", null=True, blank=True)
    notes = models.CharField("notas", max_length=500, blank=True)
    cancel_reason = models.CharField("motivo de cancelación", max_length=300, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "orden de mantenimiento"
        verbose_name_plural = "órdenes de mantenimiento"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan"],
                condition=Q(status__in=["PROGRAMADA", "EN_CURSO"], plan__isnull=False),
                name="maintenance_order_one_open_per_plan",
            ),
            models.CheckConstraint(
                condition=~Q(status="CERRADA") | Q(odometer_km__isnull=False, closed_at__isnull=False),
                name="maintenance_order_closed_complete",
            ),
        ]

    def __str__(self):
        return f"{self.title} · {self.vehicle.plate}"
