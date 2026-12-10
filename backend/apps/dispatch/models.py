"""Servicios, paradas, asignaciones y viajes (docs/01-producto.md, flujo operativo)."""

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Q

from apps.core.models import TenantScopedModel


class ServiceStatus(models.TextChoices):
    DRAFT = "BORRADOR", "Borrador"
    SCHEDULED = "PROGRAMADO", "Programado"
    ASSIGNED = "ASIGNADO", "Asignado"
    EN_ROUTE = "EN_CAMINO", "En camino"
    PICKED_UP = "RECOGIDO", "Recogido"
    FINISHED = "FINALIZADO", "Finalizado"
    CANCELLED = "CANCELADO", "Cancelado"


class Service(TenantScopedModel):
    customer = models.ForeignKey("fleet.Customer", on_delete=models.PROTECT, verbose_name="cliente")
    reference = models.CharField("referencia", max_length=60, blank=True, help_text="Código del cliente o de la reserva (opcional).")
    scheduled_start = models.DateTimeField("inicio programado")
    scheduled_end = models.DateTimeField("fin programado")
    passengers_count = models.PositiveSmallIntegerField(
        "pasajeros", default=1, help_text="Solo la cantidad: no se registran datos de pasajeros."
    )
    fare_cop = models.PositiveBigIntegerField("tarifa (COP)", default=0)
    # Facturación (10-dic-2026): solo Dueño y Administrador la ven o la cambian (permiso services.billing).
    invoiced = models.BooleanField("facturado", default=False)
    invoiced_at = models.DateTimeField("marcado como facturado", null=True, blank=True)
    # Recordatorios por correo 24 h y 3 h antes del inicio (se marcan al enviarse para no repetirlos).
    reminder_24h_sent_at = models.DateTimeField(null=True, blank=True)
    reminder_3h_sent_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField("indicaciones", max_length=500, blank=True)
    status = models.CharField("estado", max_length=12, choices=ServiceStatus.choices, default=ServiceStatus.DRAFT)
    cancel_reason = models.CharField("motivo de cancelación", max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "servicio"
        verbose_name_plural = "servicios"
        ordering = ["scheduled_start"]
        indexes = [models.Index(fields=["tenant", "status", "scheduled_start"], name="service_tenant_status_idx")]
        constraints = [models.CheckConstraint(condition=Q(scheduled_end__gt=F("scheduled_start")), name="service_end_after_start")]

    def __str__(self):
        return f"{self.reference or str(self.id)[:8]} · {self.scheduled_start:%Y-%m-%d %H:%M}"


class StopKind(models.TextChoices):
    PICKUP = "RECOGIDA", "Recogida"
    DROPOFF = "DESTINO", "Destino"
    WAYPOINT = "PARADA", "Parada"


class StopStatus(models.TextChoices):
    PENDING = "PENDIENTE", "Pendiente"
    ARRIVED = "LLEGADO", "Llegado"
    DONE = "COMPLETADO", "Completado"
    SKIPPED = "OMITIDO", "Omitido"


class Stop(TenantScopedModel):
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="stops")
    sequence = models.PositiveSmallIntegerField("orden")
    kind = models.CharField("tipo", max_length=10, choices=StopKind.choices)
    address = models.CharField("dirección", max_length=200)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    status = models.CharField("estado", max_length=10, choices=StopStatus.choices, default=StopStatus.PENDING)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "parada"
        verbose_name_plural = "paradas"
        ordering = ["sequence"]
        constraints = [models.UniqueConstraint(fields=["service", "sequence"], name="stop_service_sequence_uniq")]

    def __str__(self):
        return f"{self.sequence}. {self.address}"


class AssignmentStatus(models.TextChoices):
    CURRENT = "VIGENTE", "Vigente"
    REPLACED = "REEMPLAZADA", "Reemplazada"


class Assignment(TenantScopedModel):
    """Conductor y vehículo de un servicio. La BD impide solapes de horario (exclusión GiST)."""

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="assignments")
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="assignments")
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="assignments")
    period = DateTimeRangeField()
    status = models.CharField(max_length=12, choices=AssignmentStatus.choices, default=AssignmentStatus.CURRENT)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "asignación"
        verbose_name_plural = "asignaciones"
        constraints = [
            ExclusionConstraint(
                name="assignment_driver_no_overlap",
                expressions=[("driver", RangeOperators.EQUAL), ("period", RangeOperators.OVERLAPS)],
                condition=Q(status="VIGENTE"),
            ),
            ExclusionConstraint(
                name="assignment_vehicle_no_overlap",
                expressions=[("vehicle", RangeOperators.EQUAL), ("period", RangeOperators.OVERLAPS)],
                condition=Q(status="VIGENTE"),
            ),
            models.UniqueConstraint(fields=["service"], condition=Q(status="VIGENTE"), name="assignment_one_current_per_service"),
        ]


class TripStatus(models.TextChoices):
    OPEN = "ABIERTO", "Abierto"
    CLOSED = "CERRADO", "Cerrado"
    CORRECTED = "CORREGIDO", "Corregido"


class Trip(TenantScopedModel):
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="trips")
    assignment = models.ForeignKey(Assignment, on_delete=models.PROTECT, related_name="trips")
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    odometer_start = models.PositiveIntegerField()
    odometer_end = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=TripStatus.choices, default=TripStatus.OPEN)

    class Meta:
        verbose_name = "viaje"
        verbose_name_plural = "viajes"
        constraints = [
            models.CheckConstraint(
                condition=Q(odometer_end__isnull=True) | Q(odometer_end__gte=F("odometer_start")), name="trip_odometer_end_gte_start"
            ),
            models.UniqueConstraint(fields=["service"], condition=Q(status="ABIERTO"), name="trip_one_open_per_service"),
        ]


class ServiceEvent(TenantScopedModel):
    """Historial de transiciones del servicio (línea de tiempo y auditoría operativa)."""

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    occurred_at = models.DateTimeField()
    source = models.CharField(max_length=10, default="panel")  # panel | app | api
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["occurred_at", "created_at"]
