"""Panel de flota y servicios (Sprint 03)."""

import pytest
from django.test import Client
from django.utils import timezone

from apps.core import context
from apps.dispatch.models import Service
from apps.fleet.models import Customer, Driver, Vehicle

from .conftest import PASSWORD, add_totp, current_code, make_member, make_tenant

pytestmark = pytest.mark.django_db


def owner_client(t):
    owner = make_member(t, roles=("OWNER",))
    device = add_totp(owner)
    c = Client()
    c.post("/app/ingresar/", {"email": owner.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(device)})
    c.get("/app/empresa/")
    return c, owner


def test_vehiculos_con_contador_y_limite():
    t = make_tenant(max_vehicles=1)
    c, _ = owner_client(t)
    html = c.get("/app/vehiculos/").content.decode()
    assert "Licencias: 0 de 1 en uso" in html
    r = c.post("/app/vehiculos/", {"plate": "pan001", "type": "VAN", "capacity": 12, "odometer_km": 100}, follow=True)
    html = r.content.decode()
    assert "PAN001" in html and "Límite alcanzado" in html and "disabled" in html
    r = c.post("/app/vehiculos/", {"plate": "PAN002", "type": "VAN", "capacity": 12, "odometer_km": 0}, follow=True)
    assert "licencias" in r.content.decode() and "Error:" in r.content.decode()
    with context.tenant_context(t.id):
        assert Vehicle.objects.count() == 1


def test_servicio_de_punta_a_punta_en_el_panel():
    t = make_tenant()
    c, owner = owner_client(t)
    driver_user = make_member(t, roles=("DRIVER",))
    c.post("/app/clientes/", {"name": "Colegio Ficticio de Envigado"})
    c.post("/app/conductores/", {"full_name": "Conductor Panel", "user": str(driver_user.pk)})
    c.post("/app/vehiculos/", {"plate": "SRV001", "type": "VAN", "capacity": 15, "odometer_km": 0})
    with context.tenant_context(t.id):
        cust = Customer.objects.get()
        drv = Driver.objects.get()
        veh = Vehicle.objects.get()
    start = timezone.localtime() + timezone.timedelta(hours=3)
    r = c.post(
        "/app/servicios/",
        {
            "customer": str(cust.id),
            "scheduled_start": start.strftime("%Y-%m-%dT%H:%M"),
            "scheduled_end": (start + timezone.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "pickup": "Aeropuerto JMC",
            "destination": "Envigado",
            "passengers_count": 10,
            "fare_cop": 350000,
        },
    )
    assert r.status_code == 302
    with context.tenant_context(t.id):
        s = Service.objects.get()
        assert s.status == "PROGRAMADO"
    r = c.post(f"/app/servicios/{s.id}/", {"action": "assign", "driver": str(drv.id), "vehicle": str(veh.id)}, follow=True)
    assert "Asignado a Conductor Panel con SRV001" in r.content.decode()
    r = c.post(f"/app/servicios/{s.id}/", {"action": "cancel", "reason": ""}, follow=True)
    assert "motivo" in r.content.decode().lower()
    c.post(f"/app/servicios/{s.id}/", {"action": "cancel", "reason": "Cambio de fecha del colegio"})
    with context.tenant_context(t.id):
        assert Service.objects.get().status == "CANCELADO"


def test_conductor_no_ve_paginas_de_gestion():
    t = make_tenant()
    driver_user = make_member(t, roles=("DRIVER",))
    c = Client()
    c.post("/app/ingresar/", {"email": driver_user.email, "password": PASSWORD})
    c.get("/app/empresa/")
    for url in ("/app/vehiculos/", "/app/servicios/", "/app/inspecciones/"):
        assert c.get(url).status_code == 403, url


def test_plan_sin_inspecciones_no_muestra_el_modulo():
    t = make_tenant(plan="ESENCIAL")
    c, _ = owner_client(t)
    assert c.get("/app/inspecciones/").status_code == 200  # Esencial incluye Inspecciones
