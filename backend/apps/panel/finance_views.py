"""Panel: gastos por aprobar, comprobantes, base de conductores (anticipos) y liquidaciones (Sprint 04)."""

from datetime import date, timedelta

from django import forms
from django.contrib import messages
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import can
from apps.core.errors import BusinessError
from apps.expenses import services as money
from apps.expenses.models import Advance, Attachment, Expense, ExpenseStatus, Settlement
from apps.fleet.models import Driver

from .decorators import tenant_required
from .forms import INPUT
from .templatetags.ff import cop


def _err(request, exc):
    messages.error(request, str(exc.detail))


@tenant_required(action="expenses.view_all", module="CORE")
def expenses_list(request):
    money.ensure_categories(request.tenant_id)
    can_review = can(request.roles, "expenses.approve")
    if request.method == "POST" and request.subscription_operative:
        exp = get_object_or_404(Expense, pk=request.POST.get("expense"))
        action = request.POST.get("action")
        try:
            if not can_review:
                raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite revisar gastos.")
            if action == "approve":
                money.approve(exp, actor=request.user, request=request)
                messages.success(request, f"Gasto de {exp.amount_cop:,} aprobado.".replace(",", "."))
            elif action == "reject":
                money.reject(exp, actor=request.user, reason=request.POST.get("reason", ""), request=request)
                messages.success(request, "Gasto rechazado. El conductor verá el motivo en su app.")
            elif action == "void":
                amount = request.POST.get("replacement_amount", "").strip()
                replacement = {"amount_cop": int(amount)} if amount.isdigit() and int(amount) > 0 else None
                money.void(exp, actor=request.user, reason=request.POST.get("reason", ""), replacement=replacement, request=request)
                messages.success(request, "Gasto reversado." + (" Se creó el reemplazo pendiente de aprobar." if replacement else ""))
        except BusinessError as exc:
            _err(request, exc)
        return redirect(f"{request.path}?estado={request.GET.get('estado', 'PENDIENTE')}")
    status = request.GET.get("estado", ExpenseStatus.PENDING)
    qs = (
        Expense.objects.select_related("category", "vehicle", "driver", "fuel", "possible_duplicate_of")
        .prefetch_related("attachments")
        .order_by("-occurred_at")
    )
    if status:
        qs = qs.filter(status=status)
    rows = [{"e": e, "missing_receipt": money.receipt_missing(e)} for e in qs[:200]]
    return render(
        request, "panel/expenses.html", {"rows": rows, "status": status, "statuses": ExpenseStatus.choices, "can_review": can_review}
    )


@tenant_required(action="expenses.view_all")
def attachment_view(request, pk):
    att = Attachment.objects.filter(pk=pk).first()
    if att is None:
        raise Http404
    return FileResponse(default_storage.open(att.object_key, "rb"), content_type=att.mime)


class BaseForm(forms.Form):
    driver = forms.ChoiceField(label="Conductor", help_text="A quién se le entrega la base.", widget=forms.Select(attrs={"class": INPUT}))
    amount_cop = forms.IntegerField(
        label="Valor (COP)",
        min_value=1,
        help_text="Pesos sin decimales. La base no es un costo: se cruza con los gastos que reporta el conductor.",
        widget=forms.NumberInput(attrs={"class": INPUT, "inputmode": "numeric"}),
    )
    day = forms.DateField(
        label="Día de entrega",
        required=False,
        help_text="Hoy si lo dejas vacío. Puedes registrar bases de días anteriores.",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"class": INPUT, "type": "date"}),
    )
    notes = forms.CharField(
        label="Nota",
        max_length=300,
        required=False,
        help_text="Ejemplo: peajes ruta Medellín–Rionegro.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )

    def __init__(self, *a, drivers=(), **kw):
        super().__init__(*a, **kw)
        self.fields["driver"].choices = [(str(d.id), d.full_name) for d in drivers]


def _week_from(request):
    raw = request.GET.get("semana", "")
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return timezone.localdate()


@tenant_required(action="advances.view_all", module="SETTLEMENTS", read_if=lambda: Advance.objects.exists())
def advances(request):
    """Base de los conductores: registro rápido por día, acumulado por semana y saldo por liquidar."""
    can_manage = can(request.roles, "advances.manage")
    drivers = Driver.objects.filter(deleted_at__isnull=True).order_by("full_name")
    form = BaseForm(request.POST or None, drivers=drivers, initial={"day": timezone.localdate()})
    week = money.week_start(_week_from(request))
    back = f"{request.path}?semana={week.isoformat()}"
    if request.method == "POST" and can_manage and request.subscription_operative:
        try:
            if request.POST.get("action") == "void":
                money.void_advance(
                    get_object_or_404(Advance, pk=request.POST.get("advance")),
                    actor=request.user,
                    reason=request.POST.get("reason", ""),
                    request=request,
                )
                messages.success(request, "Base anulada.")
                return redirect(back)
            if form.is_valid():
                d = form.cleaned_data
                driver = drivers.get(pk=d["driver"])
                day = d["day"] or timezone.localdate()
                money.create_advance(
                    tenant_id=request.tenant_id,
                    driver=driver,
                    amount_cop=d["amount_cop"],
                    delivered_at=money.base_delivered_at(day),
                    actor=request.user,
                    notes=d["notes"],
                    request=request,
                )
                messages.success(request, f"Base de {cop(d['amount_cop'])} registrada a {driver.full_name}.")
                return redirect(f"{request.path}?semana={money.week_start(day).isoformat()}")
            messages.error(request, "Revisa el conductor y el valor de la base.")
        except BusinessError as exc:
            _err(request, exc)
    summary = money.base_summary(drivers, week)
    history = Advance.objects.select_related("driver", "created_by").filter(
        delivered_at__date__gte=summary["start"], delivered_at__date__lte=summary["end"]
    )
    driver_filter = request.GET.get("conductor", "")
    if driver_filter:
        history = history.filter(driver_id=driver_filter)
    return render(
        request,
        "panel/advances.html",
        {
            "form": form,
            "summary": summary,
            "history": history[:300],
            "driver_filter": driver_filter,
            "prev_week": week - timedelta(days=7),
            "next_week": week + timedelta(days=7) if week + timedelta(days=7) <= timezone.localdate() else None,
            "this_week": money.week_start(timezone.localdate()),
            "today": timezone.localdate(),
            "can_manage": can_manage and request.subscription_operative,
        },
    )


@tenant_required(action="advances.manage", module="SETTLEMENTS", write=True)
def advance_edit(request, pk):
    adv = get_object_or_404(Advance.objects.select_related("driver"), pk=pk)
    back = f"{reverse('panel:advances')}?semana={money.week_start(timezone.localdate(adv.delivered_at)).isoformat()}"
    if adv.status != "ENTREGADO":
        messages.error(request, "Solo se modifican bases que no están en una liquidación ni anuladas.")
        return redirect(back)
    drivers = Driver.objects.filter(deleted_at__isnull=True).order_by("full_name")
    if adv.driver.deleted_at is not None:
        drivers = Driver.objects.filter(pk=adv.driver_id) | drivers
    initial = {"driver": str(adv.driver_id), "amount_cop": adv.amount_cop, "day": timezone.localdate(adv.delivered_at), "notes": adv.notes}
    form = BaseForm(request.POST or None, drivers=drivers, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        day = d["day"] or timezone.localdate()
        try:
            same_day = day == timezone.localdate(adv.delivered_at)
            money.update_advance(
                adv,
                actor=request.user,
                driver=drivers.get(pk=d["driver"]),
                amount_cop=d["amount_cop"],
                delivered_at=adv.delivered_at if same_day else money.base_delivered_at(day),
                notes=d["notes"],
                request=request,
            )
            messages.success(request, "Base actualizada.")
            return redirect(f"{reverse('panel:advances')}?semana={money.week_start(day).isoformat()}")
        except BusinessError as exc:
            _err(request, exc)
    return render(request, "panel/edit_form.html", {"form": form, "title": "Editar base", "back_url": back})


class SettlementForm(forms.Form):
    driver = forms.ChoiceField(label="Conductor", help_text="Persona a liquidar.", widget=forms.Select(attrs={"class": INPUT}))
    period_start = forms.DateField(
        label="Desde",
        help_text="Primer día del periodo (hora de Colombia).",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"class": INPUT, "type": "date"}),
    )
    period_end = forms.DateField(
        label="Hasta",
        help_text="Último día del periodo.",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"class": INPUT, "type": "date"}),
    )

    def __init__(self, *a, drivers=(), **kw):
        super().__init__(*a, **kw)
        self.fields["driver"].choices = [(str(d.id), d.full_name) for d in drivers]


@tenant_required(action="settlements.view_all", module="SETTLEMENTS", read_if=lambda: Settlement.objects.exists())
def settlements(request):
    can_prepare = can(request.roles, "settlements.prepare")
    drivers = Driver.objects.filter(deleted_at__isnull=True)
    today = timezone.localdate()
    form = SettlementForm(
        request.POST or request.GET or None, drivers=drivers, initial={"period_start": today.replace(day=1), "period_end": today}
    )
    preview = None
    if form.is_bound and form.is_valid():
        d = form.cleaned_data
        driver = drivers.get(pk=d["driver"])
        if request.method == "POST" and can_prepare and request.subscription_operative:
            try:
                st = money.create_settlement(
                    tenant_id=request.tenant_id,
                    driver=driver,
                    start=d["period_start"],
                    end=d["period_end"],
                    actor=request.user,
                    request=request,
                )
                messages.success(request, "Liquidación preparada. Revísala y ciérrala.")
                return redirect("panel:settlement-detail", pk=st.pk)
            except BusinessError as exc:
                _err(request, exc)
        preview = {**money.preview(driver, d["period_start"], d["period_end"]), "driver": driver}
    return render(
        request,
        "panel/settlements.html",
        {"form": form, "preview": preview, "settlements": Settlement.objects.select_related("driver")[:100], "can_prepare": can_prepare},
    )


@tenant_required(action="settlements.view_all", module="SETTLEMENTS", read_if=lambda: Settlement.objects.exists())
def settlement_detail(request, pk):
    st = get_object_or_404(Settlement.objects.select_related("driver", "closed_by"), pk=pk)
    can_close = can(request.roles, "settlements.close")
    if request.method == "POST" and can_close and request.subscription_operative:
        try:
            if request.POST.get("action") == "close":
                money.close_settlement(st, actor=request.user, request=request)
                messages.success(request, "Liquidación cerrada.")
            elif request.POST.get("action") == "void":
                money.void_settlement(st, actor=request.user, reason=request.POST.get("reason", ""), request=request)
                messages.success(request, "Liquidación anulada: sus gastos y anticipos quedan libres.")
        except BusinessError as exc:
            _err(request, exc)
        return redirect("panel:settlement-detail", pk=pk)
    lines = st.lines.filter(active=True).select_related("expense__category", "advance")
    return render(
        request, "panel/settlement_detail.html", {"st": st, "lines": lines, "can_close": can_close and st.status == "EN_REVISION"}
    )
