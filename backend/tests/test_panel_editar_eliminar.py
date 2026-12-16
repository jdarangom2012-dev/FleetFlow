"""Editar y eliminar vehículos y conductores, y aprobación de gastos por el Administrador (16-dic-2026)."""

import pytest
from django.test import Client
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.core import context
from apps.dispatch.models import Service
from apps.expenses import services as money
from apps.expenses.models import Expense, ExpenseCategory
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver, Vehicle
from apps.licensing import services as licensing

from .conftest import PASSWORD, add_totp, current_code, make_member, make_tenant

pytestmark = pytest.mark.django_db


def login(t, roles=("OWNER",)):
    u = make_member(t, roles=roles)
    dev = add_totp(u)
    c = Client()
    c.post("/app/ingresar/", {"email": u.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(dev)})
    c.get("/app/empresa/")
    return c, u


def vehicle(t, actor, plate="EDT001"):
    with context.tenant_context(t.id, user_id=actor.pk):
        return fleet.create_vehicle(tenant_id=t.id, actor=actor, plate=plate, type="VAN", capacity=12, odometer_km=100)


def driver(t, **kw):
    with context.tenant_context(t.id):
        return Driver.objects.create(full_name=kw.pop("full_name", "Conductor Ficticio"), **kw)


def assign(c, t, drv, veh):
    """Crea un servicio y lo asigna desde el panel (queda ASIGNADO)."""
    c.post("/app/clientes/", {"name": "Cliente Ficticio"})
    with context.tenant_context(t.id):
        cust = Customer.objects.get()
    start = timezone.localtime() + timezone.timedelta(hours=3)
    c.post(
        "/app/servicios/",
        {
            "customer": str(cust.id),
            "scheduled_start": start.strftime("%Y-%m-%dT%H:%M"),
            "scheduled_end": (start + timezone.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "pickup": "Origen ficticio",
            "destination": "Destino ficticio",
            "passengers_count": 5,
            "fare_cop": 100000,
        },
    )
    with context.tenant_context(t.id):
        s = Service.objects.get()
    c.post(f"/app/servicios/{s.id}/", {"action": "assign", "driver": str(drv.id), "vehicle": str(veh.id)})
    with context.tenant_context(t.id):
        assert Service.objects.get().status == "ASIGNADO"


# ------------------------------------------------------------------ Vehículos


@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_dueno_y_administrador_editan_un_vehiculo(role):
    t = make_tenant()
    c, u = login(t, (role,))
    v = vehicle(t, u)
    html = c.get("/app/vehiculos/").content.decode()
    assert f"/app/vehiculos/{v.id}/editar/" in html and f"/app/vehiculos/{v.id}/eliminar/" in html
    form = c.get(f"/app/vehiculos/{v.id}/editar/").content.decode()
    assert "EDT001" in form and "Guardar cambios" in form
    r = c.post(
        f"/app/vehiculos/{v.id}/editar/",
        {"plate": "edt 999", "type": "BUS", "brand_model": "Marca Ficticia", "capacity": 30, "odometer_km": 1500},
        follow=True,
    )
    assert "Vehículo EDT999 actualizado." in r.content.decode()
    with context.tenant_context(t.id):
        v.refresh_from_db()
        assert (v.plate, v.type, v.capacity, v.odometer_km, v.brand_model) == ("EDT999", "BUS", 30, 1500, "Marca Ficticia")
        ev = AuditEvent.objects.filter(action="Vehículo modificado").get()
        assert ev.changes["plate"] == {"anterior": "EDT001", "nuevo": "EDT999"}


def test_editar_vehiculo_con_placa_repetida_muestra_error():
    t = make_tenant()
    c, u = login(t)
    vehicle(t, u, "REP001")
    v2 = vehicle(t, u, "REP002")
    r = c.post(f"/app/vehiculos/{v2.id}/editar/", {"plate": "REP001", "type": "VAN", "capacity": 12, "odometer_km": 0}, follow=True)
    assert "Ya existe un vehículo con esa placa" in r.content.decode()
    with context.tenant_context(t.id):
        assert Vehicle.objects.get(pk=v2.pk).plate == "REP002"


def test_eliminar_vehiculo_es_logico_y_libera_la_licencia():
    t = make_tenant(max_vehicles=1)
    c, u = login(t)
    v = vehicle(t, u, "DEL001")
    assert c.get(f"/app/vehiculos/{v.id}/eliminar/").status_code == 302  # GET no elimina
    with context.tenant_context(t.id):
        assert licensing.vehicles_in_use(t.id) == 1
    r = c.post(f"/app/vehiculos/{v.id}/eliminar/", follow=True)
    html = r.content.decode()
    assert "Vehículo DEL001 eliminado" in html and "data-ff-confirm" not in html.split("Flota")[1].split("Registrar")[0]
    with context.tenant_context(t.id):
        assert Vehicle.objects.get(pk=v.pk).deleted_at is not None  # se conserva la fila
        assert licensing.vehicles_in_use(t.id) == 0
        assert AuditEvent.objects.filter(action="Vehículo eliminado").exists()
    # La placa queda libre para registrar otro vehículo
    c.post("/app/vehiculos/", {"plate": "DEL001", "type": "VAN", "capacity": 12, "odometer_km": 0})
    with context.tenant_context(t.id):
        assert Vehicle.objects.filter(plate="DEL001", deleted_at__isnull=True).count() == 1


def test_no_se_elimina_vehiculo_ni_conductor_con_servicio_asignado():
    t = make_tenant()
    c, u = login(t)
    du = make_member(t, roles=("DRIVER",))
    v = vehicle(t, u, "USO001")
    d = driver(t, user=du)
    assign(c, t, d, v)
    r = c.post(f"/app/vehiculos/{v.id}/eliminar/", follow=True)
    assert "servicios en curso o asignados" in r.content.decode()
    r = c.post(f"/app/conductores/{d.id}/eliminar/", follow=True)
    assert "Reasígnalos antes de eliminarlo" in r.content.decode()
    r = c.post(f"/app/conductores/{d.id}/editar/", {"full_name": d.full_name, "user": str(du.pk), "status": "INACTIVO"}, follow=True)
    assert "Reasígnalos antes de inactivarlo" in r.content.decode()
    with context.tenant_context(t.id):
        assert Vehicle.objects.get(pk=v.pk).deleted_at is None
        d.refresh_from_db()
        assert d.deleted_at is None and d.status == "ACTIVO"


# ---------------------------------------------------------------- Conductores


def test_editar_conductor_conserva_su_cuenta_y_cambia_datos():
    t = make_tenant()
    c, _ = login(t, ("ADMIN",))
    du = make_member(t, roles=("DRIVER",))
    d = driver(t, user=du, phone="3000000000")
    form = c.get(f"/app/conductores/{d.id}/editar/").content.decode()
    assert f'value="{du.pk}" selected' in form  # su propia cuenta aparece seleccionada
    r = c.post(
        f"/app/conductores/{d.id}/editar/",
        {
            "full_name": "Nombre Corregido",
            "user": str(du.pk),
            "phone": "3111111111",
            "license_category": "C2",
            "license_expiry": "2027-06-30",
            "status": "INACTIVO",
        },
        follow=True,
    )
    assert "Conductor Nombre Corregido actualizado." in r.content.decode()
    with context.tenant_context(t.id):
        d.refresh_from_db()
        assert (d.full_name, d.user_id, d.phone, d.license_category, str(d.license_expiry), d.status) == (
            "Nombre Corregido",
            du.pk,
            "3111111111",
            "C2",
            "2027-06-30",
            "INACTIVO",
        )
        assert AuditEvent.objects.filter(action="Conductor modificado").exists()


def test_conductor_sin_correo_ni_cuenta_se_puede_editar_y_quitar_cuenta():
    t = make_tenant()
    c, _ = login(t)
    du = make_member(t, roles=("DRIVER",))
    d = driver(t, user=du)
    c.post(f"/app/conductores/{d.id}/editar/", {"full_name": d.full_name, "user": "", "status": "ACTIVO"})
    with context.tenant_context(t.id):
        d.refresh_from_db()
        assert d.user_id is None


def test_eliminar_conductor_es_logico_y_conserva_sus_gastos():
    t = make_tenant()
    c, owner = login(t)
    du = make_member(t, roles=("DRIVER",))
    v = vehicle(t, owner)
    d = driver(t, user=du, full_name="Conductor Para Borrar")
    with context.tenant_context(t.id, user_id=du.pk):
        money.ensure_categories(t.id)
        e = money.create_expense(
            tenant_id=t.id,
            actor=du,
            actor_roles={"DRIVER"},
            driver=d,
            vehicle=v,
            category=ExpenseCategory.objects.get(code="PEAJE"),
            amount_cop=9000,
            occurred_at=timezone.now(),
        )
    r = c.post(f"/app/conductores/{d.id}/eliminar/", follow=True)
    html = r.content.decode()
    assert "Conductor Para Borrar eliminado" in html
    with context.tenant_context(t.id):
        assert Driver.objects.get(pk=d.pk).deleted_at is not None
        assert Expense.objects.filter(pk=e.pk).exists()
    # La cuenta queda libre para vincularla a un conductor nuevo
    assert str(du.pk) in c.get("/app/conductores/").content.decode()


# ------------------------------------------------------------------- Permisos


@pytest.mark.parametrize("role", ["DISPATCHER", "FINANCE", "AUDITOR", "DRIVER"])
def test_otros_roles_no_editan_ni_eliminan(role):
    t = make_tenant()
    owner = make_member(t, roles=("OWNER",))
    v = vehicle(t, owner, "PRM001")
    d = driver(t)
    c, _ = login(t, (role,))
    html = c.get("/app/vehiculos/").content.decode()
    assert "/editar/" not in html and "/eliminar/" not in html
    assert c.get(f"/app/vehiculos/{v.id}/editar/").status_code == 403
    assert c.post(f"/app/vehiculos/{v.id}/eliminar/").status_code == 403
    assert c.post(f"/app/conductores/{d.id}/editar/", {"full_name": "X", "status": "ACTIVO"}).status_code == 403
    assert c.post(f"/app/conductores/{d.id}/eliminar/").status_code == 403
    with context.tenant_context(t.id):
        assert Vehicle.objects.get(pk=v.pk).deleted_at is None
        assert Driver.objects.get(pk=d.pk).full_name == "Conductor Ficticio"


def test_no_se_edita_ni_elimina_lo_de_otra_empresa():
    ta, tb = make_tenant(), make_tenant()
    owner_a = make_member(ta, roles=("OWNER",))
    v = vehicle(ta, owner_a, "AJE001")
    d = driver(ta)
    c, _ = login(tb)
    assert c.get(f"/app/vehiculos/{v.id}/editar/").status_code == 404
    c.post(f"/app/vehiculos/{v.id}/eliminar/")
    assert c.get(f"/app/conductores/{d.id}/editar/").status_code == 404
    c.post(f"/app/conductores/{d.id}/eliminar/")
    with context.tenant_context(ta.id):
        assert Vehicle.objects.get(pk=v.pk).deleted_at is None
        assert Driver.objects.get(pk=d.pk).deleted_at is None


# ---------------------------------------------------------------------- Gastos


def test_administrador_aprueba_y_rechaza_gastos_pero_no_los_propios():
    t = make_tenant()
    c, admin = login(t, ("ADMIN",))
    du = make_member(t, roles=("DRIVER",))
    v = vehicle(t, admin)
    d = driver(t, user=du)
    with context.tenant_context(t.id, user_id=du.pk):
        money.ensure_categories(t.id)
        peaje = ExpenseCategory.objects.get(code="PEAJE")

        def mk(actor, roles, amount):
            return money.create_expense(
                tenant_id=t.id,
                actor=actor,
                actor_roles=roles,
                driver=d,
                vehicle=v,
                category=peaje,
                amount_cop=amount,
                occurred_at=timezone.now(),
            )

        e1, e2 = mk(du, {"DRIVER"}, 11000), mk(du, {"DRIVER"}, 12000)
    with context.tenant_context(t.id, user_id=admin.pk):
        own = mk(admin, {"ADMIN"}, 13000)
    html = c.get("/app/gastos/").content.decode()
    assert "Aprobar" in html and "Rechazar" in html
    r = c.post("/app/gastos/", {"expense": str(e1.id), "action": "approve"}, follow=True)
    assert "aprobado" in r.content.decode()
    c.post("/app/gastos/", {"expense": str(e2.id), "action": "reject", "reason": "Factura ilegible"})
    r = c.post("/app/gastos/", {"expense": str(own.id), "action": "approve"}, follow=True)
    assert "Nadie aprueba sus propios gastos" in r.content.decode()
    with context.tenant_context(t.id):
        assert Expense.objects.get(pk=e1.pk).status == "APROBADO"
        assert Expense.objects.get(pk=e2.pk).status == "RECHAZADO"
        assert Expense.objects.get(pk=own.pk).status == "PENDIENTE"


def test_despachador_sigue_sin_ver_gastos():
    t = make_tenant()
    c, _ = login(t, ("DISPATCHER",))
    assert c.get("/app/gastos/").status_code == 403
