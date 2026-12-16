"""Registrar un conductor crea también su usuario para la app (Juan, 16-dic-2026)."""

import pytest
from django.test import Client

from apps.accounts.models import Membership, User
from apps.core import context
from apps.fleet.models import Driver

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


def test_registrar_conductor_crea_usuario_y_muestra_la_contrasena_una_vez():
    t = make_tenant()
    c, _ = login(t, ("ADMIN",))
    html = c.get("/app/conductores/").content.decode()
    assert "Crearle usuario y contraseña ahora" in html
    r = c.post(
        "/app/conductores/",
        {
            "full_name": "Carlos Andrés Ríos",
            "phone": "300 123 4567",
            "license_category": "C2",
            "license_expiry": "2027-05-01",
            "access": "nuevo",
        },
    )
    html = r.content.decode()
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    assert "Datos de acceso de Carlos Andrés Ríos" in html and "carlos.rios" in html and "wa.me/57" in html
    user = User.objects.get(username="carlos.rios")
    assert user.must_change_password
    with context.tenant_context(t.id):
        d = Driver.objects.get()
        assert (d.user_id, d.phone, d.license_category, str(d.license_expiry)) == (user.pk, "300 123 4567", "C2", "2027-05-01")
        assert Membership.objects.get(user=user).role_codes == {"DRIVER"}
    # la contraseña no vuelve a aparecer
    assert "Contraseña temporal:" not in c.get("/app/conductores/").content.decode()


def test_usuario_repetido_muestra_error_y_no_crea_nada():
    t = make_tenant()
    c, _ = login(t)
    u = make_member(t, roles=("DISPATCHER",))
    User.objects.filter(pk=u.pk).update(username="ocupado")
    r = c.post("/app/conductores/", {"full_name": "Otro", "access": "nuevo", "username": "ocupado"})
    assert "Ese usuario ya existe" in r.content.decode()
    with context.tenant_context(t.id):
        assert not Driver.objects.exists()


def test_vincular_usuario_existente_y_sin_acceso():
    t = make_tenant()
    c, _ = login(t)
    du = make_member(t, roles=("DRIVER",))
    r = c.post("/app/conductores/", {"full_name": "Con Cuenta", "access": "existente"})
    assert "Elige el usuario que ya tiene" in r.content.decode()
    c.post("/app/conductores/", {"full_name": "Con Cuenta", "access": "existente", "user": str(du.pk)})
    c.post("/app/conductores/", {"full_name": "Sin Cuenta", "access": "ninguno"})
    with context.tenant_context(t.id):
        assert Driver.objects.get(full_name="Con Cuenta").user_id == du.pk
        assert Driver.objects.get(full_name="Sin Cuenta").user_id is None


def test_crear_acceso_a_conductor_existente_sin_usuario():
    t = make_tenant()
    c, _ = login(t)
    with context.tenant_context(t.id):
        d = Driver.objects.create(full_name="María José Pérez Gómez", phone="3009998877")
    assert f"/app/conductores/{d.id}/acceso/" in c.get("/app/conductores/").content.decode()
    assert c.get(f"/app/conductores/{d.id}/acceso/").status_code == 405
    r = c.post(f"/app/conductores/{d.id}/acceso/")
    html = r.content.decode()
    assert "Datos de acceso de María José Pérez Gómez" in html and "maria.perez" in html
    with context.tenant_context(t.id):
        d.refresh_from_db()
        assert d.user.username == "maria.perez"
        assert Driver.objects.count() == 1  # no se duplica la ficha
    r = c.post(f"/app/conductores/{d.id}/acceso/", follow=True)
    assert "ya tiene usuario" in r.content.decode()


@pytest.mark.parametrize("role", ["DISPATCHER", "FINANCE", "AUDITOR"])
def test_otros_roles_no_crean_accesos(role):
    t = make_tenant()
    with context.tenant_context(t.id):
        d = Driver.objects.create(full_name="Sin Cuenta")
    c, _ = login(t, (role,))
    assert c.post(f"/app/conductores/{d.id}/acceso/").status_code == 403
    c.post("/app/conductores/", {"full_name": "Intruso", "access": "nuevo"})
    with context.tenant_context(t.id):
        assert Driver.objects.count() == 1 and Driver.objects.get().user_id is None
