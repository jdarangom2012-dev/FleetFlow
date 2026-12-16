"""Editar y eliminar en todos los formularios del panel (Juan, 16-dic-2026):
usuarios, base, documentos, mantenimiento y geocercas."""

from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts.models import Membership, MembershipRole, User
from apps.audit.models import AuditEvent
from apps.core import context
from apps.documents import services as docs
from apps.documents.models import Document
from apps.expenses import services as money
from apps.expenses.models import Advance
from apps.fleet import services as fleet
from apps.fleet.models import Driver
from apps.maintenance import services as maint
from apps.maintenance.models import MaintenanceOrder, MaintenancePlan
from apps.tracking.models import Geofence

from .conftest import PASSWORD, add_totp, current_code, make_member, make_tenant

pytestmark = pytest.mark.django_db


def login(t, roles=("OWNER",), user=None):
    u = user or make_member(t, roles=roles)
    dev = add_totp(u)
    c = Client()
    c.post("/app/ingresar/", {"email": u.email, "password": PASSWORD})
    c.post("/app/verificar/", {"code": current_code(dev)})
    c.get("/app/empresa/")
    return c, u


def membership(t, user):
    with context.tenant_context(t.id):
        return Membership.objects.get(user=user)


# ------------------------------------------------------------------ Usuarios


@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_editar_persona_de_la_empresa(role):
    t = make_tenant()
    c, _ = login(t, (role,))
    p = make_member(t, roles=("DISPATCHER",))
    m = membership(t, p)
    html = c.get("/app/usuarios/").content.decode()
    assert f"/app/usuarios/{m.id}/editar/" in html and f"/app/usuarios/{m.id}/eliminar/" in html
    r = c.post(
        f"/app/usuarios/{m.id}/editar/",
        {"full_name": "Nombre Nuevo", "username": "nombre.nuevo", "email": "", "roles": ["DISPATCHER", "DRIVER"], "status": "SUSPENDIDA"},
        follow=True,
    )
    assert "cambios guardados" in r.content.decode()
    p.refresh_from_db()
    assert (p.full_name, p.username) == ("Nombre Nuevo", "nombre.nuevo")
    with context.tenant_context(t.id):
        m.refresh_from_db()
        assert m.status == "SUSPENDIDA" and m.role_codes == {"DISPATCHER", "DRIVER"}
        assert Driver.objects.filter(user=p).exists()  # al volverlo conductor queda en Conductores
        assert AuditEvent.objects.filter(action="Persona modificada por la empresa").exists()


def test_no_se_asignan_roles_de_nautilustech_ni_usuario_repetido():
    t = make_tenant()
    c, _ = login(t)
    p = make_member(t, roles=("DRIVER",))
    otro = make_member(t, roles=("DRIVER",))
    User.objects.filter(pk=otro.pk).update(username="ocupado")
    m = membership(t, p)
    r = c.post(f"/app/usuarios/{m.id}/editar/", {"full_name": "X", "roles": ["ADMIN"], "status": "ACTIVA"})
    assert r.status_code == 200  # el rol Administrador ni siquiera es una opción
    r = c.post(f"/app/usuarios/{m.id}/editar/", {"full_name": "X", "username": "ocupado", "roles": ["DRIVER"], "status": "ACTIVA"})
    assert "Ese usuario ya existe" in r.content.decode()
    with context.tenant_context(t.id):
        assert membership(t, p).role_codes == {"DRIVER"}


def test_persona_de_varias_empresas_solo_cambia_roles_y_estado():
    t, otra = make_tenant(), make_tenant()
    c, _ = login(t)
    p = make_member(t, roles=("FINANCE",))
    with context.system_context(tenant_id=otra.id):
        mo = Membership.all_objects.create(tenant=otra, user=p)
        MembershipRole.all_objects.create(tenant=otra, membership=mo, role="FINANCE")
    m = membership(t, p)
    html = c.get(f"/app/usuarios/{m.id}/editar/").content.decode()
    assert "otra empresa" in html and 'name="full_name"' not in html
    c.post(f"/app/usuarios/{m.id}/editar/", {"full_name": "Intento", "roles": ["AUDITOR"], "status": "ACTIVA"})
    p.refresh_from_db()
    assert p.full_name == "Persona Ficticia"
    with context.tenant_context(t.id):
        assert membership(t, p).role_codes == {"AUDITOR"}
    # al eliminarla de esta empresa, su cuenta sigue activa para la otra
    c.post(f"/app/usuarios/{m.id}/eliminar/")
    p.refresh_from_db()
    assert p.is_active
    with context.system_context():
        assert Membership.all_objects.filter(user=p).count() == 1


def test_eliminar_persona_quita_el_acceso_y_conserva_la_ficha_de_conductor():
    t = make_tenant()
    c, owner = login(t)
    p = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id):
        d = Driver.objects.create(full_name="Conductor Que Se Va", user=p)
    m = membership(t, p)
    pc, _ = login(t, user=p)
    assert pc.get("/app/").status_code in (200, 302, 403)
    r = c.post(f"/app/usuarios/{m.id}/eliminar/", follow=True)
    assert "ya no tiene acceso" in r.content.decode()
    p.refresh_from_db()
    assert not p.is_active
    with context.tenant_context(t.id):
        assert not Membership.objects.filter(pk=m.pk).exists()
        d.refresh_from_db()
        assert d.user_id is None and d.deleted_at is None
        assert AuditEvent.objects.filter(action="Persona eliminada de la empresa").exists()
    r = Client().post("/app/ingresar/", {"email": p.email, "password": PASSWORD})
    assert r.status_code == 200 and "/app/empresa/" not in r.get("Location", "")
    assert c.get("/app/usuarios/").status_code == 200


@pytest.mark.parametrize("target_role", ["OWNER", "ADMIN"])
def test_la_empresa_no_edita_ni_elimina_duenos_ni_administradores(target_role):
    t = make_tenant()
    c, _ = login(t, ("OWNER",))
    jefe = make_member(t, roles=(target_role,))
    m = membership(t, jefe)
    assert f"/app/usuarios/{m.id}/editar/" not in c.get("/app/usuarios/").content.decode()
    c.post(f"/app/usuarios/{m.id}/editar/", {"full_name": "X", "roles": ["DRIVER"], "status": "SUSPENDIDA"})
    c.post(f"/app/usuarios/{m.id}/eliminar/")
    with context.tenant_context(t.id):
        m.refresh_from_db()
        assert m.status == "ACTIVA" and m.role_codes == {target_role}


def test_nadie_se_elimina_a_si_mismo_y_otros_roles_no_gestionan_personas():
    t = make_tenant()
    c, owner = login(t)
    m = membership(t, owner)
    c.post(f"/app/usuarios/{m.id}/eliminar/")
    with context.tenant_context(t.id):
        assert Membership.objects.filter(pk=m.pk).exists()
    p = make_member(t, roles=("DRIVER",))
    mp = membership(t, p)
    for role in ("DISPATCHER", "FINANCE", "AUDITOR"):
        rc, _ = login(t, (role,))
        assert rc.get(f"/app/usuarios/{mp.id}/editar/").status_code == 403
        assert rc.post(f"/app/usuarios/{mp.id}/eliminar/").status_code == 403
    with context.tenant_context(t.id):
        assert Membership.objects.filter(pk=mp.pk).exists()


def test_no_se_gestionan_personas_de_otra_empresa():
    ta, tb = make_tenant(), make_tenant()
    p = make_member(ta, roles=("DRIVER",))
    m = membership(ta, p)
    c, _ = login(tb)
    assert c.get(f"/app/usuarios/{m.id}/editar/").status_code == 404
    assert c.post(f"/app/usuarios/{m.id}/eliminar/").status_code == 404


# ---------------------------------------------------------------------- Base


def test_editar_y_eliminar_base():
    t = make_tenant()
    c, owner = login(t, ("ADMIN",))
    du = make_member(t, roles=("DRIVER",))
    with context.tenant_context(t.id, user_id=owner.pk):
        d1 = Driver.objects.create(full_name="Conductor Uno", user=du)
        d2 = Driver.objects.create(full_name="Conductor Dos")
        adv = money.create_advance(tenant_id=t.id, driver=d1, amount_cop=50000, delivered_at=timezone.now(), actor=owner)
    html = c.get("/app/base/").content.decode()
    assert f"/app/base/{adv.id}/editar/" in html
    yesterday = timezone.localdate() - timedelta(days=1)
    r = c.post(
        f"/app/base/{adv.id}/editar/",
        {"driver": str(d2.id), "amount_cop": 70000, "day": yesterday.isoformat(), "notes": "Peajes"},
        follow=True,
    )
    assert "Base actualizada." in r.content.decode()
    with context.tenant_context(t.id):
        adv.refresh_from_db()
        assert (adv.driver_id, adv.amount_cop, adv.notes, timezone.localdate(adv.delivered_at)) == (d2.id, 70000, "Peajes", yesterday)
        assert AuditEvent.objects.filter(action="Base modificada").exists()
    r = c.post(f"/app/base/{adv.id}/editar/", {"driver": str(d2.id), "amount_cop": 0})
    assert r.status_code == 200
    c.post("/app/base/", {"action": "void", "advance": str(adv.id), "reason": "Se registró por error"})
    with context.tenant_context(t.id):
        assert Advance.objects.get(pk=adv.pk).status == "ANULADO"
    r = c.get(f"/app/base/{adv.id}/editar/", follow=True)
    assert "Solo se modifican bases" in r.content.decode()


# ---------------------------------------------------------------- Documentos


def test_editar_y_eliminar_documento():
    t = make_tenant()
    c, owner = login(t)
    with context.tenant_context(t.id, user_id=owner.pk):
        d = Driver.objects.create(full_name="Conductor Doc")
        doc = docs.create(tenant_id=t.id, actor=owner, type="LICENCIA", expires_at=timezone.localdate() + timedelta(days=200), driver=d)
    assert f"/app/documentos/{doc.id}/editar/" in c.get("/app/documentos/").content.decode()
    nueva = timezone.localdate() + timedelta(days=400)
    r = c.post(f"/app/documentos/{doc.id}/editar/", {"number": "C2-123", "expires_at": nueva.isoformat()}, follow=True)
    assert "Documento actualizado." in r.content.decode()
    with context.tenant_context(t.id):
        doc.refresh_from_db()
        d.refresh_from_db()
        assert (doc.number, doc.expires_at, d.license_expiry) == ("C2-123", nueva, nueva)
    c.post("/app/documentos/", {"action": "void", "document": str(doc.id), "reason": "Error"})
    with context.tenant_context(t.id):
        assert Document.objects.get(pk=doc.pk).status == "ANULADO"


# ------------------------------------------------------------- Mantenimiento


def test_editar_plan_y_orden_de_mantenimiento():
    t = make_tenant()
    c, owner = login(t)
    with context.tenant_context(t.id, user_id=owner.pk):
        v = fleet.create_vehicle(tenant_id=t.id, actor=owner, plate="MNT001", type="VAN", capacity=10, odometer_km=20000)
        plan = maint.create_plan(tenant_id=t.id, actor=owner, vehicle=v, name="Aceite", every_km=5000)
        order = maint.create_order(tenant_id=t.id, actor=owner, vehicle=v, title="Frenos")
    assert f"/app/mantenimiento/planes/{plan.id}/editar/" in c.get("/app/mantenimiento/").content.decode()
    r = c.post(
        f"/app/mantenimiento/planes/{plan.id}/editar/",
        {"name": "Cambio de aceite", "every_km": 7000, "every_days": 180, "last_km": 19000},
        follow=True,
    )
    assert "Plan actualizado." in r.content.decode()
    r = c.post(f"/app/mantenimiento/planes/{plan.id}/editar/", {"name": "Aceite", "every_km": 7000, "last_km": 99999}, follow=True)
    assert "no puede superar el odómetro" in r.content.decode()
    assert f"/app/mantenimiento/ordenes/{order.id}/editar/" in c.get(f"/app/mantenimiento/ordenes/{order.id}/").content.decode()
    r = c.post(
        f"/app/mantenimiento/ordenes/{order.id}/editar/", {"title": "Pastillas de freno", "workshop": "Taller Ficticio"}, follow=True
    )
    assert "Orden actualizada." in r.content.decode()
    with context.tenant_context(t.id):
        plan.refresh_from_db()
        order.refresh_from_db()
        assert (plan.name, plan.every_km, plan.every_days, plan.last_km) == ("Cambio de aceite", 7000, 180, 19000)
        assert (order.title, order.workshop) == ("Pastillas de freno", "Taller Ficticio")
    c.post(f"/app/mantenimiento/ordenes/{order.id}/", {"action": "cancel", "reason": "No se necesita"})
    c.post("/app/mantenimiento/", {"action": "deactivate_plan", "plan": str(plan.id)})
    with context.tenant_context(t.id):
        assert MaintenanceOrder.objects.get(pk=order.pk).status == "CANCELADA"
        assert not MaintenancePlan.objects.get(pk=plan.pk).active


# ---------------------------------------------------------------- Geocercas


def test_editar_geocerca():
    t = make_tenant()
    c, owner = login(t, ("ADMIN",))
    c.post("/app/geocercas/", {"name": "Patio", "latitude": "6.2", "longitude": "-75.5", "radius_m": "100"})
    with context.tenant_context(t.id):
        g = Geofence.objects.get()
    assert f"/app/geocercas/{g.id}/editar/" in c.get("/app/geocercas/").content.decode()
    r = c.post(
        f"/app/geocercas/{g.id}/editar/",
        {"name": "Patio principal", "latitude": "6.21", "longitude": "-75.5", "radius_m": "300", "speed_limit_kmh": "30"},
        follow=True,
    )
    assert "Geocerca actualizada." in r.content.decode()
    with context.tenant_context(t.id):
        g.refresh_from_db()
        assert (g.name, g.radius_m, g.speed_limit_kmh) == ("Patio principal", 300, 30)
        assert AuditEvent.objects.filter(action="Geocerca modificada").exists()
    fc, _ = login(t, ("FINANCE",))
    assert fc.get(f"/app/geocercas/{g.id}/editar/").status_code == 403
