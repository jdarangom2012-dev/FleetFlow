"""Gastos, comprobantes, anticipos y liquidaciones (docs/01-producto.md, Finanzas)."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import TenantScopedModel


class ExpenseCategory(TenantScopedModel):
    code = models.CharField("código", max_length=20)
    name = models.CharField("nombre", max_length=60)
    requires_receipt = models.BooleanField("exige comprobante", default=False)
    receipt_required_over_cop = models.PositiveBigIntegerField(
        "comprobante desde (COP)", default=0, help_text="0 = siempre que «exige comprobante» esté activo."
    )
    is_fuel = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "categoría de gasto"
        verbose_name_plural = "categorías de gasto"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="expense_category_tenant_code_uniq")]

    def __str__(self):
        return self.name


DEFAULT_CATEGORIES = [
    ("COMBUSTIBLE", "Combustible", True, 0, True),
    ("PEAJE", "Peajes", False, 0, False),
    ("ALIMENTACION", "Alimentación", False, 0, False),
    ("PARQUEADERO", "Parqueadero", False, 0, False),
    ("HOSPEDAJE", "Hospedaje", True, 0, False),
    ("LAVADO", "Lavado", False, 0, False),
    ("LUBRICANTES", "Lubricantes", True, 0, False),
    ("REPUESTOS", "Repuestos", True, 0, False),
    ("OTROS", "Otros", True, 50000, False),
]


class Vendor(TenantScopedModel):
    name = models.CharField("nombre", max_length=120)
    nit = models.CharField("NIT", max_length=20, blank=True)

    class Meta:
        verbose_name = "proveedor"
        verbose_name_plural = "proveedores"

    def __str__(self):
        return self.name


class ExpenseStatus(models.TextChoices):
    PENDING = "PENDIENTE", "Pendiente"
    APPROVED = "APROBADO", "Aprobado"
    REJECTED = "RECHAZADO", "Rechazado"
    VOIDED = "ANULADO", "Anulado"


class ExpenseSource(models.TextChoices):
    MANUAL = "MANUAL", "Manual"
    VOICE = "VOZ", "Voz"
    OCR = "OCR", "Factura (OCR)"


class Expense(TenantScopedModel):
    """BORRADOR existe solo en el teléfono: el servidor recibe el gasto ya PENDIENTE."""

    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="expenses", verbose_name="conductor")
    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.PROTECT, related_name="expenses", verbose_name="vehículo")
    service = models.ForeignKey("dispatch.Service", on_delete=models.SET_NULL, null=True, blank=True, related_name="expenses")
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, verbose_name="categoría")
    vendor_name = models.CharField("proveedor", max_length=120, blank=True)
    amount_cop = models.PositiveBigIntegerField("valor (COP)")
    occurred_at = models.DateTimeField("fecha original")
    notes = models.CharField("notas", max_length=500, blank=True)
    status = models.CharField("estado", max_length=10, choices=ExpenseStatus.choices, default=ExpenseStatus.PENDING)
    status_reason = models.CharField("motivo", max_length=300, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reversal_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="replacements")
    possible_duplicate_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    source = models.CharField(max_length=8, choices=ExpenseSource.choices, default=ExpenseSource.MANUAL)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "gasto"
        verbose_name_plural = "gastos"
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["tenant", "status", "-occurred_at"], name="expense_tenant_status_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(amount_cop__gt=0), name="expense_amount_positive"),
            models.CheckConstraint(
                condition=~Q(status__in=["RECHAZADO", "ANULADO"]) | ~Q(status_reason=""), name="expense_reason_when_rejected_or_voided"
            ),
        ]

    def __str__(self):
        return f"{self.category} ${self.amount_cop}"


class FuelUnit(models.TextChoices):
    GALLON = "GAL", "Galones"
    LITER = "L", "Litros"


class FuelType(models.TextChoices):
    DIESEL = "ACPM", "ACPM (diésel)"
    GASOLINE = "GASOLINA", "Gasolina corriente"
    PREMIUM = "EXTRA", "Gasolina extra"
    GAS = "GNV", "Gas natural vehicular"


class FuelDetail(TenantScopedModel):
    expense = models.OneToOneField(Expense, on_delete=models.CASCADE, related_name="fuel")
    fuel_type = models.CharField(max_length=10, choices=FuelType.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit = models.CharField(max_length=3, choices=FuelUnit.choices)
    odometer_km = models.PositiveIntegerField()
    full_tank = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="fuel_quantity_positive")]


class AttachmentStatus(models.TextChoices):
    VERIFIED = "VERIFICADO", "Verificado"
    REJECTED = "RECHAZADO", "Rechazado"


class Attachment(TenantScopedModel):
    """Comprobante. Solo se guarda tras verificar tamaño, tipo real y SHA-256."""

    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="attachments")
    object_key = models.CharField(max_length=300)
    sha256 = models.CharField(max_length=64)
    mime = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=AttachmentStatus.choices, default=AttachmentStatus.VERIFIED)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["expense", "sha256"], name="attachment_expense_sha_uniq")]


class AdvanceStatus(models.TextChoices):
    DELIVERED = "ENTREGADO", "Entregado"
    IN_SETTLEMENT = "EN_LIQUIDACION", "En liquidación"
    SETTLED = "LIQUIDADO", "Liquidado"
    VOIDED = "ANULADO", "Anulado"


class Advance(TenantScopedModel):
    """Dinero entregado al conductor. NO es costo."""

    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="advances")
    amount_cop = models.PositiveBigIntegerField("valor (COP)")
    delivered_at = models.DateTimeField("entregado el")
    notes = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=16, choices=AdvanceStatus.choices, default=AdvanceStatus.DELIVERED)
    void_reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "anticipo"
        verbose_name_plural = "anticipos"
        ordering = ["-delivered_at"]
        constraints = [models.CheckConstraint(condition=Q(amount_cop__gt=0), name="advance_amount_positive")]


class SettlementStatus(models.TextChoices):
    OPEN = "ABIERTA", "Abierta"
    REVIEW = "EN_REVISION", "En revisión"
    CLOSED = "CERRADA", "Cerrada"
    VOIDED = "ANULADA", "Anulada"


class Settlement(TenantScopedModel):
    driver = models.ForeignKey("fleet.Driver", on_delete=models.PROTECT, related_name="settlements")
    period_start = models.DateField("desde")
    period_end = models.DateField("hasta")
    status = models.CharField(max_length=12, choices=SettlementStatus.choices, default=SettlementStatus.OPEN)
    advances_total_cop = models.BigIntegerField(default=0)
    expenses_total_cop = models.BigIntegerField(default=0)
    balance_cop = models.BigIntegerField(default=0, help_text="Positivo: el conductor devuelve. Negativo: la empresa reembolsa.")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "liquidación"
        verbose_name_plural = "liquidaciones"
        ordering = ["-period_end"]
        constraints = [models.CheckConstraint(condition=Q(period_end__gte=models.F("period_start")), name="settlement_period_valid")]


class SettlementLine(TenantScopedModel):
    settlement = models.ForeignKey(Settlement, on_delete=models.CASCADE, related_name="lines")
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, null=True, blank=True, related_name="settlement_lines")
    advance = models.ForeignKey(Advance, on_delete=models.PROTECT, null=True, blank=True, related_name="settlement_lines")
    amount_cop = models.BigIntegerField()
    active = models.BooleanField(default=True, help_text="False si la liquidación se anuló (libera el gasto).")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(expense__isnull=False) ^ Q(advance__isnull=False), name="settlement_line_one_target"),
            # Un gasto o anticipo pertenece a UNA sola liquidación activa.
            models.UniqueConstraint(
                fields=["expense"], condition=Q(active=True, expense__isnull=False), name="settlement_line_expense_once"
            ),
            models.UniqueConstraint(
                fields=["advance"], condition=Q(active=True, advance__isnull=False), name="settlement_line_advance_once"
            ),
        ]
