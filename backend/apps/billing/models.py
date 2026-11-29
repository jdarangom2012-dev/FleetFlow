"""Cobro interno, descuentos, promociones y cuotas (ADR-024, docs/06-modelo-comercial-licenciamiento.md).

Es un registro administrativo: NO es facturación electrónica DIAN ni cobra por pasarela.
Dinero en pesos enteros; porcentajes en Decimal con redondeo al peso una vez por periodo.
"""

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Func, Q
from django.utils import timezone

from apps.core.ids import uuid7
from apps.core.models import TimestampedModel

PERCENT = [MinValueValidator(0), MaxValueValidator(100)]


class DiscountKind(models.TextChoices):
    VOLUME = "VOLUMEN", "Por volumen (marginal por tramo)"
    CUSTOM = "PERSONALIZADO", "Personalizado para una empresa"


class DiscountRule(TimestampedModel):
    """Regla de descuento. Nace inactiva: no se aplica a ningún cobro hasta que el superadministrador la active."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    name = models.CharField("nombre", max_length=80)
    kind = models.CharField("tipo", max_length=14, choices=DiscountKind.choices)
    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="empresa",
        help_text="Solo para descuentos personalizados.",
    )
    plan = models.ForeignKey(
        "licensing.Plan",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="plan",
        help_text="Vacío: aplica a todos los planes.",
    )
    percent = models.DecimalField(
        "porcentaje",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=PERCENT,
        help_text="Solo para personalizados. Los de volumen usan tramos.",
    )
    valid_from = models.DateField("vigente desde", default=timezone.localdate)
    valid_to = models.DateField("vigente hasta", null=True, blank=True)
    priority = models.PositiveSmallIntegerField("prioridad", default=0, help_text="Si varias reglas aplican, gana la de mayor prioridad.")
    active = models.BooleanField("activo", default=False, editable=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="+", verbose_name="aprobó"
    )

    class Meta:
        verbose_name = "descuento"
        verbose_name_plural = "descuentos"
        ordering = ["-active", "kind", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.kind == DiscountKind.CUSTOM and (self.tenant_id is None or self.percent is None):
            raise ValidationError("Un descuento personalizado exige empresa y porcentaje.")
        if self.kind == DiscountKind.VOLUME and self.tenant_id is not None:
            raise ValidationError({"tenant": "El descuento por volumen no se asigna a una empresa."})
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValidationError({"valid_to": "Debe ser posterior al inicio."})


class DiscountTier(models.Model):
    """Tramo marginal: el porcentaje se aplica solo a los vehículos que caen dentro del tramo."""

    rule = models.ForeignKey(DiscountRule, on_delete=models.CASCADE, related_name="tiers")
    min_vehicles = models.PositiveIntegerField("desde (vehículo n.º)", validators=[MinValueValidator(1)])
    max_vehicles = models.PositiveIntegerField("hasta", null=True, blank=True, help_text="Vacío: sin tope.")
    percent = models.DecimalField("porcentaje", max_digits=5, decimal_places=2, validators=PERCENT)

    class Meta:
        verbose_name = "tramo"
        verbose_name_plural = "tramos"
        ordering = ["min_vehicles"]
        constraints = [
            ExclusionConstraint(
                name="billing_tier_no_overlap",
                expressions=[
                    (Func("min_vehicles", "max_vehicles", models.Value("[]"), function="int4range"), RangeOperators.OVERLAPS),
                    ("rule", RangeOperators.EQUAL),
                ],
            ),
            models.CheckConstraint(
                condition=Q(max_vehicles__isnull=True) | Q(max_vehicles__gte=F("min_vehicles")), name="billing_tier_range"
            ),
            models.CheckConstraint(condition=Q(percent__gte=0) & Q(percent__lte=100), name="billing_tier_percent"),
        ]

    def __str__(self):
        return f"{self.min_vehicles}–{self.max_vehicles or '∞'}: {self.percent} %"


class PromotionKind(models.TextChoices):
    FREE = "MESES_GRATIS", "Meses gratis"
    PERCENT = "PORCENTAJE", "Porcentaje"
    FIXED = "PRECIO_FIJO", "Precio fijo por vehículo"


class Promotion(TimestampedModel):
    """Beneficio temporal que asigna NautilusTech. No hay cupones públicos (no existe autorregistro)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    code = models.CharField("código", max_length=30, unique=True)
    description = models.CharField("descripción", max_length=200)
    kind = models.CharField("tipo", max_length=14, choices=PromotionKind.choices)
    value = models.DecimalField(
        "valor",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="Porcentaje (0–100) o precio por vehículo en COP. No se usa en meses gratis.",
        default=0,
    )
    active = models.BooleanField("activa", default=False, editable=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="+", verbose_name="aprobó"
    )

    class Meta:
        verbose_name = "promoción"
        verbose_name_plural = "promociones"
        ordering = ["-active", "code"]

    def __str__(self):
        return f"{self.code} · {self.description}"

    def clean(self):
        if self.kind == PromotionKind.PERCENT and self.value > 100:
            raise ValidationError({"value": "El porcentaje no puede superar 100."})
        if self.kind == PromotionKind.FIXED and (self.value <= 0 or self.value != int(self.value)):
            raise ValidationError({"value": "Escribe un precio en pesos enteros mayor que cero."})


class PromotionAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+", verbose_name="empresa", editable=False)
    subscription = models.ForeignKey(
        "licensing.Subscription", on_delete=models.PROTECT, related_name="promotions", verbose_name="suscripción"
    )
    promotion = models.ForeignKey(Promotion, on_delete=models.PROTECT, related_name="assignments", verbose_name="promoción")
    starts_on = models.DateField("desde")
    ends_on = models.DateField("hasta")
    reason = models.CharField("motivo", max_length=300)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, editable=False, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "promoción asignada"
        verbose_name_plural = "promociones asignadas"
        ordering = ["-starts_on"]
        constraints = [models.CheckConstraint(condition=Q(ends_on__gte=F("starts_on")), name="billing_promo_dates")]

    def __str__(self):
        return f"{self.subscription_id} · {self.promotion_id}"


class PeriodStatus(models.TextChoices):
    ISSUED = "EMITIDO", "Emitido"
    PARTIAL = "PARCIAL", "Pago parcial"
    PAID = "PAGADO", "Pagado"
    VOID = "ANULADO", "Anulado"


class BillingPeriod(models.Model):
    """Estado de cuenta interno de un mes. Copia inmutable de precio, cupos y beneficio (trigger en BD)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+", verbose_name="empresa")
    subscription = models.ForeignKey("licensing.Subscription", on_delete=models.PROTECT, related_name="periods", verbose_name="suscripción")
    period_start = models.DateField("desde")
    period_end = models.DateField("hasta")
    plan_code = models.CharField("plan", max_length=20)
    unit_price_cop = models.PositiveBigIntegerField("precio por vehículo")
    vehicles_billed = models.PositiveIntegerField("vehículos contratados")
    gross_cop = models.PositiveBigIntegerField("bruto")
    discount_cop = models.PositiveBigIntegerField("descuento", default=0)
    net_cop = models.PositiveBigIntegerField("neto antes de impuestos")
    benefit_label = models.CharField("beneficio aplicado", max_length=120, blank=True)
    discount_rule = models.ForeignKey(DiscountRule, on_delete=models.PROTECT, null=True, related_name="+")
    promotion = models.ForeignKey(Promotion, on_delete=models.PROTECT, null=True, related_name="+")
    status = models.CharField("estado", max_length=10, choices=PeriodStatus.choices, default=PeriodStatus.ISSUED)
    due_date = models.DateField("vence")
    issued_at = models.DateTimeField("emitido", auto_now_add=True)
    void_reason = models.CharField("motivo de anulación", max_length=300, blank=True)

    class Meta:
        verbose_name = "periodo de cobro"
        verbose_name_plural = "periodos de cobro"
        ordering = ["-period_start"]
        constraints = [
            models.UniqueConstraint(fields=["subscription", "period_start"], condition=~Q(status="ANULADO"), name="billing_period_once"),
            models.CheckConstraint(condition=Q(net_cop=F("gross_cop") - F("discount_cop")), name="billing_period_net"),
            models.CheckConstraint(condition=Q(period_end__gte=F("period_start")), name="billing_period_dates"),
        ]

    def __str__(self):
        return f"{self.tenant} · {self.period_start:%d/%m/%Y}"


class PaymentMethod(models.TextChoices):
    TRANSFER = "TRANSFERENCIA", "Transferencia"
    DEPOSIT = "CONSIGNACION", "Consignación"
    CASH = "EFECTIVO", "Efectivo"
    OTHER = "OTRO", "Otro"


class Payment(models.Model):
    """Pago registrado a mano por NautilusTech. Se anula con motivo; nunca se borra."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+", editable=False)
    period = models.ForeignKey(BillingPeriod, on_delete=models.PROTECT, related_name="payments", verbose_name="periodo")
    amount_cop = models.PositiveBigIntegerField("monto (COP)", validators=[MinValueValidator(1)])
    paid_at = models.DateField("fecha de pago", default=timezone.localdate)
    method = models.CharField("método", max_length=14, choices=PaymentMethod.choices)
    reference = models.CharField(
        "referencia", max_length=80, help_text="Número de transacción o recibo. Evita registrar dos veces el mismo pago."
    )
    note = models.CharField("nota", max_length=200, blank=True)
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, editable=False, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField("anulado", null=True, blank=True, editable=False)
    void_reason = models.CharField("motivo de anulación", max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "pago"
        verbose_name_plural = "pagos"
        ordering = ["-paid_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["period", "reference"], condition=Q(voided_at__isnull=True), name="billing_payment_once"),
            models.CheckConstraint(condition=Q(amount_cop__gt=0), name="billing_payment_positive"),
        ]

    def __str__(self):
        return f"{self.reference} · {self.amount_cop}"


class Metric(models.TextChoices):
    VOICE = "IA_VOZ_MIN", "Minutos de voz"
    OCR = "IA_OCR_PAGINAS", "Páginas de facturas (OCR)"
    ASSISTANT = "IA_ASISTENTE", "Consultas al asistente"
    MAPS = "MAPAS_CARGAS", "Cargas de mapa web"
    ROUTES = "RUTAS_SOLICITUDES", "Rutas sugeridas"


class OnExceed(models.TextChoices):
    BLOCK = "BLOQUEAR", "Bloquear"
    WARN = "AVISAR", "Solo avisar"


class UsageQuota(TimestampedModel):
    """Cuota mensual por plan. Sin cuota definida no hay límite. Valores pendientes de dimensionar."""

    plan = models.ForeignKey("licensing.Plan", on_delete=models.PROTECT, related_name="quotas", verbose_name="plan")
    metric = models.CharField("métrica", max_length=20, choices=Metric.choices)
    limit_per_vehicle = models.PositiveIntegerField("límite por vehículo al mes", help_text="Se multiplica por los vehículos contratados.")
    on_exceed = models.CharField("al agotarse", max_length=10, choices=OnExceed.choices, default=OnExceed.BLOCK)

    class Meta:
        verbose_name = "cuota"
        verbose_name_plural = "cuotas"
        constraints = [models.UniqueConstraint(fields=["plan", "metric"], name="billing_quota_uniq")]

    def __str__(self):
        return f"{self.plan_id} · {self.get_metric_display()}"


class UsageRecord(models.Model):
    """Consumo de servicios externos. Solo inserción e idempotente por trabajo y métrica."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+", verbose_name="empresa")
    metric = models.CharField("métrica", max_length=20, choices=Metric.choices)
    quantity = models.PositiveIntegerField("cantidad")
    estimated_cost_cop = models.PositiveBigIntegerField("costo estimado", default=0)
    provider = models.CharField("proveedor", max_length=40, blank=True)
    ref = models.CharField("referencia", max_length=80)
    at = models.DateTimeField("fecha", default=timezone.now)

    class Meta:
        verbose_name = "consumo"
        verbose_name_plural = "consumos"
        ordering = ["-at"]
        constraints = [models.UniqueConstraint(fields=["tenant", "metric", "ref"], name="billing_usage_once")]
        indexes = [models.Index(fields=["tenant", "metric", "at"], name="billing_usage_idx")]

    def __str__(self):
        return f"{self.metric} · {self.quantity}"
