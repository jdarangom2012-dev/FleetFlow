"""Editar y eliminar servicios y clientes desde el panel (16-dic-2026)."""

import pytest
from django.test import Client
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.core import context
from apps.dispatch import services as dispatch
from apps.dispatch.models import Service
from apps.fleet import services as fleet
from apps.fleet.models import Customer, Driver
from apps.sync.models import ChangeLog

from .conftest import PASSWORD, add_totp, current_code, make_member, make_tenant

pytestmark = pytest.mark.django_db
FMT = "%Y-%m-%dT%H:%M"


def login(t, roles=("OWNER",)):
    u = make_member(t, roles=roles)
    dev = add_totp(u)
    c = Client()
    c.post("/app/ingresar/", {"email": u.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(dev)})
    c.get("/app/empresa/")
    return c, u


def customer(t, name="Cliente Ficticio"):
    with context.tenant_context(t.id):
        return Customer.objects.create(name=name)


def service(c, t, cust, hours=3):
    start = timezone.localtime() + timezone.timedelta(hours=hours)
    c.post(
        "/app/servicios/",
        {
            "customer": str(cust.id),
            "scheduled_start": start.strftime(FMT),
            "scheduled_end": (start + timezone.timedelta(hours=2)).strftime(FMT),
            "pickup": "Origen ficticio",
            "destination": "Destino ficticio",
            "passengers_count": 5,
            "fare_cop": 100000,
        },
    )
    with context.tenant_context(t.id):
        return Service.objects.order_by("-created_at").first()


def edit_data(cust, start, **kw):
    return {
        "customer": str(cust.id),
        "scheduled_start": start.strftime(FMT),
        "scheduled_end": (start + timezone.timedelta(hours=2)).strftime(FMT),
        "pickup": "Origen corregido",
        "destination": "Destino corregido",
        "passengers_count": 8,
        "reference": "REF-9",
        "notes": "Puerta 3",
        **kw,
    }


def driver_and_vehicle(t, owner, plate="SVC001", capacity=12):
    du = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        v = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate=plate, type="VAN", capacity=capacity)
        d = Driver.objects.create(full_name=f"Conductor {plate}", user=du)
    return du, d, v


# ------------------------------------------------------------------ Clientes


@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_editar_y_eliminar_cliente(role):
    t = make_tenant()
    c, _ = login(t, (role,))
    cu = customer(t)
    html = c.get("/app/clientes/").content.decode()
    assert f"/app/clientes/{cu.id}/editar/" in html and f"/app/clientes/{cu.id}/eliminar/" in html
    r = c.post(
        f"/app/clientes/{cu.id}/editar/",
        {"name": "Cliente Corregido", "contact_name": "Ana", "phone": "3001112233", "nit": "900"},
        follow=True,
    )
    assert "Cliente Cliente Corregido actualizado." in r.content.decode()
    r = c.post(f"/app/clientes/{cu.id}/eliminar/", follow=True)
    assert "Cliente Cliente Corregido eliminado" in r.content.decode()
    with context.tenant_context(t.id):
        cu.refresh_from_db()
        assert (cu.name, cu.nit) == ("Cliente Corregido", "900") and cu.deleted_at is not None
        assert AuditEvent.objects.filter(action__in=["Cliente modificado", "Cliente eliminado"]).count() == 2


def test_no_se_elimina_cliente_con_servicios_agendados():
    t = make_tenant()
    c, _ = login(t)
    cu = customer(t)
    service(c, t, cu)
    r = c.post(f"/app/clientes/{cu.id}/eliminar/", follow=True)
    assert "servicios agendados o en curso" in r.content.decode()
    with context.tenant_context(t.id):
        assert Customer.objects.get(pk=cu.pk).deleted_at is None


# ----------------------------------------------------------------- Servicios


def test_editar_servicio_programado_cambia_datos_y_paradas():
    t = make_tenant()
    c, _ = login(t, ("ADMIN",))
    cu, otro = customer(t), customer(t, "Otro Cliente")
    s = service(c, t, cu)
    assert f"/app/servicios/{s.id}/editar/" in c.get(f"/app/servicios/{s.id}/").content.decode()
    start = timezone.localtime() + timezone.timedelta(days=2)
    r = c.post(f"/app/servicios/{s.id}/editar/", edit_data(otro, start), follow=True)
    assert "Servicio actualizado." in r.content.decode()
    with context.tenant_context(t.id):
        s.refresh_from_db()
        assert (s.customer_id, s.passengers_count, s.reference, s.notes, s.fare_cop) == (otro.id, 8, "REF-9", "Puerta 3", 100000)
        assert abs((s.scheduled_start - start).total_seconds()) < 60
        assert [st.address for st in s.stops.order_by("sequence")] == ["Origen corregido", "Destino corregido"]
        assert AuditEvent.objects.filter(action="Servicio modificado").exists()


def test_editar_servicio_asignado_mueve_la_asignacion_y_avisa_al_conductor():
    t = make_tenant()
    c, owner = login(t)
    du, d, v = driver_and_vehicle(t, owner)
    cu = customer(t)
    s = service(c, t, cu)
    c.post(f"/app/servicios/{s.id}/", {"action": "assign", "driver": str(d.id), "vehicle": str(v.id)})
    with context.tenant_context(t.id):
        seq = ChangeLog.objects.order_by("-seq").first().seq
    start = timezone.localtime() + timezone.timedelta(days=3)
    c.post(f"/app/servicios/{s.id}/editar/", edit_data(cu, start))
    with context.tenant_context(t.id):
        a = dispatch.current_assignment(s)
        assert abs((a.period.lower - start).total_seconds()) < 60
        assert ChangeLog.objects.filter(seq__gt=seq, entity="service", entity_id=s.id, owner_user_id=du.pk).exists()


def test_editar_servicio_asignado_valida_capacidad_y_solapes():
    t = make_tenant()
    c, owner = login(t)
    _, d, v = driver_and_vehicle(t, owner, capacity=6)
    cu = customer(t)
    s1, s2 = service(c, t, cu, hours=3), service(c, t, cu, hours=8)
    for s in (s1, s2):
        c.post(f"/app/servicios/{s.id}/", {"action": "assign", "driver": str(d.id), "vehicle": str(v.id)})
    start = timezone.localtime() + timezone.timedelta(hours=3)
    r = c.post(f"/app/servicios/{s2.id}/editar/", edit_data(cu, start, passengers_count=5), follow=True)
    assert "ya tiene otro servicio en ese horario" in r.content.decode()
    r = c.post(f"/app/servicios/{s2.id}/editar/", edit_data(cu, start + timezone.timedelta(hours=5), passengers_count=7), follow=True)
    assert "capacidad para 6 pasajeros" in r.content.decode()
    with context.tenant_context(t.id):
        s2.refresh_from_db()
        assert s2.passengers_count == 5 and s2.reference == ""


def test_eliminar_servicio_asignado_lo_quita_de_la_app_del_conductor():
    t = make_tenant()
    c, owner = login(t)
    du, d, v = driver_and_vehicle(t, owner)
    cu = customer(t)
    s = service(c, t, cu)
    c.post(f"/app/servicios/{s.id}/", {"action": "assign", "driver": str(d.id), "vehicle": str(v.id)})
    assert c.get(f"/app/servicios/{s.id}/eliminar/").status_code == 302  # GET no borra
    r = c.post(f"/app/servicios/{s.id}/eliminar/", follow=True)
    assert "Servicio eliminado." in r.content.decode()
    with context.tenant_context(t.id):
        assert not Service.objects.filter(pk=s.pk).exists()
        assert ChangeLog.objects.filter(entity="service", entity_id=s.id, op="delete", owner_user_id=du.pk).exists()
        assert AuditEvent.objects.filter(action="Servicio eliminado").exists()
    # el conductor recibe el borrado al sincronizar
    from apps.sync.services import SyncContext, pull

    with context.tenant_context(t.id, user_id=du.pk):
        changes = pull(SyncContext(tenant_id=t.id, user=du, roles={"DRIVER"}), None)["changes"]
    assert {"entity": "service", "id": str(s.id), "op": "delete"}.items() <= next(x for x in changes if x["id"] == str(s.id)).items()


def test_no_se_edita_ni_elimina_servicio_en_curso_ni_facturado():
    t = make_tenant()
    c, owner = login(t)
    _, d, v = driver_and_vehicle(t, owner)
    cu = customer(t)
    s = service(c, t, cu)
    c.post(f"/app/servicios/{s.id}/", {"action": "billing", "fare_cop": 100000, "invoiced": "on"})
    r = c.post(f"/app/servicios/{s.id}/eliminar/", follow=True)
    assert "ya está facturado" in r.content.decode()
    with context.tenant_context(t.id):
        Service.objects.filter(pk=s.pk).update(status="EN_CAMINO")
    html = c.get(f"/app/servicios/{s.id}/").content.decode()
    assert "/editar/" not in html and "/eliminar/" not in html
    r = c.post(f"/app/servicios/{s.id}/editar/", edit_data(cu, timezone.localtime() + timezone.timedelta(days=1)), follow=True)
    assert "aún no empiezan" in r.content.decode()
    c.post(f"/app/servicios/{s.id}/eliminar/")
    with context.tenant_context(t.id):
        assert Service.objects.get(pk=s.pk).reference == ""


# ------------------------------------------------------------------ Permisos


@pytest.mark.parametrize("role", ["DISPATCHER", "FINANCE", "AUDITOR"])
def test_otros_roles_no_editan_servicios_ni_clientes(role):
    t = make_tenant()
    owner_c, _ = login(t)
    cu = customer(t)
    s = service(owner_c, t, cu)
    c, _ = login(t, (role,))
    assert c.get(f"/app/servicios/{s.id}/editar/").status_code == 403
    assert c.post(f"/app/servicios/{s.id}/eliminar/").status_code == 403
    assert c.post(f"/app/clientes/{cu.id}/editar/", {"name": "X"}).status_code == 403
    assert c.post(f"/app/clientes/{cu.id}/eliminar/").status_code == 403
    with context.tenant_context(t.id):
        assert Service.objects.filter(pk=s.pk).exists()
        assert Customer.objects.get(pk=cu.pk).name == "Cliente Ficticio"


def test_aislamiento_entre_empresas():
    ta, tb = make_tenant(), make_tenant()
    ca, _ = login(ta)
    cu = customer(ta)
    s = service(ca, ta, cu)
    cb, _ = login(tb)
    assert cb.get(f"/app/servicios/{s.id}/editar/").status_code == 404
    assert cb.post(f"/app/servicios/{s.id}/eliminar/").status_code == 404
    assert cb.get(f"/app/clientes/{cu.id}/editar/").status_code == 404
    cb.post(f"/app/clientes/{cu.id}/eliminar/")
    with context.tenant_context(ta.id):
        assert Service.objects.filter(pk=s.pk).exists()
        assert Customer.objects.get(pk=cu.pk).deleted_at is None
