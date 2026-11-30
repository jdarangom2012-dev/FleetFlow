from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from apps.core.ids import uuid7
from apps.core.models import TimestampedModel


def default_alert_days():
    return [30, 15, 7]


class Tenant(TimestampedModel):
    """Empresa cliente. Solo el Superadministrador la crea (consola Jazzmin).

    El estado operativo vive en `licensing.Subscription`.
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    name = models.CharField("nombre", max_length=200, help_text="Razón social o nombre comercial. Ejemplo: Transportes Ejemplo S.A.S.")
    nit = models.CharField(
        "NIT",
        max_length=20,
        blank=True,
        null=True,
        unique=True,
        help_text="Identificación tributaria (opcional). Debe ser única si se informa.",
    )
    timezone = models.CharField(
        "zona horaria",
        max_length=64,
        default="America/Bogota",
        help_text="Se usa para mostrar fechas y calcular vencimientos. Los datos se guardan en UTC.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "empresa"
        verbose_name_plural = "empresas"
        ordering = ["name"]

    def __str__(self):
        return self.name


class CostAllocation(models.TextChoices):
    KM = "KM", "Por kilómetros recorridos"
    SERVICE = "SERVICIO", "Por cantidad de viajes"


class TenantSettings(models.Model):
    """Configuración operativa de la empresa (valores propuestos en docs/02-arquitectura.md)."""

    tenant = models.OneToOneField(Tenant, on_delete=models.CASCADE, primary_key=True, related_name="settings")
    doc_alert_days = models.JSONField("días de alerta de documentos", default=default_alert_days)
    gps_moving_seconds = models.PositiveIntegerField("GPS en movimiento (s)", default=30)
    gps_stopped_seconds = models.PositiveIntegerField("GPS detenido (s)", default=120)
    offline_login_hours = models.PositiveIntegerField("ventana de acceso sin conexión (h)", default=72)
    gps_retention_days = models.PositiveIntegerField("retención GPS detallado (días)", default=90)
    audio_retention_days = models.PositiveIntegerField("retención de audio (días)", default=7)
    double_control = models.BooleanField("doble control en liquidaciones", default=False)
    finance_margin_for_admin = models.BooleanField("el Administrador ve el margen", default=False)
    cost_allocation_method = models.CharField(
        "reparto de gastos del vehículo", max_length=10, choices=CostAllocation.choices, default=CostAllocation.KM
    )
    emergency_name = models.CharField("contacto de emergencia", max_length=80, blank=True)
    emergency_phone = models.CharField(
        "teléfono de emergencia",
        max_length=20,
        blank=True,
        validators=[RegexValidator(r"^\+?[0-9 ]{3,19}$", "Escribe solo números, espacios y un + inicial.")],
    )
    speed_limit_kmh = models.PositiveSmallIntegerField(
        "límite de velocidad (km/h)", null=True, blank=True, default=80, validators=[MinValueValidator(5), MaxValueValidator(200)]
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "configuración de empresa"
        verbose_name_plural = "configuraciones de empresa"

    def __str__(self):
        return f"Configuración de {self.tenant_id}"
