"""Panel: documentos, mantenimiento e incidentes (Sprint 08)."""

from django import forms
from django.contrib import messages
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import can
from apps.core.errors import BusinessError
from apps.documents import services as docs
from apps.documents.models import Document, DocumentStatus, DocumentType
from apps.fleet.models import Driver, Vehicle, VehicleStatus
from apps.incidents import services as incidents_svc
from apps.incidents.models import Incident, IncidentPhoto, IncidentStatus, IncidentType, Severity
from apps.maintenance import services as maint
from apps.maintenance.models import OPEN_STATUSES, MaintenanceOrder, MaintenancePlan, OrderStatus

from .decorators import tenant_required
from .forms import INPUT


def _err(request, exc: BusinessError):
    messages.error(request, str(exc.detail))


def _text(label, help_text, *, required=True, max_length=120):
    return forms.CharField(
        label=label, help_text=help_text, required=required, max_length=max_length, widget=forms.TextInput(attrs={"class": INPUT})
    )


def _int(label, help_text, *, required=False, min_value=0, max_value=None, initial=None):
    return forms.IntegerField(
        label=label,
        help_text=help_text,
        required=required,
        min_value=min_value,
        max_value=max_value,
        initial=initial,
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )


def _date(label, help_text, *, required=True):
    return forms.DateField(
        label=label,
        help_text=help_text,
        required=required,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"class": INPUT, "type": "date"}),
    )


def _choice(label, help_text, *, required=True, choices=()):
    return forms.ChoiceField(
        label=label, help_text=help_text, required=required, choices=choices, widget=forms.Select(attrs={"class": INPUT})
    )


def _vehicles():
    return Vehicle.objects.filter(deleted_at__isnull=True).exclude(status=VehicleStatus.INACTIVE).order_by("plate")


def _private_file(key: str, mime: str, name: str) -> FileResponse:
    r = FileResponse(default_storage.open(key, "rb"), content_type=mime, filename=name)
    r["Cache-Control"] = "private, no-store"
    r["X-Content-Type-Options"] = "nosniff"
    return r


# ---------------------------------------------------------------- documentos


class DocumentForm(forms.Form):
    subject = _choice("De quién es", "Vehículo o conductor dueño del documento.")
    type = _choice("Tipo", "Si ya hay uno actual del mismo tipo, este lo renueva y el anterior se conserva.", choices=DocumentType.choices)
    name = _text("Nombre", "Solo para el tipo Otro. Ejemplo: Permiso de circulación.", required=False, max_length=80)
    number = _text("Número", "Opcional. Como aparece en el documento.", required=False, max_length=40)
    expires_at = _date("Vence el", "Último día de vigencia escrito en el documento.")
    file = forms.FileField(
        label="Archivo",
        required=False,
        help_text="Opcional. Foto JPEG o PNG, o PDF, hasta 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": INPUT, "accept": "image/jpeg,image/png,application/pdf"}),
    )

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["subject"].choices = [
            ("", "Elige…"),
            ("Vehículos", [(f"v:{v.pk}", v.plate) for v in _vehicles()]),
            ("Conductores", [(f"d:{d.pk}", d.full_name) for d in Driver.objects.filter(deleted_at__isnull=True)]),
        ]


@tenant_required(action="documents.view", module="DOCUMENTS", write=True)
def documents(request):
    can_manage = can(request.roles, "documents.manage")
    form = DocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        try:
            if not can_manage:
                raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite registrar documentos.")
            if request.POST.get("action") == "void":
                doc = get_object_or_404(Document, pk=request.POST.get("document"))
                docs.void(doc, actor=request.user, reason=request.POST.get("reason", ""), request=request)
                messages.success(request, "Documento anulado.")
                return redirect("panel:documents")
            if form.is_valid():
                d = form.cleaned_data
                kind, _, pk = d["subject"].partition(":")
                subject = (
                    {"vehicle": get_object_or_404(_vehicles(), pk=pk)} if kind == "v" else {"driver": get_object_or_404(Driver, pk=pk)}
                )
                f = d["file"]
                if f and f.size > 10 * 1024 * 1024:
                    raise BusinessError(status_code=413, code="file_too_large", title="El archivo supera 10 MB.")
                docs.create(
                    tenant_id=request.tenant_id,
                    actor=request.user,
                    type=d["type"],
                    name=d["name"],
                    number=d["number"],
                    expires_at=d["expires_at"],
                    data=f.read() if f else None,
                    request=request,
                    **subject,
                )
                messages.success(request, "Documento guardado.")
                return redirect("panel:documents")
        except BusinessError as exc:
            _err(request, exc)
    day, days = docs.today(request.tenant_id), docs.alert_days(request.tenant_id)
    rows = [
        {"d": d, **docs.state(d.expires_at, day, days)}
        for d in Document.objects.filter(status=DocumentStatus.CURRENT).select_related("vehicle", "driver").order_by("expires_at")[:500]
    ]
    return render(
        request,
        "panel/documents.html",
        {
            "form": form,
            "rows": rows,
            "alerts": docs.alerts(request.tenant_id, day),
            "old": Document.objects.exclude(status=DocumentStatus.CURRENT).select_related("vehicle", "driver").order_by("-updated_at")[:50],
            "days": days,
            "can_manage": can_manage and request.subscription_operative,
        },
    )


class DocumentEditForm(forms.Form):
    name = _text("Nombre", "Solo para el tipo Otro. Ejemplo: Permiso de circulación.", required=False, max_length=80)
    number = _text("Número", "Opcional. Como aparece en el documento.", required=False, max_length=40)
    expires_at = _date("Vence el", "Último día de vigencia escrito en el documento. Para una renovación, registra el documento nuevo.")


@tenant_required(action="documents.manage", module="DOCUMENTS", write=True)
def document_edit(request, pk):
    doc = get_object_or_404(Document.objects.select_related("vehicle", "driver"), pk=pk)
    if doc.status != DocumentStatus.CURRENT:
        messages.error(request, "Solo se modifica el documento actual.")
        return redirect("panel:documents")
    form = DocumentEditForm(request.POST or None, initial={"name": doc.name, "number": doc.number, "expires_at": doc.expires_at})
    if request.method == "POST" and form.is_valid():
        try:
            docs.update(doc, actor=request.user, request=request, **form.cleaned_data)
            messages.success(request, "Documento actualizado.")
            return redirect("panel:documents")
        except BusinessError as exc:
            _err(request, exc)
    title = f"Editar {doc.label} · {doc.subject}"
    return render(request, "panel/edit_form.html", {"form": form, "title": title, "back_url": reverse("panel:documents")})


@tenant_required(action="documents.view", module="DOCUMENTS")
def document_file(request, pk):
    doc = get_object_or_404(Document, pk=pk)
    if not doc.object_key:
        raise Http404
    return _private_file(doc.object_key, doc.mime, f"documento.{doc.object_key.rsplit('.', 1)[-1]}")


# -------------------------------------------------------------- mantenimiento


class PlanForm(forms.Form):
    vehicle = _choice("Vehículo", "A cuál se le hace el mantenimiento.")
    name = _text("Trabajo", "Ejemplo: Cambio de aceite.", max_length=80)
    every_km = _int(
        "Cada (km)", "Ejemplo: 5000. Puedes usar km, días o ambos; cuenta lo que ocurra primero.", min_value=100, max_value=500_000
    )
    every_days = _int("Cada (días)", "Ejemplo: 180.", min_value=1, max_value=3650)
    last_km = _int("Último (km)", "Odómetro del último mantenimiento. Vacío: el odómetro actual.")
    last_date = _date("Último (fecha)", "Cuándo se hizo por última vez. Vacío: hoy.", required=False)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["vehicle"].choices = [("", "Elige…")] + [(str(v.pk), v.plate) for v in _vehicles()]


class OrderForm(forms.Form):
    vehicle = _choice("Vehículo", "Vehículo que entra a mantenimiento.")
    title = _text("Trabajo", "Ejemplo: Cambio de pastillas de freno.")
    due_date = _date("Fecha programada", "Cuándo se hará. Opcional.", required=False)
    workshop = _text("Taller", "Opcional.", required=False)
    vehicle_unavailable = forms.BooleanField(
        label="Deja el vehículo en taller",
        required=False,
        initial=True,
        help_text="Al iniciar la orden pasa a «En taller» y no se puede asignar. Al cerrarla vuelve a «Activo». Sigue ocupando licencia.",
    )

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["vehicle"].choices = [("", "Elige…")] + [(str(v.pk), v.plate) for v in _vehicles()]


def _maintenance_action(request, plan_form, order_form) -> bool:
    action = request.POST.get("action")
    common = {"actor": request.user, "request": request}
    if action == "plan" and plan_form.is_valid():
        d = plan_form.cleaned_data
        d["vehicle"] = get_object_or_404(_vehicles(), pk=d["vehicle"])
        maint.create_plan(tenant_id=request.tenant_id, **common, **d)
        messages.success(request, "Plan creado.")
        return True
    if action == "order" and order_form.is_valid():
        d = order_form.cleaned_data
        d["vehicle"] = get_object_or_404(_vehicles(), pk=d["vehicle"])
        maint.create_order(tenant_id=request.tenant_id, **common, **d)
        messages.success(request, "Orden creada.")
        return True
    if action == "order_from_plan":
        plan = get_object_or_404(MaintenancePlan.objects.select_related("vehicle"), pk=request.POST.get("plan"), active=True)
        maint.create_order(tenant_id=request.tenant_id, vehicle=plan.vehicle, plan=plan, **common)
        messages.success(request, "Orden creada desde el plan.")
        return True
    if action == "deactivate_plan":
        maint.deactivate_plan(get_object_or_404(MaintenancePlan, pk=request.POST.get("plan")), **common)
        messages.success(request, "Plan desactivado. Su historial se conserva.")
        return True
    return False


@tenant_required(action="maintenance.view", module="MAINTENANCE", write=True)
def maintenance(request):
    can_manage = can(request.roles, "maintenance.manage")
    action = request.POST.get("action")
    plan_form = PlanForm(request.POST if action == "plan" else None, prefix="p")
    order_form = OrderForm(request.POST if action == "order" else None, prefix="o")
    if request.method == "POST":
        try:
            if not can_manage:
                raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite gestionar el mantenimiento.")
            if _maintenance_action(request, plan_form, order_form):
                return redirect("panel:maintenance")
        except BusinessError as exc:
            _err(request, exc)
    orders = MaintenanceOrder.objects.select_related("vehicle", "plan")
    return render(
        request,
        "panel/maintenance.html",
        {
            "plans": maint.plans_with_state(request.tenant_id),
            "open_orders": orders.filter(status__in=OPEN_STATUSES).order_by("due_date", "created_at"),
            "closed_orders": orders.exclude(status__in=OPEN_STATUSES).order_by("-updated_at")[:50],
            "plan_form": plan_form,
            "order_form": order_form,
            "can_manage": can_manage and request.subscription_operative,
            "show_costs": can(request.roles, "maintenance.costs"),
        },
    )


class PlanEditForm(forms.Form):
    name = _text("Trabajo", "Ejemplo: Cambio de aceite.", max_length=80)
    every_km = _int(
        "Cada (km)", "Ejemplo: 5000. Puedes usar km, días o ambos; cuenta lo que ocurra primero.", min_value=100, max_value=500_000
    )
    every_days = _int("Cada (días)", "Ejemplo: 180.", min_value=1, max_value=3650)
    last_km = _int("Último (km)", "Odómetro del último mantenimiento.")
    last_date = _date("Último (fecha)", "Cuándo se hizo por última vez.", required=False)


@tenant_required(action="maintenance.manage", module="MAINTENANCE", write=True)
def maintenance_plan_edit(request, pk):
    plan = get_object_or_404(MaintenancePlan.objects.select_related("vehicle"), pk=pk, active=True)
    fields = ("name", "every_km", "every_days", "last_km", "last_date")
    form = PlanEditForm(request.POST or None, initial={f: getattr(plan, f) for f in fields})
    if request.method == "POST" and form.is_valid():
        try:
            maint.update_plan(plan, actor=request.user, request=request, **form.cleaned_data)
            messages.success(request, "Plan actualizado.")
            return redirect("panel:maintenance")
        except BusinessError as exc:
            _err(request, exc)
    title = f"Editar plan {plan.name} · {plan.vehicle.plate}"
    return render(request, "panel/edit_form.html", {"form": form, "title": title, "back_url": reverse("panel:maintenance")})


class OrderEditForm(forms.Form):
    title = _text("Trabajo", "Ejemplo: Cambio de pastillas de freno.")
    due_date = _date("Fecha programada", "Cuándo se hará. Opcional.", required=False)
    workshop = _text("Taller", "Opcional.", required=False)


@tenant_required(action="maintenance.manage", module="MAINTENANCE", write=True)
def maintenance_order_edit(request, pk):
    order = get_object_or_404(MaintenanceOrder.objects.select_related("vehicle"), pk=pk)
    back = reverse("panel:maintenance-order", kwargs={"pk": pk})
    if order.status not in OPEN_STATUSES:
        messages.error(request, "Solo se modifican órdenes abiertas.")
        return redirect(back)
    form = OrderEditForm(request.POST or None, initial={"title": order.title, "due_date": order.due_date, "workshop": order.workshop})
    if request.method == "POST" and form.is_valid():
        try:
            maint.update_order(order, actor=request.user, request=request, **form.cleaned_data)
            messages.success(request, "Orden actualizada.")
            return redirect(back)
        except BusinessError as exc:
            _err(request, exc)
    return render(request, "panel/edit_form.html", {"form": form, "title": f"Editar orden · {order.vehicle.plate}", "back_url": back})


class CloseForm(forms.Form):
    odometer_km = _int("Odómetro (km)", "Lectura del tablero al terminar.", required=True)
    cost_cop = _int("Costo (COP)", "Opcional, en pesos. No suma al margen: registra la factura como gasto.", max_value=500_000_000)
    notes = _text("Notas", "Qué se hizo. Opcional.", required=False, max_length=500)


@tenant_required(action="maintenance.view", module="MAINTENANCE", write=True)
def maintenance_order(request, pk):
    order = get_object_or_404(MaintenanceOrder.objects.select_related("vehicle", "plan", "incident"), pk=pk)
    can_manage = can(request.roles, "maintenance.manage") and request.subscription_operative
    action = request.POST.get("action")
    form = CloseForm(request.POST if action == "close" else None, initial={"odometer_km": order.vehicle.odometer_km})
    if request.method == "POST":
        try:
            if not can_manage:
                raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite gestionar el mantenimiento.")
            common = {"actor": request.user, "request": request}
            if action == "start":
                maint.start(order, **common)
                n = maint.affected_services(order.vehicle)
                messages.success(request, "Orden iniciada.")
                if order.vehicle_unavailable and n:
                    messages.warning(
                        request, f"{order.vehicle.plate} tiene {n} servicio(s) asignado(s). Reasígnalos si no alcanza a salir del taller."
                    )
                return redirect("panel:maintenance-order", pk=pk)
            if action == "cancel":
                maint.cancel(order, reason=request.POST.get("reason", ""), **common)
                messages.success(request, "Orden cancelada.")
                return redirect("panel:maintenance-order", pk=pk)
            if action == "close" and form.is_valid():
                maint.close(order, **common, **form.cleaned_data)
                messages.success(request, "Orden cerrada.")
                return redirect("panel:maintenance-order", pk=pk)
        except BusinessError as exc:
            _err(request, exc)
        order.refresh_from_db()
    return render(
        request,
        "panel/maintenance_order.html",
        {
            "o": order,
            "form": form,
            "is_open": order.status in OPEN_STATUSES,
            "planned": order.status == OrderStatus.PLANNED,
            "can_manage": can_manage,
            "show_costs": can(request.roles, "maintenance.costs"),
        },
    )


# ----------------------------------------------------------------- incidentes


class IncidentReportForm(forms.Form):
    type = _choice("Tipo", "Qué pasó.", choices=IncidentType.choices)
    severity = _choice("Gravedad", "Crítica: impide seguir o hay riesgo para personas.", choices=Severity.choices)
    vehicle = _choice("Vehículo", "Opcional.", required=False)
    description = forms.CharField(
        label="Descripción",
        help_text="Qué ocurrió y dónde. No escribas datos médicos ni documentos de las personas.",
        min_length=3,
        max_length=1000,
        widget=forms.Textarea(attrs={"class": INPUT, "rows": 3}),
    )

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["severity"].initial = Severity.MEDIUM
        self.fields["vehicle"].choices = [("", "Ninguno")] + [(str(v.pk), v.plate) for v in _vehicles()]


@tenant_required(action="incident.view_all", module="CORE", write=True)
def incidents(request):
    can_report = can(request.roles, "incident.report")
    form = IncidentReportForm(request.POST or None)
    if request.method == "POST":
        if not can_report:
            messages.error(request, "Tu rol no permite reportar incidentes.")
        elif form.is_valid():
            d = form.cleaned_data
            vehicle = get_object_or_404(_vehicles(), pk=d.pop("vehicle")) if d["vehicle"] else d.pop("vehicle") or None
            inc = incidents_svc.report(
                tenant_id=request.tenant_id, actor=request.user, request=request, vehicle=vehicle, occurred_at=timezone.now(), **d
            )
            messages.success(request, "Incidente reportado.")
            return redirect("panel:incident-detail", pk=inc.pk)
    status = request.GET.get("estado", "abiertos")
    qs = Incident.objects.filter(deleted_at__isnull=True).select_related("vehicle", "reported_by")
    if status == "abiertos":
        qs = qs.exclude(status=IncidentStatus.CLOSED)
    elif status in IncidentStatus.values:
        qs = qs.filter(status=status)
    return render(
        request,
        "panel/incidents.html",
        {
            "rows": qs.order_by("-occurred_at")[:200],
            "form": form,
            "status": status,
            "statuses": IncidentStatus.choices,
            "can_report": can_report and request.subscription_operative,
        },
    )


@tenant_required(action="incident.view_all", module="CORE", write=True)
def incident_detail(request, pk):
    inc = get_object_or_404(Incident.objects.select_related("vehicle", "service", "reported_by"), pk=pk, deleted_at__isnull=True)
    can_manage = can(request.roles, "incident.manage") and request.subscription_operative
    if request.method == "POST":
        try:
            if not can_manage:
                raise BusinessError(status_code=403, code="permission_denied", title="Tu rol no permite gestionar incidentes.")
            common = {"actor": request.user, "request": request}
            if request.POST.get("action") == "order":
                if not can(request.roles, "maintenance.manage") or inc.vehicle is None:
                    raise BusinessError(status_code=403, code="permission_denied", title="No puedes crear la orden de este incidente.")
                order = maint.create_order(
                    tenant_id=request.tenant_id, vehicle=inc.vehicle, incident=inc, title=f"Reparar: {inc.description[:100]}", **common
                )
                messages.success(request, "Orden de mantenimiento creada.")
                return redirect("panel:maintenance-order", pk=order.pk)
            incidents_svc.manage(inc, note=request.POST.get("note", ""), to=request.POST.get("to", ""), **common)
            messages.success(request, "Gestión guardada.")
            return redirect("panel:incident-detail", pk=pk)
        except BusinessError as exc:
            _err(request, exc)
        inc.refresh_from_db()
    modules = request.entitlements.modules if request.entitlements else ()
    return render(
        request,
        "panel/incident_detail.html",
        {
            "i": inc,
            "updates": inc.updates.select_related("author"),
            "photos": inc.photos.all(),
            "orders": inc.orders.all(),
            "next_states": [
                (s.value, "Reabrir" if inc.status == IncidentStatus.CLOSED else s.label) for s in incidents_svc.ALLOWED[inc.status]
            ],
            "can_manage": can_manage,
            "can_order": can_manage and inc.vehicle_id and can(request.roles, "maintenance.manage") and "MAINTENANCE" in modules,
        },
    )


@tenant_required(action="incident.view_all")
def incident_photo(request, pk):
    p = get_object_or_404(IncidentPhoto, pk=pk)
    return _private_file(p.object_key, p.mime, f"foto.{p.object_key.rsplit('.', 1)[-1]}")
