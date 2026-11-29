from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Func, Q
from django.utils import timezone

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
    SETTLEMENTS = "SETTLEMENTS", "Anticipos y liquidaciones"
    REPORTS_ADVANCED = "REPORTS_ADVANCED", "Reportes avanzados"
    ANOMALIES = "ANOMALIES", "Anomalías y recomendaciones"
    SMART_REPORTS = "SMART_REPORTS", "Reportes inteligentes"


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
    sort_order = models.PositiveSmallIntegerField("orden", default=0, help_text="De menor a mayor plan.")
    trial_days = models.PositiveSmallIntegerField("días de prueba", default=30, help_text="Duración de la prueba gratuita. Configurable.")
    grace_days = models.PositiveSmallIntegerField(
        "días de gracia", default=10, help_text="Días en que la empresa opera normalmente después de vencer un pago."
    )
    payment_due_days = models.PositiveSmallIntegerField(
        "días para pagar", default=5, help_text="Plazo desde el inicio de cada periodo hasta su vencimiento."
    )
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
        ordering = ["sort_order", "code"]

    def __str__(self):
        return self.name


class PlanPrice(models.Model):
    """Versión de precio por vehículo. Nunca se edita: cambiar el precio crea otra versión (doc 06 §3)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="prices", verbose_name="plan")
    price_per_vehicle_cop = models.PositiveBigIntegerField(
        "precio por vehículo (COP/mes)", help_text="Antes de impuestos, en pesos enteros."
    )
    valid_from = models.DateField("vigente desde", help_text="Hoy o una fecha futura. Cierra la versión anterior el día previo.")
    valid_to = models.DateField("vigente hasta", null=True, blank=True, editable=False)
    reason = models.CharField("motivo", max_length=300, help_text="Obligatorio. Queda en la auditoría.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, editable=False, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "versión de precio"
        verbose_name_plural = "versiones de precio"
        ordering = ["plan__sort_order", "-valid_from"]
        constraints = [
            models.CheckConstraint(condition=Q(price_per_vehicle_cop__gt=0), name="licensing_planprice_positive"),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=models.F("valid_from")), name="licensing_planprice_dates"
            ),
            ExclusionConstraint(
                name="licensing_planprice_no_overlap",
                expressions=[
                    (
                        Func("valid_from", "valid_to", models.Value("[]"), function="daterange"),
                        RangeOperators.OVERLAPS,
                    ),
                    ("plan", RangeOperators.EQUAL),
                ],
            ),
        ]

    def __str__(self):
        return f"{self.plan_id} · {self.price_per_vehicle_cop} desde {self.valid_from}"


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
    PAST_DUE = "PENDIENTE_PAGO", "Pago pendiente"
    EXPIRED = "VENCIDA", "Vencida"
    SUSPENDED = "SUSPENDIDA", "Suspendida"
    CANCELLED = "CANCELADA", "Cancelada"


OPERATIVE_STATUSES = (SubscriptionStatus.TRIAL, SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)


class PriceSource(models.TextChoices):
    LIST = "LISTA", "Precio de lista"
    SPECIAL = "ESPECIAL", "Precio especial autorizado"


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
        max_length=16,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.TRIAL,
        help_text="Ningún estado borra información. Pago pendiente opera normal; vencida o suspendida queda en solo lectura.",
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
        help_text="Opcional. Al pasar esta fecha la suscripción queda VENCIDA (solo lectura), sin borrar datos.",
    )
    unit_price_cop = models.PositiveBigIntegerField(
        "precio por vehículo (COP/mes)",
        null=True,
        blank=True,
        help_text="Vacío o de lista: se toma el precio vigente del plan al contratar y se respeta hasta la renovación.",
    )
    price_source = models.CharField(
        "origen del precio",
        max_length=10,
        choices=PriceSource.choices,
        default=PriceSource.LIST,
        help_text="ESPECIAL: precio pactado con la empresa y autorizado por NautilusTech.",
    )
    trial_ends_at = models.DateField(
        "fin de la prueba", null=True, blank=True, help_text="Solo en PRUEBA. Si no se convierte, la suscripción queda VENCIDA."
    )
    grace_days = models.PositiveSmallIntegerField(
        "días de gracia", null=True, blank=True, help_text="Vacío: usa los del plan. Días de operación normal tras vencer un pago."
    )
    billing_starts_at = models.DateField(
        "inicio de cobro",
        null=True,
        blank=True,
        help_text="Primer día cobrado. Se fija al pasar a ACTIVA; los periodos son mensuales.",
    )
    status_before_suspension = models.CharField(max_length=16, blank=True, editable=False)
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

    @property
    def effective_grace_days(self) -> int:
        return self.plan.grace_days if self.grace_days is None else self.grace_days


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


class ModuleWithdrawal(models.Model):
    """Cuándo dejó de tener una empresa un módulo. Permite decidir qué hacer con lo capturado sin red (ADR-024)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+")
    module = models.ForeignKey(Module, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "retiro de módulo"
        verbose_name_plural = "retiros de módulos"
        ordering = ["-at"]
        indexes = [models.Index(fields=["tenant", "module", "-at"], name="licensing_withdrawal_idx")]

    def __str__(self):
        return f"{self.tenant_id} · {self.module_id}"
