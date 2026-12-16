"""Panel empresarial: vehículos, conductores, clientes, servicios e inspecciones (Sprint 03)."""

from datetime import timedelta

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Membership, MembershipRole
from apps.accounts.permissions import can
from apps.core.errors import BusinessError
from apps.dispatch import services as dispatch
from apps.dispatch.models import Service, ServiceStatus
from apps.documents.services import warnings_for
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver, PersonStatus, Vehicle, VehicleStatus, VehicleType
from apps.inspections import services as inspections
from apps.inspections.models import Inspection, InspectionResult
from apps.licensing import services as licensing

from .decorators import tenant_required
from .forms import INPUT


def _err(request, exc: BusinessError):
    messages.error(request, str(exc.detail))


# ---------------------------------------------------------------- Vehículos


class VehicleForm(forms.Form):
    plate = forms.CharField(
        label="Placa",
        max_length=10,
        help_text="Sin espacios. Ejemplo: ABC123. Única en tu empresa.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    type = forms.ChoiceField(
        label="Tipo", choices=VehicleType.choices, help_text="Clase de vehículo.", widget=forms.Select(attrs={"class": INPUT})
    )
    brand_model = forms.CharField(
        label="Marca y línea",
        max_length=80,
        required=False,
        help_text="Ejemplo: Renault Master.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    capacity = forms.IntegerField(
        label="Capacidad (pasajeros)",
        min_value=1,
        max_value=80,
        help_text="Puestos para pasajeros, sin contar al conductor.",
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )
    odometer_km = forms.IntegerField(
        label="Odómetro (km)",
        min_value=0,
        initial=0,
        help_text="Lectura actual del tablero.",
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )


@tenant_required(action="fleet.view", module="CORE")
def vehicles(request):
    can_manage = can(request.roles, "vehicles.manage")
    form = VehicleForm(request.POST or None)
    if request.method == "POST":
        if not can_manage:
            messages.error(request, "Tu rol no permite registrar vehículos.")
        elif form.is_valid():
            try:
                fleet.create_vehicle(tenant_id=request.tenant_id, actor=request.user, request=request, **form.cleaned_data)
                messages.success(request, f"Vehículo {form.cleaned_data['plate'].upper()} registrado.")
                return redirect("panel:vehicles")
            except BusinessError as exc:
                _err(request, exc)
    sub = licensing.current_subscription(request.tenant_id)
    used = licensing.vehicles_in_use(request.tenant_id)
    mx = sub.max_vehicles if sub else 0
    return render(
        request,
        "panel/vehicles.html",
        {
            "form": form,
            "vehicles": Vehicle.objects.filter(deleted_at__isnull=True).order_by("plate"),
            "used": used,
            "max": mx,
            "pct": int(used * 100 / mx) if mx else 100,
            "at_limit": used >= mx,
            "can_manage": can_manage,
            "statuses": VehicleStatus.choices,
        },
    )


@tenant_required(action="vehicles.manage", write=True)
def vehicle_status(request, pk):
    if request.method == "POST":
        v = get_object_or_404(Vehicle, pk=pk, deleted_at__isnull=True)
        try:
            fleet.change_vehicle_status(v, request.POST.get("status", ""), actor=request.user, request=request)
            messages.success(request, f"{v.plate}: estado actualizado.")
        except BusinessError as exc:
            _err(request, exc)
    return redirect("panel:vehicles")


@tenant_required(action="vehicles.manage", write=True)
def vehicle_edit(request, pk):
    v = get_object_or_404(Vehicle, pk=pk, deleted_at__isnull=True)
    initial = {f: getattr(v, f) for f in fleet.EDITABLE_VEHICLE_FIELDS}
    form = VehicleForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            fleet.update_vehicle(v, actor=request.user, request=request, **form.cleaned_data)
            messages.success(request, f"Vehículo {fleet.normalize_plate(form.cleaned_data['plate'])} actualizado.")
            return redirect("panel:vehicles")
        except BusinessError as exc:
            _err(request, exc)
    return render(
        request, "panel/edit_form.html", {"form": form, "title": f"Editar vehículo {v.plate}", "back_url": reverse("panel:vehicles")}
    )


@tenant_required(action="vehicles.manage", write=True)
def vehicle_delete(request, pk):
    if request.method == "POST":
        v = get_object_or_404(Vehicle, pk=pk, deleted_at__isnull=True)
        try:
            fleet.delete_vehicle(v, actor=request.user, request=request)
            messages.success(request, f"Vehículo {v.plate} eliminado. Su historial se conserva y su licencia quedó libre.")
        except BusinessError as exc:
            _err(request, exc)
    return redirect("panel:vehicles")


# --------------------------------------------------------------- Conductores


class DriverForm(forms.Form):
    full_name = forms.CharField(
        label="Nombre completo", max_length=150, help_text="Como aparece en la licencia.", widget=forms.TextInput(attrs={"class": INPUT})
    )
    user = forms.ChoiceField(
        label="Usuario con el que entra a la app",
        required=False,
        help_text="Una persona de Usuarios con el rol Conductor que aún no está vinculada a otro conductor.",
        widget=forms.Select(attrs={"class": INPUT}),
    )
    phone = forms.CharField(
        label="Teléfono",
        max_length=20,
        required=False,
        help_text="Para emergencias en ruta.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    license_category = forms.CharField(
        label="Categoría de licencia",
        max_length=4,
        required=False,
        help_text="Ejemplo: C1, C2.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    license_expiry = forms.DateField(
        label="Vencimiento de la licencia",
        required=False,
        help_text="FleetFlow avisa a 30, 15 y 7 días; no certifica su validez legal.",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"class": INPUT, "type": "date"}),
    )

    def __init__(self, *args, user_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].choices = [("", "— Sin cuenta —"), *user_choices]


def _driver_user_choices(tenant_id):
    taken = set(Driver.objects.filter(user__isnull=False, deleted_at__isnull=True).values_list("user_id", flat=True))
    ids = MembershipRole.objects.filter(role="DRIVER").values_list("membership__user_id", flat=True)
    users = Membership.objects.filter(user_id__in=ids, status="ACTIVA").select_related("user")
    return [(str(m.user_id), m.user.full_name or m.user.login_name) for m in users if m.user_id not in taken]


ACCESS_NEW, ACCESS_EXISTING, ACCESS_NONE = "nuevo", "existente", "ninguno"


class DriverCreateForm(DriverForm):
    """Registrar conductor y, en el mismo paso, su usuario para la app (Juan, 16-dic-2026)."""

    access = forms.ChoiceField(
        label="Acceso a la app",
        choices=[
            (ACCESS_NEW, "Crearle usuario y contraseña ahora (recomendado)"),
            (ACCESS_EXISTING, "Ya tiene usuario en FleetFlow: vincularlo"),
            (ACCESS_NONE, "Sin acceso por ahora"),
        ],
        initial=ACCESS_NEW,
        required=False,
        help_text="Con usuario, el conductor ve sus servicios y registra gastos en el celular.",
        widget=forms.RadioSelect,
    )
    username = forms.CharField(
        label="Usuario (opcional)",
        max_length=30,
        required=False,
        help_text="Con este nombre ingresa a la app. Si lo dejas vacío lo creamos del nombre, por ejemplo carlos.rios.",
        widget=forms.TextInput(attrs={"class": INPUT, "autocapitalize": "none", "autocomplete": "off"}),
    )
    field_order = ["full_name", "phone", "license_category", "license_expiry", "access", "username", "user"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].help_text = "Solo si elegiste «Ya tiene usuario». " + self.fields["user"].help_text
        self.fields["phone"].help_text = "Para emergencias en ruta y para enviarle por WhatsApp sus datos de acceso."
        if len(self.fields["user"].choices) <= 1:  # no hay cuentas para vincular
            self.fields["access"].choices = [c for c in self.fields["access"].choices if c[0] != ACCESS_EXISTING]
            del self.fields["user"]

    def clean_username(self):
        return (self.cleaned_data.get("username") or "").strip().lower()

    def clean(self):
        d = super().clean()
        if not d.get("access"):  # formularios sin la opción (integraciones anteriores): se respeta lo enviado
            d["access"] = ACCESS_EXISTING if d.get("user") else ACCESS_NONE
        if d.get("access") == ACCESS_EXISTING and not d.get("user"):
            self.add_error("user", "Elige el usuario que ya tiene.")
        return d


def _drivers_page(request, form, created=None):
    resp = render(
        request,
        "panel/drivers.html",
        {
            "form": form,
            "drivers": Driver.objects.filter(deleted_at__isnull=True).select_related("user"),
            "can_manage": can(request.roles, "drivers.manage"),
            "today": timezone.localdate(),
            "created": created,
        },
    )
    if created:
        resp["Cache-Control"] = "no-store"  # la contraseña temporal no se guarda en el navegador
    return resp


def _new_driver_access(request, *, full_name, username="", phone="", driver=None):
    """Crea el usuario con rol Conductor (y la ficha si no existe). Devuelve los datos de acceso para mostrar una vez."""
    from apps.accounts import members

    from .views import _access_message

    user, password = members.create_member(
        tenant_id=request.tenant_id,
        full_name=full_name,
        username=username,
        roles=["DRIVER"],
        phone=phone,
        driver=driver,
        actor=request.user,
        request=request,
    )
    return user, _access_message(request, user, password)


@tenant_required(action="fleet.view", module="CORE")
def drivers(request):
    from apps.accounts import members

    can_manage = can(request.roles, "drivers.manage")
    form = DriverCreateForm(request.POST or None, user_choices=_driver_user_choices(request.tenant_id))
    if request.method == "POST" and can_manage and request.subscription_operative and form.is_valid():
        data = dict(form.cleaned_data)
        access, username = data.pop("access"), data.pop("username")
        user_id = data.pop("user", None) or None
        if access == ACCESS_NEW:
            try:
                with transaction.atomic():
                    user, created = _new_driver_access(request, full_name=data["full_name"], username=username, phone=data["phone"])
                    Driver.objects.filter(user=user, deleted_at__isnull=True).update(
                        license_category=data["license_category"], license_expiry=data["license_expiry"]
                    )
            except members.MemberError as exc:
                form.add_error("username" if "usuario" in str(exc).lower() else None, str(exc))
            else:
                messages.success(request, f"Conductor {data['full_name']} registrado con acceso a la app. Envíale sus datos.")
                return _drivers_page(request, DriverCreateForm(user_choices=_driver_user_choices(request.tenant_id)), created)
        else:
            Driver.objects.create(**data, user_id=user_id if access == ACCESS_EXISTING else None)
            messages.success(request, f"Conductor {data['full_name']} registrado.")
            return redirect("panel:drivers")
    return _drivers_page(request, form)


@require_POST
@tenant_required(action="drivers.manage", write=True)
def driver_access(request, pk):
    """«Crear acceso a la app» para un conductor que se registró sin usuario."""
    from apps.accounts import members

    d = get_object_or_404(Driver, pk=pk, deleted_at__isnull=True)
    if d.user_id:
        messages.info(request, f"{d.full_name} ya tiene usuario. Si olvidó la contraseña, dale una nueva en Usuarios.")
        return redirect("panel:drivers")
    try:
        with transaction.atomic():
            _, created = _new_driver_access(request, full_name=d.full_name, phone=d.phone, driver=d)
    except members.MemberError as exc:
        messages.error(request, str(exc))
        return redirect("panel:drivers")
    messages.success(request, f"{d.full_name} ya tiene acceso a la app. Envíale sus datos.")
    return _drivers_page(request, DriverCreateForm(user_choices=_driver_user_choices(request.tenant_id)), created)


class DriverEditForm(DriverForm):
    status = forms.ChoiceField(
        label="Estado",
        choices=PersonStatus.choices,
        help_text="Inactivo: no se le pueden asignar servicios. Su historial se conserva.",
        widget=forms.Select(attrs={"class": INPUT}),
    )


@tenant_required(action="drivers.manage", write=True)
def driver_edit(request, pk):
    d = get_object_or_404(Driver.objects.select_related("user"), pk=pk, deleted_at__isnull=True)
    choices = _driver_user_choices(request.tenant_id)
    if d.user_id and str(d.user_id) not in {c[0] for c in choices}:
        choices.insert(0, (str(d.user_id), d.user.full_name or d.user.login_name))
    initial = {
        "full_name": d.full_name,
        "user": str(d.user_id) if d.user_id else "",
        "phone": d.phone,
        "license_category": d.license_category,
        "license_expiry": d.license_expiry,
        "status": d.status,
    }
    form = DriverEditForm(request.POST or None, initial=initial, user_choices=choices)
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        user = data.pop("user") or None
        data["user_id"] = user
        try:
            fleet.update_driver(d, actor=request.user, request=request, **data)
            messages.success(request, f"Conductor {data['full_name']} actualizado.")
            return redirect("panel:drivers")
        except BusinessError as exc:
            _err(request, exc)
    return render(
        request, "panel/edit_form.html", {"form": form, "title": f"Editar conductor {d.full_name}", "back_url": reverse("panel:drivers")}
    )


@tenant_required(action="drivers.manage", write=True)
def driver_delete(request, pk):
    if request.method == "POST":
        d = get_object_or_404(Driver, pk=pk, deleted_at__isnull=True)
        try:
            fleet.delete_driver(d, actor=request.user, request=request)
            messages.success(request, f"Conductor {d.full_name} eliminado. Sus gastos y servicios anteriores se conservan.")
        except BusinessError as exc:
            _err(request, exc)
    return redirect("panel:drivers")


# ------------------------------------------------------------------ Clientes


class CustomerForm(forms.Form):
    name = forms.CharField(
        label="Nombre o razón social",
        max_length=150,
        help_text="Ejemplo: Colegio Ficticio de Envigado.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    contact_name = forms.CharField(
        label="Persona de contacto",
        max_length=150,
        required=False,
        help_text="Quien coordina los servicios.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    phone = forms.CharField(
        label="Teléfono",
        max_length=20,
        required=False,
        help_text="Contacto mínimo necesario.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    nit = forms.CharField(
        label="NIT",
        max_length=20,
        required=False,
        help_text="Opcional; se usará en facturación.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )


@tenant_required(action="fleet.view", module="CORE")
def customers(request):
    can_manage = can(request.roles, "customers.manage")
    form = CustomerForm(request.POST or None)
    if request.method == "POST" and can_manage and request.subscription_operative and form.is_valid():
        Customer.objects.create(**form.cleaned_data)
        messages.success(request, f"Cliente {form.cleaned_data['name']} registrado.")
        return redirect("panel:customers")
    return render(
        request,
        "panel/customers.html",
        {"form": form, "customers": Customer.objects.filter(deleted_at__isnull=True).order_by("name"), "can_manage": can_manage},
    )


@tenant_required(action="customers.manage", write=True)
def customer_edit(request, pk):
    cu = get_object_or_404(Customer, pk=pk, deleted_at__isnull=True)
    form = CustomerForm(request.POST or None, initial={f: getattr(cu, f) for f in fleet.EDITABLE_CUSTOMER_FIELDS})
    if request.method == "POST" and form.is_valid():
        fleet.update_customer(cu, actor=request.user, request=request, **form.cleaned_data)
        messages.success(request, f"Cliente {cu.name} actualizado.")
        return redirect("panel:customers")
    return render(
        request, "panel/edit_form.html", {"form": form, "title": f"Editar cliente {cu.name}", "back_url": reverse("panel:customers")}
    )


@tenant_required(action="customers.manage", write=True)
def customer_delete(request, pk):
    if request.method == "POST":
        cu = get_object_or_404(Customer, pk=pk, deleted_at__isnull=True)
        try:
            fleet.delete_customer(cu, actor=request.user, request=request)
            messages.success(request, f"Cliente {cu.name} eliminado. Sus servicios anteriores se conservan.")
        except BusinessError as exc:
            _err(request, exc)
    return redirect("panel:customers")


# ----------------------------------------------------------------- Servicios


class ServiceForm(forms.Form):
    customer = forms.ChoiceField(label="Cliente", help_text="Quién solicita el servicio.", widget=forms.Select(attrs={"class": INPUT}))
    scheduled_start = forms.DateTimeField(
        label="Inicio",
        help_text="Hora de recogida (hora de Colombia).",
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"class": INPUT, "type": "datetime-local"}),
    )
    scheduled_end = forms.DateTimeField(
        label="Fin estimado",
        help_text="Se usa para evitar asignar el mismo conductor o vehículo en horarios cruzados.",
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"class": INPUT, "type": "datetime-local"}),
    )
    pickup = forms.CharField(
        label="Recogida",
        max_length=200,
        help_text="Dirección de recogida. Ejemplo: Aeropuerto JMC, Rionegro.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    destination = forms.CharField(
        label="Destino", max_length=200, help_text="Dirección de destino.", widget=forms.TextInput(attrs={"class": INPUT})
    )
    passengers_count = forms.IntegerField(
        label="Pasajeros",
        min_value=1,
        max_value=80,
        initial=1,
        help_text="Solo la cantidad; no se registran datos personales de pasajeros.",
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )
    fare_cop = forms.IntegerField(
        label="Tarifa (COP)",
        min_value=0,
        initial=0,
        help_text="Valor acordado con el cliente, en pesos sin decimales.",
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )
    reference = forms.CharField(
        label="Referencia",
        max_length=60,
        required=False,
        help_text="Código del cliente o de la reserva.",
        widget=forms.TextInput(attrs={"class": INPUT}),
    )
    notes = forms.CharField(
        label="Indicaciones",
        max_length=500,
        required=False,
        help_text="Lo que el conductor debe saber. Ejemplo: esperar en la puerta 3.",
        widget=forms.Textarea(attrs={"class": INPUT, "rows": 2}),
    )

    def __init__(self, *args, customers=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].choices = [(str(c.id), c.name) for c in customers]

    def clean(self):
        d = super().clean()
        if d.get("scheduled_start") and d.get("scheduled_end") and d["scheduled_end"] <= d["scheduled_start"]:
            self.add_error("scheduled_end", "Debe ser posterior al inicio.")
        return d


@tenant_required(action="services.view", module="CORE")
def services_list(request):
    # Agendar (crear) y la tarifa: solo Dueño y Administrador (Juan, 10-dic-2026). El Despachador ve y asigna.
    can_schedule = can(request.roles, "services.schedule")
    can_billing = can(request.roles, "services.billing")
    customers_qs = Customer.objects.filter(deleted_at__isnull=True)
    initial = {"scheduled_start": timezone.localtime() + timedelta(hours=2), "scheduled_end": timezone.localtime() + timedelta(hours=4)}
    form = ServiceForm(request.POST or None, customers=customers_qs, initial=initial)
    if not can_billing:
        form.fields.pop("fare_cop")
    if request.method == "POST":
        if not can_schedule or not request.subscription_operative:
            messages.error(request, "Solo el Administrador puede agendar servicios.")
        elif form.is_valid():
            d = form.cleaned_data
            try:
                s = dispatch.create_service(
                    tenant_id=request.tenant_id,
                    actor=request.user,
                    request=request,
                    stops=[{"kind": "RECOGIDA", "address": d["pickup"]}, {"kind": "DESTINO", "address": d["destination"]}],
                    customer=customers_qs.get(pk=d["customer"]),
                    scheduled_start=d["scheduled_start"],
                    scheduled_end=d["scheduled_end"],
                    passengers_count=d["passengers_count"],
                    fare_cop=d.get("fare_cop") or 0,
                    reference=d["reference"],
                    notes=d["notes"],
                )
                dispatch.transition(s, ServiceStatus.SCHEDULED, actor=request.user, actor_roles=request.roles, request=request)
                when = timezone.localtime(s.scheduled_start)
                messages.success(request, f"Servicio agendado para el {when:%d/%m/%Y a las %H:%M}. Ahora asígnale conductor y vehículo.")
                return redirect("panel:service-detail", pk=s.pk)
            except BusinessError as exc:
                _err(request, exc)
    view = "anteriores" if request.GET.get("ver") == "anteriores" else "proximos"
    status = request.GET.get("estado", "")
    date_from, date_to = request.GET.get("desde", ""), request.GET.get("hasta", "")
    invoiced = request.GET.get("facturado", "") if can_billing else ""
    today_start = dispatch.local_day_start(timezone.localdate())
    qs = Service.objects.select_related("customer").prefetch_related("assignments__driver", "assignments__vehicle")
    if view == "proximos":
        qs = qs.filter(scheduled_start__gte=today_start).order_by("scheduled_start")
    else:
        qs = qs.filter(scheduled_start__lt=today_start).order_by("-scheduled_start")
    qs = dispatch.filter_by_dates(qs, date_from, date_to)
    if status:
        qs = qs.filter(status=status)
    if invoiced in ("si", "no"):
        qs = qs.filter(invoiced=invoiced == "si").exclude(status=ServiceStatus.CANCELLED)
    services = list(qs[:300])
    for s in services:
        s.local_day = timezone.localtime(s.scheduled_start).date()
    return render(
        request,
        "panel/services.html",
        {
            "form": form,
            "services": services,
            "can_manage": can_schedule,
            "can_billing": can_billing,
            "statuses": ServiceStatus.choices,
            "status": status,
            "view": view,
            "desde": date_from,
            "hasta": date_to,
            "facturado": invoiced,
            "today": timezone.localdate(),
            "tomorrow": timezone.localdate() + timedelta(days=1),
            "no_customers": not customers_qs.exists(),
        },
    )


class BillingForm(forms.Form):
    fare_cop = forms.IntegerField(
        label="Tarifa (COP)",
        min_value=0,
        max_value=999_999_999,
        help_text="Valor acordado con el cliente, en pesos sin decimales.",
        widget=forms.NumberInput(attrs={"class": INPUT}),
    )
    invoiced = forms.BooleanField(label="Facturado", required=False, help_text="Márcalo cuando ya le facturaste este servicio al cliente.")


@tenant_required(action="services.view", module="CORE")
def service_detail(request, pk):
    service = get_object_or_404(Service.objects.select_related("customer"), pk=pk)
    can_manage = can(request.roles, "services.manage")
    can_billing = can(request.roles, "services.billing")
    billing_form = BillingForm(initial={"fare_cop": service.fare_cop, "invoiced": service.invoiced})
    if request.method == "POST" and request.POST.get("action") == "billing":
        billing_form = BillingForm(request.POST)
        if not can_billing:
            messages.error(request, "Solo el Administrador o el Dueño manejan la facturación.")
        elif billing_form.is_valid():
            try:
                dispatch.set_billing(service, actor=request.user, actor_roles=request.roles, request=request, **billing_form.cleaned_data)
                messages.success(request, "Facturación guardada.")
                return redirect("panel:service-detail", pk=pk)
            except BusinessError as exc:
                _err(request, exc)
    elif request.method == "POST" and can_manage and request.subscription_operative:
        action = request.POST.get("action")
        try:
            if action == "assign":
                driver = get_object_or_404(Driver, pk=request.POST.get("driver"), deleted_at__isnull=True)
                vehicle = get_object_or_404(Vehicle, pk=request.POST.get("vehicle"), deleted_at__isnull=True)
                dispatch.assign(service, driver=driver, vehicle=vehicle, actor=request.user, request=request)
                messages.success(request, f"Asignado a {driver.full_name} con {vehicle.plate}.")
                on = timezone.localtime(service.scheduled_start).date()
                for w in warnings_for(request.tenant_id, vehicle=vehicle, driver=driver, on=on):
                    messages.warning(request, f"Revisa antes de salir. {w}")
            elif action == "cancel":
                odo = request.POST.get("odometer_km")
                dispatch.transition(
                    service,
                    ServiceStatus.CANCELLED,
                    actor=request.user,
                    actor_roles=request.roles,
                    reason=request.POST.get("reason", ""),
                    odometer_km=int(odo) if odo else None,
                    request=request,
                )
                messages.success(request, "Servicio cancelado.")
        except BusinessError as exc:
            _err(request, exc)
        return redirect("panel:service-detail", pk=pk)
    assignment = dispatch.current_assignment(service)
    return render(
        request,
        "panel/service_detail.html",
        {
            "s": service,
            "assignment": assignment,
            "stops": service.stops.order_by("sequence"),
            "events": service.events.select_related("actor").order_by("occurred_at"),
            "trip": service.trips.order_by("-started_at").first(),
            "drivers": Driver.objects.filter(deleted_at__isnull=True, status="ACTIVO"),
            "vehicles": Vehicle.objects.filter(deleted_at__isnull=True, status=VehicleStatus.ACTIVE),
            "can_manage": can_manage,
            "can_billing": can_billing,
            "billing_form": billing_form,
            "can_assign": can_manage and service.status in (ServiceStatus.SCHEDULED, ServiceStatus.ASSIGNED),
            "can_cancel": can_manage and service.status not in (ServiceStatus.FINISHED, ServiceStatus.CANCELLED),
            "can_edit": can(request.roles, "services.schedule") and service.status in dispatch.EDITABLE_STATUSES,
            "can_delete": can(request.roles, "services.schedule")
            and service.status in dispatch.DELETABLE_STATUSES
            and not service.trips.exists()
            and not service.invoiced,
        },
    )


@tenant_required(action="services.schedule", module="CORE", write=True)
def service_edit(request, pk):
    service = get_object_or_404(Service.objects.select_related("customer"), pk=pk)
    back = reverse("panel:service-detail", kwargs={"pk": pk})
    if service.status not in dispatch.EDITABLE_STATUSES:
        messages.error(request, "Solo se modifican servicios que aún no empiezan. Si ya está en curso, cancélalo con un motivo.")
        return redirect(back)
    customers_qs = Customer.objects.filter(deleted_at__isnull=True)
    if service.customer.deleted_at is not None:
        customers_qs = Customer.objects.filter(pk=service.customer_id) | customers_qs
    stops = list(service.stops.order_by("sequence"))
    initial = {
        "customer": str(service.customer_id),
        "scheduled_start": timezone.localtime(service.scheduled_start),
        "scheduled_end": timezone.localtime(service.scheduled_end),
        "pickup": stops[0].address if stops else "",
        "destination": stops[-1].address if len(stops) > 1 else "",
        "passengers_count": service.passengers_count,
        "reference": service.reference,
        "notes": service.notes,
    }
    form = ServiceForm(request.POST or None, customers=customers_qs, initial=initial)
    form.fields.pop("fare_cop")  # la tarifa se cambia en «Facturación» del detalle
    if request.method == "POST" and form.is_valid():
        d = dict(form.cleaned_data)
        d["customer"] = customers_qs.get(pk=d["customer"])
        try:
            dispatch.update_service(service, actor=request.user, request=request, **d)
            messages.success(request, "Servicio actualizado.")
            return redirect(back)
        except BusinessError as exc:
            _err(request, exc)
    return render(request, "panel/edit_form.html", {"form": form, "title": "Editar servicio", "back_url": back})


@tenant_required(action="services.schedule", module="CORE", write=True)
def service_delete(request, pk):
    service = get_object_or_404(Service, pk=pk)
    if request.method != "POST":
        return redirect("panel:service-detail", pk=pk)
    try:
        dispatch.delete_service(service, actor=request.user, request=request)
        messages.success(request, "Servicio eliminado.")
        return redirect("panel:services")
    except BusinessError as exc:
        _err(request, exc)
        return redirect("panel:service-detail", pk=pk)


# ------------------------------------------------------------- Inspecciones


@tenant_required(action="inspection.view", module="INSPECTIONS")
def inspections_list(request):
    can_resolve = can(request.roles, "inspection.resolve")
    if request.method == "POST" and can_resolve:
        insp = get_object_or_404(Inspection, pk=request.POST.get("inspection"))
        try:
            inspections.resolve(insp, actor=request.user, note=request.POST.get("note", ""), request=request)
            messages.success(request, f"Hallazgo de {insp.vehicle.plate} resuelto: el vehículo puede salir.")
        except BusinessError as exc:
            _err(request, exc)
        return redirect("panel:inspections")
    qs = Inspection.objects.select_related("vehicle", "driver").prefetch_related("items").order_by("-performed_at")[:100]
    pending = [i for i in qs if i.result == InspectionResult.CRITICAL and i.resolved_at is None]
    return render(request, "panel/inspections.html", {"pending": pending, "recent": qs, "can_resolve": can_resolve})
