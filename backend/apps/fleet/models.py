"""Maestros de flota: vehículos (sujetos a licencia), conductores, clientes y centros de costo."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper

from apps.core.models import TenantScopedModel


class VehicleType(models.TextChoices):
    VAN = "VAN", "Van"
    MICROBUS = "MICROBUS", "Microbús"
    BUS = "BUS", "Bus"
    CAR = "AUTOMOVIL", "Automóvil"
    SUV = "CAMIONETA", "Camioneta"
    OTHER = "OTRO", "Otro"


class VehicleStatus(models.TextChoices):
    ACTIVE = "ACTIVO", "Activo"
    WORKSHOP = "TALLER", "En taller"
    INACTIVE = "INACTIVO", "Inactivo"


LICENSED_STATUSES = (VehicleStatus.ACTIVE, VehicleStatus.WORKSHOP)


class CostCenter(TenantScopedModel):
    code = models.CharField("código", max_length=20)
    name = models.CharField("nombre", max_length=120)

    class Meta:
        verbose_name = "centro de costo"
        verbose_name_plural = "centros de costo"
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="fleet_costcenter_tenant_code_uniq")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Vehicle(TenantScopedModel):
    """Ocupa licencia si no está eliminado y está ACTIVO o en TALLER (ADR-014)."""

    plate = models.CharField("placa", max_length=10, help_text="Placa sin espacios. Ejemplo: ABC123. Única en la empresa.")
    type = models.CharField("tipo", max_length=12, choices=VehicleType.choices)
    brand_model = models.CharField("marca y línea", max_length=80, blank=True)
    capacity = models.PositiveSmallIntegerField("capacidad (pasajeros)")
    odometer_km = models.PositiveIntegerField("odómetro (km)", default=0, help_text="Lectura actual del tablero.")
    status = models.CharField("estado", max_length=10, choices=VehicleStatus.choices, default=VehicleStatus.ACTIVE)
    cost_center = models.ForeignKey(CostCenter, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="centro de costo")
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "vehículo"
        verbose_name_plural = "vehículos"
        ordering = ["plate"]
        constraints = [
            models.UniqueConstraint(Upper("plate"), "tenant", condition=Q(deleted_at__isnull=True), name="fleet_vehicle_tenant_plate_uniq"),
            models.CheckConstraint(condition=Q(capacity__gt=0), name="fleet_vehicle_capacity_positive"),
        ]

    def __str__(self):
        return self.plate

    @property
    def uses_license(self) -> bool:
        return self.deleted_at is None and self.status in LICENSED_STATUSES


class PersonStatus(models.TextChoices):
    ACTIVE = "ACTIVO", "Activo"
    INACTIVE = "INACTIVO", "Inactivo"


class Driver(TenantScopedModel):
    """Conductor. Datos mínimos: no se guarda el documento completo."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Cuenta con la que usa la app. Debe tener el rol Conductor en la empresa.",
    )
    full_name = models.CharField("nombre completo", max_length=150)
    document_last4 = models.CharField("últimos 4 dígitos del documento", max_length=4, blank=True)
    phone = models.CharField("teléfono", max_length=20, blank=True)
    license_category = models.CharField("categoría de licencia", max_length=4, blank=True, help_text="Ejemplo: C1, C2.")
    license_expiry = models.DateField("vencimiento de la licencia", null=True, blank=True)
    status = models.CharField("estado", max_length=10, choices=PersonStatus.choices, default=PersonStatus.ACTIVE)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "conductor"
        verbose_name_plural = "conductores"
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user"], condition=Q(user__isnull=False, deleted_at__isnull=True), name="fleet_driver_tenant_user_uniq"
            )
        ]

    def __str__(self):
        return self.full_name


class Customer(TenantScopedModel):
    name = models.CharField("nombre", max_length=150)
    contact_name = models.CharField("contacto", max_length=150, blank=True)
    phone = models.CharField("teléfono", max_length=20, blank=True)
    email = models.EmailField("correo", blank=True)
    nit = models.CharField("NIT", max_length=20, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["name"]

    def __str__(self):
        return self.name
