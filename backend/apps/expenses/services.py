"""Reglas de dinero (docs/01-producto.md, Finanzas). Todo en enteros COP; nunca float."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import files
from apps.core.errors import BusinessError
from apps.tenancy.models import TenantSettings

from .models import (
    DEFAULT_CATEGORIES,
    Advance,
    AdvanceStatus,
    Attachment,
    Expense,
    ExpenseCategory,
    ExpenseStatus,
    FuelDetail,
    Settlement,
    SettlementLine,
    SettlementStatus,
)

MAX_FUTURE = timedelta(hours=24)


def ensure_categories(tenant_id) -> None:
    if ExpenseCategory.objects.filter(tenant_id=tenant_id).exists():
        return
    for code, name, req, over, fuel in DEFAULT_CATEGORIES:
        ExpenseCategory.objects.create(
            tenant_id=tenant_id, code=code, name=name, requires_receipt=req, receipt_required_over_cop=over, is_fuel=fuel
        )


def _changelog(obj, entity: str):
    """Para que el teléfono del conductor reciba el cambio (aprobado, rechazado, anticipo...) en el pull."""
    from apps.sync.models import ChangeLog

    ChangeLog.objects.create(
        tenant_id=obj.tenant_id, entity=entity, entity_id=obj.pk, version=obj.version, op="upsert", owner_user_id=obj.driver.user_id
    )


def _audit(action, obj, actor, request=None, **kw):
    audit.record(
        category=Category.DATA, action=action, request=request, actor=actor, tenant_id=obj.tenant_id, scope=Scope.TENANT, obj=obj, **kw
    )


def find_duplicate(expense: Expense) -> Expense | None:
    """Mismo vehículo, categoría, valor y día (hora de Colombia). Solo se sugiere; nunca se borra."""
    day = timezone.localtime(expense.occurred_at).date()
    start = timezone.make_aware(datetime.combine(day, datetime.min.time()))
    return (
        Expense.objects.filter(
            vehicle_id=expense.vehicle_id,
            category_id=expense.category_id,
            amount_cop=expense.amount_cop,
            occurred_at__gte=start,
            occurred_at__lt=start + timedelta(days=1),
        )
        .exclude(pk=expense.pk)
        .exclude(status=ExpenseStatus.VOIDED)
        .order_by("created_at")
        .first()
    )


def _validate(amount_cop, occurred_at, category: ExpenseCategory, fuel: dict | None):
    if not isinstance(amount_cop, int) or amount_cop <= 0:
        raise BusinessError(status_code=422, code="invalid_amount", title="El valor debe ser un número entero de pesos mayor que cero.")
    if amount_cop > 50_000_000:
        raise BusinessError(
            status_code=422, code="amount_too_high", title="El valor supera el máximo permitido para un gasto (50.000.000 COP)."
        )
    if occurred_at > timezone.now() + MAX_FUTURE:
        raise BusinessError(status_code=422, code="future_date", title="La fecha está en el futuro. Revisa la hora del teléfono.")
    if category.is_fuel:
        if not fuel or not fuel.get("fuel_type") or not fuel.get("quantity") or fuel.get("odometer_km") in (None, ""):
            raise BusinessError(status_code=422, code="fuel_details_required", title="Para combustible indica tipo, cantidad y odómetro.")
    elif fuel:
        raise BusinessError(
            status_code=422, code="fuel_not_allowed", title="Los datos de combustible solo aplican a la categoría Combustible."
        )


@transaction.atomic
def create_expense(
    *,
    tenant_id,
    actor,
    actor_roles: set[str],
    driver,
    vehicle,
    category: ExpenseCategory,
    amount_cop: int,
    occurred_at: datetime,
    vendor_name: str = "",
    notes: str = "",
    service=None,
    fuel: dict | None = None,
    expense_id=None,
    reversal_of: Expense | None = None,
    source: str = "MANUAL",
    request=None,
) -> Expense:
    _validate(amount_cop, occurred_at, category, fuel)
    only_driver = actor_roles <= {"DRIVER"}
    if only_driver and driver.user_id != actor.pk:
        raise BusinessError(status_code=403, code="permission_denied", title="Solo puedes registrar tus propios gastos.")
    kwargs = {"id": expense_id} if expense_id else {}
    exp = Expense.objects.create(
        tenant_id=tenant_id,
        driver=driver,
        vehicle=vehicle,
        category=category,
        amount_cop=amount_cop,
        occurred_at=occurred_at,
        vendor_name=vendor_name[:120],
        notes=notes[:500],
        service=service,
        reversal_of=reversal_of,
        source=source,
        created_by=actor,
        **kwargs,
    )
    if fuel:
        FuelDetail.objects.create(
            tenant_id=tenant_id,
            expense=exp,
            fuel_type=fuel["fuel_type"],
            quantity=fuel["quantity"],
            unit=fuel.get("unit", "GAL"),
            odometer_km=int(fuel["odometer_km"]),
            full_tank=bool(fuel.get("full_tank")),
        )
    dup = find_duplicate(exp)
    if dup:
        exp.possible_duplicate_of = dup
        Expense.objects.filter(pk=exp.pk).update(possible_duplicate_of=dup)
    _changelog(exp, "expense")
    _audit("Gasto registrado", exp, actor, request, changes={"valor": amount_cop, "categoria": category.code})
    return exp


@transaction.atomic
def update_pending(expense: Expense, *, actor, base_version: int | None, changes: dict, request=None) -> Expense:
    """Edición de un gasto PENDIENTE por quien lo registró. En dinero nunca gana la última escritura."""
    expense = Expense.objects.select_for_update().get(pk=expense.pk)
    if expense.created_by_id != actor.pk:
        raise BusinessError(status_code=403, code="permission_denied", title="Solo quien registró el gasto puede corregirlo.")
    if expense.status != ExpenseStatus.PENDING:
        raise BusinessError(
            status_code=409,
            code="expense_not_editable",
            title="Solo se corrigen gastos pendientes. Uno aprobado se reversa y se reemplaza.",
        )
    if base_version != expense.version:
        raise BusinessError(
            status_code=409, code="version_conflict", title="El gasto cambió en el servidor.", server_version=expense.version
        )
    amount = changes.get("amount_cop", expense.amount_cop)
    occurred = changes.get("occurred_at", expense.occurred_at)
    category = changes.get("category", expense.category)
    _validate(amount, occurred, category, changes.get("fuel") if category.is_fuel else None)
    for f in ("amount_cop", "occurred_at", "vendor_name", "notes", "category"):
        if f in changes:
            setattr(expense, f, changes[f])
    expense.save()
    if category.is_fuel and changes.get("fuel"):
        FuelDetail.objects.update_or_create(expense=expense, defaults={**changes["fuel"], "tenant_id": expense.tenant_id})
    _changelog(expense, "expense")
    _audit("Gasto corregido", expense, actor, request, changes={k: str(v) for k, v in changes.items() if k != "fuel"})
    return expense


def _is_own(expense: Expense, actor) -> bool:
    return expense.created_by_id == actor.pk or (expense.driver.user_id is not None and expense.driver.user_id == actor.pk)


def receipt_missing(expense: Expense) -> bool:
    cat = expense.category
    needs = cat.requires_receipt and expense.amount_cop >= (cat.receipt_required_over_cop or 0)
    return needs and not expense.attachments.filter(status="VERIFICADO").exists()


@transaction.atomic
def approve(expense: Expense, *, actor, request=None) -> Expense:
    expense = Expense.objects.select_for_update().select_related("driver", "category").get(pk=expense.pk)
    if expense.status != ExpenseStatus.PENDING:
        raise BusinessError(status_code=409, code="invalid_transition", title="Solo se aprueban gastos pendientes.")
    if _is_own(expense, actor):
        raise BusinessError(status_code=403, code="self_approval", title="Nadie aprueba sus propios gastos.")
    if receipt_missing(expense):
        raise BusinessError(
            status_code=422, code="receipt_required", title="Esta categoría exige comprobante. Pide al conductor la foto de la factura."
        )
    expense.status, expense.reviewed_by, expense.reviewed_at = ExpenseStatus.APPROVED, actor, timezone.now()
    expense.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at", "version"])
    _changelog(expense, "expense")
    _audit("Gasto aprobado", expense, actor, request)
    return expense


@transaction.atomic
def reject(expense: Expense, *, actor, reason: str, request=None) -> Expense:
    expense = Expense.objects.select_for_update().select_related("driver").get(pk=expense.pk)
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo de rechazo es obligatorio.")
    if expense.status != ExpenseStatus.PENDING:
        raise BusinessError(status_code=409, code="invalid_transition", title="Solo se rechazan gastos pendientes.")
    if _is_own(expense, actor):
        raise BusinessError(status_code=403, code="self_approval", title="Nadie revisa sus propios gastos.")
    expense.status, expense.status_reason = ExpenseStatus.REJECTED, reason.strip()[:300]
    expense.reviewed_by, expense.reviewed_at = actor, timezone.now()
    expense.save(update_fields=["status", "status_reason", "reviewed_by", "reviewed_at", "updated_at", "version"])
    _changelog(expense, "expense")
    _audit("Gasto rechazado", expense, actor, request, reason=reason)
    return expense


@transaction.atomic
def void(expense: Expense, *, actor, reason: str, replacement: dict | None = None, request=None) -> tuple[Expense, Expense | None]:
    """Reverso de un gasto APROBADO (queda ANULADO) y, opcionalmente, su reemplazo como gasto nuevo PENDIENTE."""
    expense = Expense.objects.select_for_update().select_related("driver", "vehicle", "category").get(pk=expense.pk)
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo del reverso es obligatorio.")
    if expense.status != ExpenseStatus.APPROVED:
        raise BusinessError(status_code=409, code="invalid_transition", title="Solo se reversan gastos aprobados.")
    if SettlementLine.objects.filter(expense=expense, active=True, settlement__status=SettlementStatus.CLOSED).exists():
        raise BusinessError(
            status_code=409, code="in_closed_settlement", title="El gasto está en una liquidación cerrada; no se puede reversar."
        )
    expense.status, expense.status_reason = ExpenseStatus.VOIDED, reason.strip()[:300]
    expense.save(update_fields=["status", "status_reason", "updated_at", "version"])
    _changelog(expense, "expense")
    _audit("Gasto reversado", expense, actor, request, reason=reason)
    new = None
    if replacement:
        new = create_expense(
            tenant_id=expense.tenant_id,
            actor=actor,
            actor_roles={"FINANCE"},
            driver=expense.driver,
            vehicle=expense.vehicle,
            category=replacement.get("category", expense.category),
            amount_cop=replacement["amount_cop"],
            occurred_at=expense.occurred_at,
            vendor_name=replacement.get("vendor_name", expense.vendor_name),
            notes=f"Reemplaza el gasto anulado: {reason.strip()}"[:500],
            reversal_of=expense,
            request=request,
        )
    return expense, new


# ------------------------------------------------------------ comprobantes


@transaction.atomic
def store_attachment(
    *, expense: Expense, data: bytes, declared_sha256: str, actor, attachment_id=None, max_bytes: int, request=None
) -> Attachment:
    digest, mime, ext = files.check(data, max_bytes=max_bytes, declared_sha256=declared_sha256)
    existing = Attachment.objects.filter(expense=expense, sha256=digest).first() or (
        Attachment.objects.filter(pk=attachment_id).first() if attachment_id else None
    )
    if existing:
        return existing  # reintento idempotente
    saved_key = files.save(expense.tenant_id, f"expenses/{expense.id}", data, ext)
    kwargs = {"id": attachment_id} if attachment_id else {}
    try:
        att = Attachment.objects.create(
            tenant_id=expense.tenant_id,
            expense=expense,
            object_key=saved_key,
            sha256=digest,
            mime=mime,
            size=len(data),
            uploaded_by=actor,
            **kwargs,
        )
    except IntegrityError:
        default_storage.delete(saved_key)
        raise
    _audit("Comprobante cargado", expense, actor, request, changes={"sha256": digest[:16], "bytes": len(data)})
    return att


# ------------------------------------------------------------ anticipos


@transaction.atomic
def create_advance(*, tenant_id, driver, amount_cop: int, delivered_at: datetime, actor, notes: str = "", request=None) -> Advance:
    if not isinstance(amount_cop, int) or amount_cop <= 0:
        raise BusinessError(status_code=422, code="invalid_amount", title="El valor del anticipo debe ser mayor que cero.")
    adv = Advance.objects.create(
        tenant_id=tenant_id, driver=driver, amount_cop=amount_cop, delivered_at=delivered_at, notes=notes[:300], created_by=actor
    )
    _changelog(adv, "advance")
    _audit("Base entregada al conductor", adv, actor, request, changes={"valor": amount_cop})
    return adv


@transaction.atomic
def void_advance(advance: Advance, *, actor, reason: str, request=None) -> Advance:
    advance = Advance.objects.select_for_update().get(pk=advance.pk)
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo es obligatorio.")
    if advance.status != AdvanceStatus.DELIVERED:
        raise BusinessError(status_code=409, code="invalid_transition", title="Solo se anulan anticipos que no están en una liquidación.")
    advance.status, advance.void_reason = AdvanceStatus.VOIDED, reason.strip()[:300]
    advance.save(update_fields=["status", "void_reason", "updated_at", "version"])
    _changelog(advance, "advance")
    _audit("Base anulada", advance, actor, request, reason=reason)
    return advance


# ------------------------------------------------ base de los conductores
# Pedido de un cliente (Juan, 16-dic-2026): la «base» es la plata que se le entrega al conductor 3 o 4 veces por
# semana para peajes y gastos del camino. Es el mismo Advance (anticipo): no es costo y se cruza en la liquidación.

MAX_BASE_AGE = timedelta(days=62)


def week_start(day: date) -> date:
    """Lunes de la semana (hora de Colombia)."""
    return day - timedelta(days=day.weekday())


def base_delivered_at(day: date) -> datetime:
    """Fecha y hora con que se guarda una base registrada para «day»: ahora si es hoy, mediodía si es otro día."""
    today = timezone.localdate()
    if day > today:
        raise BusinessError(status_code=422, code="future_date", title="La base no puede tener una fecha futura.")
    if today - day > MAX_BASE_AGE:
        raise BusinessError(status_code=422, code="date_too_old", title="Solo se registran bases de los últimos dos meses.")
    if day == today:
        return timezone.now()
    return timezone.make_aware(datetime.combine(day, datetime.min.time()).replace(hour=12))


def _open_advances():
    """Base entregada que todavía no se ha liquidado (las anuladas no cuentan)."""
    return Advance.objects.filter(status__in=[AdvanceStatus.DELIVERED, AdvanceStatus.IN_SETTLEMENT])


def _open_approved_expenses():
    """Gastos aprobados que no están en una liquidación cerrada."""
    closed = SettlementLine.objects.filter(active=True, expense__isnull=False, settlement__status=SettlementStatus.CLOSED)
    return Expense.objects.filter(status=ExpenseStatus.APPROVED).exclude(pk__in=closed.values("expense_id"))


def base_summary(drivers, start: date) -> dict:
    """Base por conductor y día de la semana que empieza en «start», gastos de la semana y saldo por liquidar.

    saldo = base sin liquidar − gastos aprobados sin liquidar. Positivo: el conductor aún tiene plata de la empresa.
    Negativo: puso de su bolsillo y la empresa le debe.
    """
    start = week_start(start)
    days = [start + timedelta(days=i) for i in range(7)]
    s, e = _bounds(start, days[-1])
    drivers = list(drivers)
    ids = [d.pk for d in drivers]

    per_day: dict = {}
    week_adv = Advance.objects.filter(driver_id__in=ids, delivered_at__gte=s, delivered_at__lt=e).exclude(status=AdvanceStatus.VOIDED)
    for a in week_adv:
        key = (a.driver_id, timezone.localtime(a.delivered_at).date())
        per_day[key] = per_day.get(key, 0) + a.amount_cop

    def by_driver(qs, field="amount_cop"):
        return {r["driver_id"]: r["t"] or 0 for r in qs.filter(driver_id__in=ids).values("driver_id").annotate(t=Sum(field))}

    week_exp = Expense.objects.filter(occurred_at__gte=s, occurred_at__lt=e)
    approved_week = by_driver(week_exp.filter(status=ExpenseStatus.APPROVED))
    pending_week = by_driver(week_exp.filter(status=ExpenseStatus.PENDING))
    open_base = by_driver(_open_advances())
    open_spent = by_driver(_open_approved_expenses())
    pending_all = by_driver(Expense.objects.filter(status=ExpenseStatus.PENDING))
    last_amount = {}
    for a in Advance.objects.filter(driver_id__in=ids).exclude(status=AdvanceStatus.VOIDED).order_by("driver_id", "-delivered_at"):
        last_amount.setdefault(a.driver_id, a.amount_cop)

    rows = []
    for d in drivers:
        cells = [per_day.get((d.pk, day), 0) for day in days]
        row = {
            "driver": d,
            "days": cells,
            "week_base": sum(cells),
            "week_deliveries": sum(1 for c in cells if c),
            "week_approved": approved_week.get(d.pk, 0),
            "week_pending": pending_week.get(d.pk, 0),
            "open_base": open_base.get(d.pk, 0),
            "open_spent": open_spent.get(d.pk, 0),
            "pending": pending_all.get(d.pk, 0),
            "last_amount": last_amount.get(d.pk),
        }
        row["balance"] = row["open_base"] - row["open_spent"]
        rows.append(row)
    totals = {
        "days": [sum(r["days"][i] for r in rows) for i in range(7)],
        **{k: sum(r[k] for r in rows) for k in ("week_base", "week_approved", "week_pending", "open_base", "open_spent", "balance")},
    }
    return {"start": start, "end": days[-1], "days": days, "rows": rows, "totals": totals}


# ---------------------------------------------------------- liquidaciones


def _bounds(start: date, end: date):
    s = timezone.make_aware(datetime.combine(start, datetime.min.time()))
    e = timezone.make_aware(datetime.combine(end + timedelta(days=1), datetime.min.time()))
    return s, e


def preview(driver, start: date, end: date) -> dict:
    s, e = _bounds(start, end)
    advances = Advance.objects.filter(driver=driver, status=AdvanceStatus.DELIVERED, delivered_at__gte=s, delivered_at__lt=e).exclude(
        settlement_lines__active=True
    )
    expenses = Expense.objects.filter(driver=driver, status=ExpenseStatus.APPROVED, occurred_at__gte=s, occurred_at__lt=e).exclude(
        settlement_lines__active=True
    )
    pending = Expense.objects.filter(driver=driver, status=ExpenseStatus.PENDING, occurred_at__gte=s, occurred_at__lt=e).count()
    adv_total = advances.aggregate(t=Sum("amount_cop"))["t"] or 0
    exp_total = expenses.aggregate(t=Sum("amount_cop"))["t"] or 0
    return {
        "advances": list(advances),
        "expenses": list(expenses.select_related("category")),
        "advances_total": adv_total,
        "expenses_total": exp_total,
        "balance": adv_total - exp_total,  # positivo: devuelve el conductor; negativo: reembolsa la empresa
        "pending_count": pending,
    }


@transaction.atomic
def create_settlement(*, tenant_id, driver, start: date, end: date, actor, request=None) -> Settlement:
    if end < start:
        raise BusinessError(status_code=422, code="invalid_period", title="El periodo no es válido.")
    p = preview(driver, start, end)
    if not p["advances"] and not p["expenses"]:
        raise BusinessError(status_code=422, code="nothing_to_settle", title="No hay anticipos ni gastos aprobados en ese periodo.")
    st = Settlement.objects.create(
        tenant_id=tenant_id,
        driver=driver,
        period_start=start,
        period_end=end,
        status=SettlementStatus.REVIEW,
        advances_total_cop=p["advances_total"],
        expenses_total_cop=p["expenses_total"],
        balance_cop=p["balance"],
        created_by=actor,
    )
    try:
        with transaction.atomic():
            for a in p["advances"]:
                SettlementLine.objects.create(tenant_id=tenant_id, settlement=st, advance=a, amount_cop=a.amount_cop)
                Advance.objects.filter(pk=a.pk).update(status=AdvanceStatus.IN_SETTLEMENT)
            for x in p["expenses"]:
                SettlementLine.objects.create(tenant_id=tenant_id, settlement=st, expense=x, amount_cop=x.amount_cop)
    except IntegrityError:
        raise BusinessError(
            status_code=409, code="already_in_settlement", title="Algún gasto o anticipo ya está en otra liquidación."
        ) from None
    _audit("Liquidación preparada", st, actor, request, changes={"saldo": p["balance"]})
    return st


def _recompute(st: Settlement):
    lines = st.lines.filter(active=True).select_related("expense", "advance")
    adv = sum(line.amount_cop for line in lines if line.advance_id and line.advance.status != AdvanceStatus.VOIDED)
    exp = sum(line.amount_cop for line in lines if line.expense_id and line.expense.status == ExpenseStatus.APPROVED)
    st.advances_total_cop, st.expenses_total_cop, st.balance_cop = adv, exp, adv - exp


@transaction.atomic
def close_settlement(settlement: Settlement, *, actor, request=None) -> Settlement:
    st = Settlement.objects.select_for_update().select_related("driver").get(pk=settlement.pk)
    if st.status != SettlementStatus.REVIEW:
        raise BusinessError(status_code=409, code="invalid_transition", title="Solo se cierran liquidaciones en revisión.")
    s, e = _bounds(st.period_start, st.period_end)
    if Expense.objects.filter(driver=st.driver, status=ExpenseStatus.PENDING, occurred_at__gte=s, occurred_at__lt=e).exists():
        raise BusinessError(
            status_code=409, code="pending_expenses", title="Hay gastos pendientes de aprobar en el periodo. Revísalos antes de cerrar."
        )
    settings_obj = TenantSettings.objects.filter(tenant_id=st.tenant_id).first()
    if settings_obj and settings_obj.double_control:
        reviewers = set(
            Expense.objects.filter(settlement_lines__settlement=st, settlement_lines__active=True).values_list("reviewed_by_id", flat=True)
        )
        if reviewers and reviewers == {actor.pk}:
            raise BusinessError(
                status_code=403,
                code="double_control",
                title="Doble control: otra persona debe cerrar la liquidación porque tú aprobaste todos sus gastos.",
            )
    _recompute(st)
    st.status, st.closed_by, st.closed_at = SettlementStatus.CLOSED, actor, timezone.now()
    st.save()
    Advance.objects.filter(settlement_lines__settlement=st, settlement_lines__active=True).update(status=AdvanceStatus.SETTLED)
    for a in Advance.objects.filter(settlement_lines__settlement=st):
        _changelog(a, "advance")
    # El teléfono del conductor deja de restar de su saldo los gastos ya liquidados (campo «settled»).
    for exp in Expense.objects.filter(settlement_lines__settlement=st, settlement_lines__active=True).select_related("driver"):
        if exp.driver.user_id:
            _changelog(exp, "expense")
    _audit(
        "Liquidación cerrada",
        st,
        actor,
        request,
        changes={"saldo": st.balance_cop, "anticipos": st.advances_total_cop, "gastos": st.expenses_total_cop},
    )
    return st


@transaction.atomic
def void_settlement(settlement: Settlement, *, actor, reason: str, request=None) -> Settlement:
    st = Settlement.objects.select_for_update().get(pk=settlement.pk)
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo es obligatorio.")
    if st.status not in (SettlementStatus.OPEN, SettlementStatus.REVIEW):
        raise BusinessError(status_code=409, code="invalid_transition", title="Una liquidación cerrada no se anula.")
    Advance.objects.filter(settlement_lines__settlement=st, settlement_lines__active=True).update(status=AdvanceStatus.DELIVERED)
    st.lines.update(active=False)
    st.status, st.void_reason = SettlementStatus.VOIDED, reason.strip()[:300]
    st.save(update_fields=["status", "void_reason", "updated_at", "version"])
    _audit("Liquidación anulada", st, actor, request, reason=reason)
    return st


@transaction.atomic
def update_advance(advance: Advance, *, actor, driver, amount_cop: int, delivered_at: datetime, notes: str = "", request=None) -> Advance:
    """Corrige una base o anticipo que todavía no entra en una liquidación (Juan, 16-dic-2026)."""
    advance = Advance.objects.select_for_update().get(pk=advance.pk)
    if advance.status != AdvanceStatus.DELIVERED:
        raise BusinessError(
            status_code=409, code="invalid_transition", title="Solo se modifican bases que no están en una liquidación ni anuladas."
        )
    if not isinstance(amount_cop, int) or amount_cop <= 0:
        raise BusinessError(status_code=422, code="invalid_amount", title="El valor debe ser mayor que cero.")
    from apps.sync.models import ChangeLog

    old_driver_user = advance.driver.user_id
    changes = {}
    if advance.driver_id != driver.pk:
        changes["conductor"] = {"anterior": advance.driver.full_name, "nuevo": driver.full_name}
        advance.driver = driver
    for field, value in (("amount_cop", amount_cop), ("notes", (notes or "")[:300])):
        if getattr(advance, field) != value:
            changes[field] = {"anterior": str(getattr(advance, field)), "nuevo": str(value)}
            setattr(advance, field, value)
    if timezone.localdate(advance.delivered_at) != timezone.localdate(delivered_at):
        changes["entregado"] = {"anterior": str(timezone.localdate(advance.delivered_at)), "nuevo": str(timezone.localdate(delivered_at))}
        advance.delivered_at = delivered_at
    if not changes:
        return advance
    advance.save()
    _changelog(advance, "advance")
    if old_driver_user and old_driver_user != advance.driver.user_id:  # el conductor anterior deja de verla en su app
        ChangeLog.objects.create(
            tenant_id=advance.tenant_id,
            entity="advance",
            entity_id=advance.pk,
            version=advance.version,
            op="delete",
            owner_user_id=old_driver_user,
        )
    _audit("Base modificada", advance, actor, request, changes=changes)
    return advance
