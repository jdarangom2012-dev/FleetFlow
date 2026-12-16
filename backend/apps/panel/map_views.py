"""Mapa en vivo, historial, geocercas y alertas (ADR-026)."""

from datetime import date, datetime, time, timedelta
from uuid import UUID

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import can
from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError
from apps.core.middleware import map_csp
from apps.fleet.models import Vehicle
from apps.reports.services import tenant_zone
from apps.tracking import realtime, services
from apps.tracking.models import Geofence, GeofenceEvent, SpeedAlert

from .decorators import tenant_required
from .forms import INPUT


def map_page(request, template, ctx):
    """Página con mapa: CSP acotada y el origen (no la ruta) como referencia, que el servidor de teselas exige."""
    resp = render(request, template, {"tiles": settings.MAP_TILES_URL, "attribution": settings.MAP_ATTRIBUTION, **ctx})
    resp["Content-Security-Policy"] = map_csp()
    resp["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


def fences_json() -> list[dict]:
    return [
        {
            "id": str(g.pk),
            "name": g.name,
            "kind": g.kind,
            "lat": float(g.latitude) if g.latitude is not None else None,
            "lon": float(g.longitude) if g.longitude is not None else None,
            "radius": g.radius_m,
            "ring": g.ring,
            "active": g.active,
        }
        for g in Geofence.objects.filter(deleted_at__isnull=True)
    ]


@tenant_required(action="tracking.view", module="GPS")
def live(request):
    fences = fences_json() if "GEOFENCES" in request.entitlements.modules else []
    return map_page(request, "panel/map_live.html", {"vehicles": services.latest(), "fences": [f for f in fences if f["active"]]})


@tenant_required(action="tracking.view", module="GPS")
def positions(request):
    """Respaldo por consulta cuando el WebSocket no está disponible."""
    return JsonResponse({"vehicles": services.latest()})


@require_POST
@tenant_required(action="tracking.view", module="GPS")
def ticket(request):
    return JsonResponse({"ticket": realtime.issue_ticket(request.user, request.tenant_id)})


@tenant_required(action="tracking.view", module="GPS")
def history(request):
    tz = tenant_zone(request.tenant_id)
    vehicles = list(Vehicle.objects.order_by("plate"))
    day = timezone.now().astimezone(tz).date()
    try:
        if request.GET.get("fecha"):
            day = date.fromisoformat(request.GET["fecha"])
    except ValueError:
        messages.error(request, "La fecha no es válida.")
    selected, data = None, None
    if request.GET.get("vehiculo"):
        try:
            selected = next((v for v in vehicles if v.pk == UUID(request.GET["vehiculo"])), None)
        except ValueError:
            selected = None
    if selected:
        since = datetime.combine(day, time.min, tz)
        try:
            data = services.history(vehicle_id=selected.pk, since=since, until=since + timedelta(days=1))
        except BusinessError as exc:
            messages.error(request, exc.title)
        else:
            audit.record(
                category=Category.DATA,
                action="Historial de recorrido consultado",
                request=request,
                tenant_id=request.tenant_id,
                scope=Scope.TENANT,
                obj=selected,
                changes={"fecha": day.isoformat(), "posiciones": data["points"]},
            )
    fences = fences_json() if "GEOFENCES" in request.entitlements.modules else []
    return map_page(
        request,
        "panel/map_history.html",
        {"vehicles": vehicles, "selected": selected, "day": day, "data": data, "fences": [f for f in fences if f["active"]]},
    )


NUMBERS = ("latitude", "longitude", "radius_m", "speed_limit_kmh")


class GeofenceForm(forms.ModelForm):
    class Meta:
        model = Geofence
        fields = ["name", "latitude", "longitude", "radius_m", "speed_limit_kmh"]
        help_texts = {
            "name": "Como la reconoce tu equipo. Ejemplo: Patio principal.",
            "latitude": "Toca el mapa para marcar el centro o escríbela.",
            "longitude": "Toca el mapa para marcar el centro o escríbela.",
            "radius_m": "Entre 50 y 50.000 metros. Con menos de 100 el GPS del celular puede dar avisos falsos.",
        }
        widgets = {f: forms.NumberInput(attrs={"class": INPUT, "step": "any"}) for f in NUMBERS} | {
            "name": forms.TextInput(attrs={"class": INPUT})
        }


def _audit(request, g, action):
    audit.record(
        category=Category.DATA,
        action=f"Geocerca {action}",
        request=request,
        tenant_id=request.tenant_id,
        scope=Scope.TENANT,
        obj=g,
        changes={"nombre": g.name, "activa": g.active},
    )


@tenant_required(action="tracking.view", module="GEOFENCES")
def geofences(request):
    can_manage = can(request.roles, "geofences.manage")
    form = GeofenceForm()
    if request.method == "POST":
        if not can_manage or not request.subscription_operative:
            messages.error(request, "No puedes modificar geocercas.")
            return redirect("panel:geofences")
        action = request.POST.get("action")
        if action in ("toggle", "delete"):
            try:
                g = Geofence.objects.filter(pk=UUID(request.POST.get("geofence", "")), deleted_at__isnull=True).first()
            except ValueError:
                g = None
            if g is not None and action == "toggle":
                g.active = not g.active
                g.save(update_fields=["active", "updated_at", "version"])
                _audit(request, g, "activada" if g.active else "desactivada")
            elif g is not None:
                g.deleted_at, g.active = timezone.now(), False
                g.save(update_fields=["deleted_at", "active", "updated_at", "version"])
                _audit(request, g, "eliminada")
                messages.success(request, "Geocerca eliminada. Su historial se conserva.")
            return redirect("panel:geofences")
        form = GeofenceForm(request.POST)
        form.instance.tenant_id, form.instance.created_by = request.tenant_id, request.user
        if Geofence.objects.filter(deleted_at__isnull=True).count() >= services.MAX_GEOFENCES:
            messages.error(request, f"El máximo es {services.MAX_GEOFENCES} geocercas.")
        elif form.is_valid():
            try:
                with transaction.atomic():
                    g = form.save()
            except (DatabaseError, ValidationError):
                form.add_error(None, "La forma de la geocerca no es válida.")
            else:
                _audit(request, g, "creada")
                messages.success(request, "Geocerca creada.")
                return redirect("panel:geofences")
    return map_page(
        request,
        "panel/geofences.html",
        {"form": form, "fences": fences_json(), "rows": Geofence.objects.filter(deleted_at__isnull=True), "can_manage": can_manage},
    )


@tenant_required(action="geofences.manage", module="GEOFENCES", write=True)
def geofence_edit(request, pk):
    g = get_object_or_404(Geofence, pk=pk, deleted_at__isnull=True)
    before = {f: getattr(g, f) for f in GeofenceForm.Meta.fields}
    form = GeofenceForm(request.POST or None, instance=g)
    if g.kind != "CIRCULO":  # los polígonos solo cambian nombre y velocidad aquí
        for f in ("latitude", "longitude", "radius_m"):
            form.fields.pop(f)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                g = form.save()
        except (DatabaseError, ValidationError):
            form.add_error(None, "La forma de la geocerca no es válida.")
        else:
            changes = {f: {"anterior": str(v), "nuevo": str(getattr(g, f))} for f, v in before.items() if v != getattr(g, f)}
            audit.record(
                category=Category.DATA,
                action="Geocerca modificada",
                request=request,
                tenant_id=request.tenant_id,
                scope=Scope.TENANT,
                obj=g,
                changes=changes,
            )
            messages.success(request, "Geocerca actualizada.")
            return redirect("panel:geofences")
    return render(
        request, "panel/edit_form.html", {"form": form, "title": f"Editar geocerca {g.name}", "back_url": reverse("panel:geofences")}
    )


@tenant_required(action="tracking.view", module="GEOFENCES")
def alerts(request):
    return render(
        request,
        "panel/map_alerts.html",
        {
            "speed": SpeedAlert.objects.select_related("vehicle", "driver", "geofence")[:100],
            "events": GeofenceEvent.objects.select_related("vehicle", "geofence", "trip__assignment__driver")[:100],
        },
    )
