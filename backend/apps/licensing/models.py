from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.ids import uuid7
from apps.core.models import TimestampedModel


class ModuleCode(models.TextChoices):
    CORE = "CORE", "Núcleo"
    INSPECTIONS = "INSPECTIONS", "Inspecciones"
    DOCUMENTS = "DOCUMENTS", "Documentos y alertas"
    REPORTS = "REPORTS", "Dashboard y reportes"
    GPS = "GPS", "GPS e historial"
    GEOFENCES = "GEOFENCES", "Geocercas"
    MAINTENANCE = "MAINTENANCE", "Mantenimiento preventivo"
    PASSENGER_LINK = "PASSENGER_LINK", "Enlace a pasajero"
    VOICE = "VOICE", "Gastos por voz"
    OCR = "OCR", "Lectura de facturas (OCR)"
    ASSISTANT = "ASSISTANT", "Asistente administrativo"


class Module(models.Model):
    code = models.CharField("código", max_length=20, primary_key=True, choices=ModuleCode.choices)
    name = models.CharField("nombre", max_length=80)
    description = models.CharField("descripción", max_length=300, blank=True)

    class Meta:
        verbose_name = "módulo"
        verbose_name_plural = "módulos"
        ordering = ["code"]

    def __str__(self):
        return self.name


class PlanStatus(models.TextChoices):
    ACTIVE = "ACTIVO", "Activo"
    RETIRED = "RETIRADO", "Retirado"


class Plan(TimestampedModel):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    code = models.CharField("código", max_length=20, unique=True)
    name = models.CharField("nombre", max_length=60)
    price_per_vehicle_cop = models.PositiveBigIntegerField(
        "precio propuesto por vehículo (COP/mes)",
        help_text="Valor pendiente de validación comercial; no se usa para cobrar hasta su aprobación.",
    )
    min_monthly_cop = models.PositiveBigIntegerField("mínimo mensual propuesto (COP)", default=25000)
    ai_monthly_quota = models.PositiveIntegerField("cuota mensual de IA por vehículo", default=0)
    status = models.CharField(
        "estado",
        max_length=10,
        choices=PlanStatus.choices,
        default=PlanStatus.ACTIVE,
        help_text="Un plan retirado no se asigna a empresas nuevas; las existentes lo conservan.",
    )
    modules = models.ManyToManyField(
        Module,
        through="PlanModule",
        verbose_name="módulos",
        help_text="Funcionalidades que se habilitan para las empresas con este plan. El backend las valida en cada operación.",
    )

    class Meta:
        verbose_name = "plan"
        verbose_name_plural = "planes"
        ordering = ["price_per_vehicle_cop"]

    def __str__(self):
        return self.name


class PlanModule(models.Model):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE)
    module = models.ForeignKey(Module, on_delete=models.PROTECT)

    class Meta:
        verbose_name = "módulo del plan"
        verbose_name_plural = "módulos del plan"
        constraints = [models.UniqueConstraint(fields=["plan", "module"], name="licensing_planmodule_uniq")]

    def __str__(self):
        return f"{self.plan_id} · {self.module_id}"


class SubscriptionStatus(models.TextChoices):
    TRIAL = "PRUEBA", "Prueba"
    ACTIVE = "ACTIVA", "Activa"
    SUSPENDED = "SUSPENDIDA", "Suspendida"
    CANCELLED = "CANCELADA", "Cancelada"


OPERATIVE_STATUSES = (SubscriptionStatus.TRIAL, SubscriptionStatus.ACTIVE)


class Subscription(TimestampedModel):
    """Suscripción vigente de una empresa. Solo el Superadministrador la modifica."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="subscriptions", verbose_name="empresa")
    plan = models.ForeignKey(
        Plan,
        on_delete=models.PROTECT,
        verbose_name="plan",
        help_text="Define los módulos disponibles. El cambio aplica de inmediato y queda auditado.",
    )
    status = models.CharField(
        "estado",
        max_length=10,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.TRIAL,
        help_text="PRUEBA, ACTIVA, SUSPENDIDA o CANCELADA. Ningún estado borra información.",
    )
    max_vehicles = models.PositiveIntegerField(
        "máximo de vehículos",
        help_text="Licencias contratadas. Si es menor que el uso actual, no se desactiva ningún vehículo: se bloquean nuevas altas.",
    )
    starts_at = models.DateField("inicio de vigencia", help_text="Fecha desde la que la suscripción es válida.")
    ends_at = models.DateField(
        "fin de vigencia",
        null=True,
        blank=True,
        help_text="Al vencer, la suscripción pasa a SUSPENDIDA automáticamente con motivo «vencimiento».",
    )
    suspended_at = models.DateTimeField("suspendida desde", null=True, blank=True, editable=False)
    suspension_reason = models.CharField("motivo de suspensión", max_length=300, blank=True, editable=False)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        verbose_name = "suscripción"
        verbose_name_plural = "suscripciones y licencias"
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"], condition=~Q(status="CANCELADA"), name="licensing_subscription_one_current_per_tenant"
            ),
            models.CheckConstraint(
                condition=Q(ends_at__isnull=True) | Q(ends_at__gt=models.F("starts_at")), name="licensing_subscription_dates"
            ),
        ]

    def __str__(self):
        return f"{self.tenant} · {self.plan} · {self.get_status_display()}"

    def clean(self):
        if self.ends_at and self.starts_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "El fin de vigencia debe ser posterior al inicio."})
        if self.plan_id and self._state.adding and self.plan.status != PlanStatus.ACTIVE:
            raise ValidationError({"plan": "No se puede asignar un plan retirado."})

    @property
    def is_operative(self) -> bool:
        return self.status in OPERATIVE_STATUSES


class SubscriptionChange(models.Model):
    """Historial append-only de cambios de suscripción (requisito 9 de CLAUDE.md)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="changes")
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+")
    field = models.CharField("campo", max_length=40)
    old_value = models.CharField("valor anterior", max_length=200, blank=True)
    new_value = models.CharField("valor nuevo", max_length=200, blank=True)
    reason = models.CharField("motivo", max_length=300)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True)
    at = models.DateTimeField("fecha", auto_now_add=True)

    class Meta:
        verbose_name = "cambio de suscripción"
        verbose_name_plural = "historial de suscripciones"
        ordering = ["-at"]

    def __str__(self):
        return f"{self.field}: {self.old_value} → {self.new_value}"
