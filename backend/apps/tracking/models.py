"""Posiciones, geocercas y alertas (ADR-026). La geografía (PostGIS) la calculan columnas y triggers de la base.

Privacidad: solo se guardan posiciones de un viaje del propio conductor. GPS del teléfono: no es un rastreador
antirrobo ni se usa para sanciones automáticas.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TenantManager, TenantScopedModel


class GPSPoint(models.Model):
    """Tabla particionada por mes. Se inserta por lotes en SQL; aquí solo se consulta."""

    pk = models.CompositePrimaryKey("captured_at", "id")
    id = models.UUIDField()
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.DO_NOTHING, related_name="+")
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.DO_NOTHING, related_name="+")
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.DO_NOTHING, related_name="+")
    device_id = models.UUIDField(null=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy_m = models.FloatField()
    speed_kmh = models.FloatField(null=True)
    heading = models.FloatField(null=True)
    low_accuracy = models.BooleanField(default=False)
    captured_at = models.DateTimeField()
    received_at = models.DateTimeField()

    objects = TenantManager()

    class Meta:
        db_table = "tracking_gpspoint"

    def __str__(self):
        return f"{self.vehicle_id} · {self.captured_at}"


class LatestPosition(TenantScopedModel):
    """Última posición por hora de captura, no de llegada. También guarda el estado de la alerta de velocidad."""

    vehicle = models.OneToOneField("fleet.Vehicle", on_delete=models.CASCADE, related_name="latest_position")
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.CASCADE, related_name="+")
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy_m = models.FloatField()
    speed_kmh = models.FloatField(null=True)
    heading = models.FloatField(null=True)
    captured_at = models.DateTimeField()
    over_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "última posición"


class GeofenceKind(models.TextChoices):
    CIRCLE = "CIRCULO", "Círculo"
    POLYGON = "POLIGONO", "Polígono"


class Geofence(TenantScopedModel):
    name = models.CharField("nombre", max_length=80)
    kind = models.CharField("forma", max_length=10, choices=GeofenceKind.choices, default=GeofenceKind.CIRCLE)
    latitude = models.DecimalField("latitud", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("longitud", max_digits=9, decimal_places=6, null=True, blank=True)
    radius_m = models.PositiveIntegerField(
        "radio (m)",
        null=True,
        blank=True,
        validators=[MinValueValidator(50), MaxValueValidator(50_000)],
        help_text="Entre 50 y 50.000 metros.",
    )
    ring = models.JSONField("vértices", null=True, blank=True, help_text="Lista de [longitud, latitud].")
    speed_limit_kmh = models.PositiveSmallIntegerField(
        "límite de velocidad (km/h)",
        null=True,
        blank=True,
        validators=[MinValueValidator(5), MaxValueValidator(200)],
        help_text="Opcional. Dentro de la zona se usa el menor entre este y el de la empresa.",
    )
    active = models.BooleanField("activa", default=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "geocerca"
        verbose_name_plural = "geocercas"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind="CIRCULO", latitude__isnull=False, longitude__isnull=False, radius_m__gte=50, radius_m__lte=50_000)
                | Q(kind="POLIGONO", ring__isnull=False),
                name="geofence_shape",
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        if self.kind == GeofenceKind.CIRCLE:
            if self.latitude is None or self.longitude is None or not self.radius_m:
                raise ValidationError("Marca el centro en el mapa y escribe el radio.")
            if not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
                raise ValidationError("Las coordenadas no son válidas.")
            return
        ring = self.ring
        if not isinstance(ring, list) or not 3 <= len(ring) <= 100:
            raise ValidationError("Un polígono necesita entre 3 y 100 puntos.")
        for p in ring:
            ok = isinstance(p, list) and len(p) == 2 and all(isinstance(v, int | float) and not isinstance(v, bool) for v in p)
            if not ok or not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90):
                raise ValidationError("Un punto del polígono no es válido.")


class GeofenceState(TenantScopedModel):
    """Estado con histéresis por (geocerca, vehículo): dos puntos seguidos confirman el cambio."""

    geofence = models.ForeignKey(Geofence, on_delete=models.CASCADE, related_name="+")
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="+")
    inside = models.BooleanField()
    pending = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["geofence", "vehicle"], name="geofence_state_uniq")]


class GeofenceEventKind(models.TextChoices):
    ENTER = "ENTRADA", "Entrada"
    EXIT = "SALIDA", "Salida"


class GeofenceEvent(TenantScopedModel):
    geofence = models.ForeignKey(Geofence, on_delete=models.PROTECT, related_name="events")
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="+")
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField("tipo", max_length=8, choices=GeofenceEventKind.choices)
    at = models.DateTimeField("fecha")

    class Meta:
        ordering = ["-at"]
        constraints = [models.UniqueConstraint(fields=["geofence", "vehicle", "kind", "at"], name="geofence_event_once")]


class SpeedAlert(TenantScopedModel):
    """Exceso sostenido de velocidad. Informativo: nunca genera sanciones automáticas."""

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="+")
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="+")
    trip = models.ForeignKey("dispatch.Trip", on_delete=models.PROTECT, related_name="+")
    geofence = models.ForeignKey(Geofence, on_delete=models.PROTECT, null=True, related_name="+")
    limit_kmh = models.PositiveSmallIntegerField("límite")
    max_kmh = models.FloatField("velocidad máxima")
    started_at = models.DateTimeField("inicio")
    last_at = models.DateTimeField()
    ended_at = models.DateTimeField("fin", null=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [models.UniqueConstraint(fields=["vehicle"], condition=Q(ended_at__isnull=True), name="speed_alert_one_open")]
