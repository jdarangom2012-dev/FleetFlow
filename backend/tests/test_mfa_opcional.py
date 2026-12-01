"""Verificación en dos pasos: opcional para empresas, obligatoria para NautilusTech."""

import pytest
from django.conf import settings as dj
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import Client
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import passwords
from apps.audit.models import AuditEvent
from apps.core import context

from .conftest import PASSWORD, current_code, make_member, make_staff, make_tenant, staff_client
from .test_comercial import panel_client

pytestmark = pytest.mark.django_db
ADMIN = "/" + dj.ADMIN_URL


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()
    yield
    cache.clear()


def login(u):
    c = Client()
    return c, c.post("/app/ingresar/", {"email": u.email, "password": PASSWORD})


def api(u):
    return Client().post("/api/v1/auth/login", {"email": u.email, "password": PASSWORD}, content_type="application/json")


@pytest.mark.parametrize("role", ["OWNER", "ADMIN", "FINANCE"])
def test_opcional_para_la_empresa(role):
    t = make_tenant()
    u = make_member(t, roles=(role,))
    c, r = login(u)
    s = c.session
    s["ff_tenant_id"] = str(t.pk)
    s.save()
    assert r.status_code == 302 and c.get("/app/").status_code == 200
    assert "access" in api(u).json()


@pytest.mark.parametrize("role", ["OWNER", "ADMIN", "FINANCE"])
def test_se_puede_volver_a_exigir(role, settings):
    settings.COMPANY_MFA_REQUIRED = True
    t = make_tenant()
    u = make_member(t, roles=(role,))
    c, _ = login(u)
    s = c.session
    s["ff_tenant_id"] = str(t.pk)
    s.save()
    assert "mfa" in c.get("/app/")["Location"]
    assert api(u).json()["code"] == "mfa_setup_required"


def test_quien_la_activa_la_usa_siempre():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    panel_client(u, t)
    c, r = login(u)
    assert "verificar" in r["Location"] and c.get("/app/")["Location"].endswith("/verificar/")
    assert "access" not in api(u).json()


def test_desactivar_pide_contrasena_y_codigo():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    c = panel_client(u, t)
    d = TOTPDevice.objects.get(user=u)
    TOTPDevice.objects.filter(pk=d.pk).update(last_t=-1)  # el código usado al entrar no se puede repetir
    url = "/app/seguridad/mfa/"
    for data in ({"current": "x", "code": current_code(d)}, {"current": PASSWORD, "code": "000000"}, {"current": PASSWORD}):
        assert c.post(url, data).status_code == 200
        TOTPDevice.objects.filter(pk=d.pk).update(last_t=-1, throttling_failure_count=0, throttling_failure_timestamp=None)
    assert TOTPDevice.objects.filter(user=u, confirmed=True).exists()
    assert c.post(url, {"current": PASSWORD, "code": current_code(d)}).status_code == 302
    assert not TOTPDevice.objects.filter(user=u).exists()
    with context.platform_context():
        assert AuditEvent.objects.filter(action="Verificación en dos pasos desactivada").exists()


def test_si_es_obligatoria_no_se_puede_desactivar(settings):
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    c = panel_client(u, t)
    settings.COMPANY_MFA_REQUIRED = True
    d = TOTPDevice.objects.get(user=u)
    TOTPDevice.objects.filter(pk=d.pk).update(last_t=-1)
    c.post("/app/seguridad/mfa/", {"current": PASSWORD, "code": current_code(d)})
    assert TOTPDevice.objects.filter(user=u, confirmed=True).exists()


def test_sin_pasar_el_codigo_no_se_llega_a_desactivarla():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    panel_client(u, t)
    c, _ = login(u)
    assert c.get("/app/seguridad/mfa/")["Location"].endswith("/verificar/")


def off(c, t, u, reason="Perdió el celular"):
    return c.post(ADMIN + f"tenancy/tenant/{t.pk}/contrasena/{u.pk}/", {"action": "mfa_off", "reason": reason})


def test_el_superadministrador_la_quita_con_motivo():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    panel_client(u, t)
    c = staff_client(*make_staff())
    off(c, t, u, reason=" ")
    assert TOTPDevice.objects.filter(user=u).exists()
    off(c, t, u)
    assert not TOTPDevice.objects.filter(user=u).exists()
    with context.platform_context():
        assert AuditEvent.objects.filter(action="Verificación en dos pasos desactivada", tenant=t, reason="Perdió el celular").exists()


def test_soporte_no_la_quita_ni_se_quita_al_personal():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    panel_client(u, t)
    staff, device = make_staff()
    assert off(staff_client(*make_staff(superuser=False)), t, u).status_code == 403
    assert off(staff_client(staff, device), t, staff).status_code == 404
    with pytest.raises(ValidationError):
        passwords.remove_mfa(staff, actor=staff)
    assert TOTPDevice.objects.filter(user=u).exists() and TOTPDevice.objects.filter(user=staff).exists()


def test_la_consola_la_exige_siempre(settings):
    settings.COMPANY_MFA_REQUIRED = False
    staff, device = make_staff()
    c = Client()
    assert c.post(ADMIN + "login/", {"username": staff.email, "password": PASSWORD, "otp_token": ""}).status_code == 200
    TOTPDevice.objects.filter(user=staff).delete()
    assert c.post(ADMIN + "login/", {"username": staff.email, "password": PASSWORD, "otp_token": "123456"}).status_code == 200
